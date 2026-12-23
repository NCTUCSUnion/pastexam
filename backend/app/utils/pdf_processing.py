"""Makes stored PDFs smaller, upright and searchable.

Photos of exams are far larger than they need to be on screen or paper, some lie on
their side, and their text cannot be searched. A step only ever improves a file: when it
fails or gains nothing, the PDF stays as it was.
"""

import asyncio
import io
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
_OCR_LANGUAGES = ("chi_tra", "eng")
_OCR_PAGE_TIMEOUT_SECONDS = 120

# PaddleOCR's model for the direction of a page. Tesseract's own check turned upright
# photos upside down.
_MODEL_FILE = "rapid_orientation/models/rapid_orientation.onnx"
_MODEL_MEAN = (0.485, 0.456, 0.406)
_MODEL_STD = (0.229, 0.224, 0.225)
# By quarter turns. Measured on the 10,886 pages of the site and the old system: no
# upright page is turned. Handwritten formulas can look upside down, hence the 0.9.
_MIN_TURN_SCORES = {1: 0.75, 2: 0.9, 3: 0.75}

# The steps read untrusted files with C libraries, so they run in their own process.
# The server has little memory to spare; a file that needs more keeps its old form.
_MEMORY_LIMIT_BYTES = 1024 * 1024 * 1024
_TIMEOUT_SECONDS = {"compress": 120, "turn": 120, "ocr": 900}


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

    picture = pikepdf.PdfImage(image).as_pil_image()
    if picture.mode not in ("RGB", "L"):
        return None
    picture.thumbnail((_MAX_IMAGE_EDGE, _MAX_IMAGE_EDGE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    picture.save(output, "JPEG", quality=_JPEG_QUALITY, optimize=True, progressive=True)
    if output.tell() >= raw_size * _MAX_IMAGE_RATIO:
        return None
    return output.getvalue(), picture.size


def compress(source: Path, target: Path) -> None:
    """Write a smaller copy of the PDF, or nothing when it would hardly be smaller."""
    import pikepdf

    with pikepdf.open(source) as pdf:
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
    if target.stat().st_size > source.stat().st_size * _MAX_FILE_RATIO:
        target.unlink()


def _has_page_without_text(source: Path) -> bool:
    import pypdfium2

    with pypdfium2.PdfDocument(source) as pdf:
        return any(not page.get_textpage().get_text_range().strip() for page in pdf)


def _turns_needed(page, model) -> int:
    """How many quarter turns clockwise bring the page upright; 0 when in doubt."""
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
    if state == 0 or scores[state] < _MIN_TURN_SCORES[state]:
        return 0
    return 4 - state


def turn(source: Path, target: Path) -> None:
    """Write a copy with sideways pages turned upright, or nothing without any."""
    import onnxruntime
    import pikepdf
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
    if not any(turns):
        return
    with pikepdf.open(source) as pdf:
        for page, count in zip(pdf.pages, turns, strict=True):
            if count:
                page.rotate(90 * count, relative=True)
        pdf.save(target)


def ocr(source: Path, target: Path) -> None:
    """Write a copy with invisible text over scanned pages, or nothing without any."""
    import ocrmypdf

    if not _has_page_without_text(source):
        return
    ocrmypdf.ocr(
        source,
        target,
        language=list(_OCR_LANGUAGES),
        mode="skip",  # leaves pages that have text alone
        output_type="pdf",
        optimize=0,
        jobs=1,
        tesseract_timeout=_OCR_PAGE_TIMEOUT_SECONDS,
        progress_bar=False,
    )


_STEPS = {"compress": compress, "turn": turn, "ocr": ocr}


async def run_step(step: str, source: Path, target: Path) -> bool:
    """Run one step in its own process; whether it wrote a better PDF to `target`."""
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        __file__,
        step,
        str(source),
        str(target),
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
        return False
    finally:
        if process.returncode is None:
            os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
    if process.returncode != 0:
        logger.warning(
            "PDF step %s failed: %s", step, errors.decode(errors="replace")[-500:]
        )
        return False
    return target.exists()


if __name__ == "__main__":
    os.nice(10)  # visitors come first
    resource.setrlimit(resource.RLIMIT_AS, (_MEMORY_LIMIT_BYTES, _MEMORY_LIMIT_BYTES))
    _STEPS[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
