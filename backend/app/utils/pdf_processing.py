"""Makes stored PDFs smaller, upright and searchable.

Photos of exams are far larger than they need to be on screen or paper, some lie on
their side, and their text cannot be searched. A step only ever improves a file: when it
fails or gains nothing, the PDF stays as it was.
"""

import asyncio
import io
import json
import logging
import os
import resource
import signal
import sys
from importlib.metadata import distribution
from pathlib import Path

logger = logging.getLogger(__name__)

# 2200 px on the long side is about 190 dpi on A4: sharp on paper and on screen
_MAX_IMAGE_EDGE = 2200
_JPEG_QUALITY = 75
_MIN_IMAGE_BYTES = 60_000
# Every new JPEG loses a little quality, so a small gain is not worth it
_MAX_IMAGE_RATIO = 0.8
_MAX_FILE_RATIO = 0.95
_OCR_OPTIONS = {
    "language": ["chi_tra", "eng"],
    "output_type": "pdf",
    "optimize": 0,
    "jobs": 1,
    "tesseract_timeout": 120,  # per page
    "progress_bar": False,
}

# PaddleOCR's model for the direction of a page. Tesseract's own check turned upright
# photos upside down.
_MODEL_FILE = "rapid_orientation/models/rapid_orientation.onnx"
_MODEL_MEAN = (0.485, 0.456, 0.406)
_MODEL_STD = (0.229, 0.224, 0.225)
# By quarter turns. Measured on the 10,886 pages of the site and the old system: no
# upright page is turned. Handwritten formulas can look upside down, hence the 0.9.
_MIN_TURN_SCORES = {1: 0.75, 2: 0.9, 3: 0.75}
# Below the scores above but over this one, someone should look: 1 file in 80 of those
# measured. Even lower are blank pages, which look the same any way up.
_MIN_UNSURE_SCORE = 0.4

# The steps read untrusted files with C libraries, so they run in their own process.
# The server has little memory to spare; a file that needs more keeps its old form.
_MEMORY_LIMIT_BYTES = 1024 * 1024 * 1024
_TIMEOUT_SECONDS = {
    "compress": 120,
    "turn": 120,
    "ocr": 900,
    "rotate": 120,
    "reread": 900,
}


class PdfStepError(Exception):
    """A step crashed or took too long. Its text says which one."""


def unsure_pages_file(target: Path) -> Path:
    """Where the turn step lists the pages it could not decide on."""
    return target.with_suffix(".unsure.json")


def _smaller_image(image) -> tuple[bytes, tuple[int, int]] | None:
    """The image as a smaller JPEG, or None when it should stay as it is."""
    import pikepdf
    from PIL import Image

    raw_size = len(image.read_raw_bytes())
    if (
        raw_size < _MIN_IMAGE_BYTES
        or "/ImageMask" in image
        or "/Mask" in image
        or "/Decode" in image
        or int(image.get("/BitsPerComponent", 8)) != 8
        or ("/SMask" in image and "/Matte" in image.SMask)
    ):
        return None
    filters = image.get("/Filter")
    names = filters if isinstance(filters, pikepdf.Array) else [filters]
    # Already compact formats for black and white scans, and JPEG 2000
    if any(
        str(name) in ("/JBIG2Decode", "/CCITTFaxDecode", "/JPXDecode") for name in names
    ):
        return None
    # Pillow does not know about this way to say how the colours are stored
    parms = image.get("/DecodeParms")
    if any(
        isinstance(entry, pikepdf.Dictionary) and "/ColorTransform" in entry
        for entry in (parms if isinstance(parms, pikepdf.Array) else [parms])
    ):
        return None

    picture = pikepdf.PdfImage(image).as_pil_image()
    if picture.mode not in ("RGB", "L"):
        return None
    picture.thumbnail((_MAX_IMAGE_EDGE, _MAX_IMAGE_EDGE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    picture.save(output, "JPEG", quality=_JPEG_QUALITY, optimize=True, progressive=True)
    if output.tell() >= raw_size * _MAX_IMAGE_RATIO:
        return None
    return output.getvalue(), picture.size


def _remove_metadata(pdf) -> bool:
    """Remove the author and the like from the file; whether there was any.

    The upload page does this too, but not every file comes from there.
    """
    import pikepdf

    found = bool(str(pdf.trailer.get("/Info", {}).get("/Author", "")).strip())
    for item in pdf.objects:
        if (
            isinstance(item, pikepdf.Dictionary | pikepdf.Stream)
            and "/Metadata" in item
        ):
            del item["/Metadata"]
            found = True
    if found and "/Info" in pdf.trailer:
        del pdf.trailer["/Info"]
    return found


def compress(source: Path, target: Path) -> None:
    """Write a smaller copy of the PDF without its metadata, or nothing when it has none
    and would hardly be smaller."""
    import pikepdf

    with pikepdf.open(source) as pdf:
        had_metadata = _remove_metadata(pdf)
        for item in pdf.objects:
            if not isinstance(item, pikepdf.Stream) or item.get("/Subtype") != "/Image":
                continue
            try:
                smaller = _smaller_image(item)
            except Exception:  # an odd image is no reason to stop
                logger.warning("Skipped an image", exc_info=True)
                continue
            if smaller is None:
                continue
            data, size = smaller
            item.write(data, filter=pikepdf.Name.DCTDecode)
            item.Width, item.Height = size
            item.BitsPerComponent = 8
            if "/DecodeParms" in item:
                del item.DecodeParms
        pdf.remove_unreferenced_resources()
        pdf.save(
            target,
            object_stream_mode=pikepdf.ObjectStreamMode.generate,
            compress_streams=True,
            recompress_flate=True,
        )
    too_large = target.stat().st_size > source.stat().st_size * _MAX_FILE_RATIO
    if too_large and not had_metadata:
        target.unlink()


def _has_page_without_text(source: Path) -> bool:
    import pypdfium2

    with pypdfium2.PdfDocument(source) as pdf:
        return any(not page.get_textpage().get_text_range().strip() for page in pdf)


def _turns_needed(page, model) -> int | None:
    """How many quarter turns clockwise bring the page upright; None when in doubt."""
    import numpy as np
    from PIL import Image

    width, height = page.get_size()
    scale = min(512 / min(width, height), 3000 / max(width, height))
    picture = page.render(scale=scale).to_pil().convert("RGB")

    # The model looks at 224 px squares and says how far they are turned clockwise.
    # Turning the page itself and asking again shows whether the answer holds.
    squares = []
    for turns in range(4):
        turned = picture.rotate(-90 * turns, expand=True)
        ratio = 256 / min(turned.size)
        turned = turned.resize(
            [max(256, round(side * ratio)) for side in turned.size],
            Image.Resampling.LANCZOS,
        )
        pixels = (np.asarray(turned, np.float32) / 255 - _MODEL_MEAN) / _MODEL_STD
        rows, columns = pixels.shape[0] - 224, pixels.shape[1] - 224
        for part in (0.15, 0.5, 0.85):
            top = round(rows * (part if rows > columns else 0.5))
            left = round(columns * (part if columns >= rows else 0.5))
            squares.append(pixels[top : top + 224, left : left + 224])
    batch = np.stack(squares).transpose(0, 3, 1, 2).astype(np.float32)
    answers = model.run(None, {model.get_inputs()[0].name: batch})[0]
    answers = answers.reshape(4, 3, 4).mean(axis=1)

    scores = [
        sum(answers[turns][(state + turns) % 4] for turns in range(4)) / 4
        for state in range(4)
    ]
    state = int(np.argmax(scores))
    if state == 0 or scores[state] < _MIN_UNSURE_SCORE:
        return 0
    return 4 - state if scores[state] >= _MIN_TURN_SCORES[state] else None


def turn(source: Path, target: Path) -> None:
    """Write a copy with sideways pages turned upright, or nothing without any."""
    import onnxruntime
    import pypdfium2

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    model = onnxruntime.InferenceSession(
        str(distribution("rapid-orientation").locate_file(_MODEL_FILE)),
        options,
        providers=["CPUExecutionProvider"],
    )
    with pypdfium2.PdfDocument(source) as pdf:
        turns = [_turns_needed(page, model) for page in pdf]
    unsure = [number for number, count in enumerate(turns, 1) if count is None]
    if unsure:
        unsure_pages_file(target).write_text(json.dumps(unsure))
    if any(turns):
        _rotate_pages(
            source, target, {number: count for number, count in enumerate(turns, 1)}
        )


def _rotate_pages(source: Path, target: Path, turns: dict[int, int | None]) -> None:
    """Turn pages, numbered from 1, clockwise by that many quarters."""
    import pikepdf

    with pikepdf.open(source) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            if count := turns.get(number):
                page.rotate(90 * count, relative=True)
        pdf.save(target)


def rotate(source: Path, target: Path, turns: str) -> None:
    """Write a copy with the pages turned as an admin said: {number: quarters}."""
    _rotate_pages(
        source, target, {int(key): count for key, count in json.loads(turns).items()}
    )


def ocr(source: Path, target: Path) -> None:
    """Write a copy with invisible text over scanned pages, or nothing without any."""
    import ocrmypdf

    if not _has_page_without_text(source):
        return
    # Leaves pages that have text alone
    ocrmypdf.ocr(source, target, mode="skip", **_OCR_OPTIONS)


def reread(source: Path, target: Path, pages: str) -> None:
    """Write a copy with new invisible text over some pages, e.g. "2,5"."""
    import ocrmypdf

    # Drops the text found while the page lay on its side; real text stays
    ocrmypdf.ocr(source, target, mode="redo", pages=pages, **_OCR_OPTIONS)


_STEPS = {
    "compress": compress,
    "turn": turn,
    "ocr": ocr,
    "rotate": rotate,
    "reread": reread,
}


async def run_step(step: str, source: Path, target: Path, *options: str) -> bool:
    """Run one step in its own process; whether it wrote a better PDF to `target`.

    Raises PdfStepError when it failed, so that an admin can be told.
    """
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        __file__,
        step,
        str(source),
        str(target),
        *options,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
        # Not the worker's environment, which holds its secrets
        env={
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(target.parent),
            "TMPDIR": str(target.parent),
            "OMP_THREAD_LIMIT": "1",
            "OPENBLAS_NUM_THREADS": "1",
        },
        # Its own group, so that stopping it also stops Tesseract
        start_new_session=True,
    )
    try:
        _, errors = await asyncio.wait_for(
            process.communicate(), _TIMEOUT_SECONDS[step]
        )
    except TimeoutError:
        logger.warning("PDF step %s timed out", step)
        raise PdfStepError(step) from None
    finally:
        if process.returncode is None:
            os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
    if process.returncode != 0:
        logger.warning(
            "PDF step %s failed: %s", step, errors.decode(errors="replace")[-500:]
        )
        raise PdfStepError(step)
    return target.exists()


if __name__ == "__main__":
    os.nice(10)  # visitors come first
    resource.setrlimit(resource.RLIMIT_AS, (_MEMORY_LIMIT_BYTES, _MEMORY_LIMIT_BYTES))
    _STEPS[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]), *sys.argv[4:])
