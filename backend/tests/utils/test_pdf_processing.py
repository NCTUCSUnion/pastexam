import io
from pathlib import Path

import pikepdf
import pypdfium2
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.utils.pdf_processing import run_step


def _photo_pdf(path: Path, size=(3000, 4000), quality=98) -> Path:
    """A page that is only a large, noisy photo of some text."""
    noise = Image.effect_noise(size, 40).point(lambda value: 200 + value // 5)
    font = ImageFont.load_default(size[0] // 20)
    ImageDraw.Draw(noise).text(
        (size[0] // 10, size[1] // 10), "Final Exam Algorithms", font=font, fill=0
    )
    noise.convert("RGB").save(path, "PDF", quality=quality, resolution=size[0] / 8.27)
    return path


def _text(path: Path) -> str:
    with pypdfium2.PdfDocument(path) as pdf:
        return " ".join(page.get_textpage().get_text_range() for page in pdf)


@pytest.mark.asyncio
async def test_compress_shrinks_large_photos(tmp_path):
    source = _photo_pdf(tmp_path / "in.pdf")
    target = tmp_path / "out.pdf"

    assert await run_step("compress", source, target) is True

    assert target.stat().st_size < source.stat().st_size * 0.7
    with pikepdf.open(target) as pdf:
        image = next(iter(pdf.pages[0].images.values()))
        assert max(int(image.Width), int(image.Height)) == 2200


@pytest.mark.asyncio
async def test_compress_leaves_small_files_alone(tmp_path):
    source = tmp_path / "in.pdf"
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.save(source)

    assert await run_step("compress", source, tmp_path / "out.pdf") is False


@pytest.mark.asyncio
async def test_ocr_makes_a_photo_searchable(tmp_path):
    source = _photo_pdf(tmp_path / "in.pdf", size=(1240, 1754))
    target = tmp_path / "out.pdf"
    assert "Exam" not in _text(source)

    assert await run_step("ocr", source, target) is True

    assert "Final Exam" in _text(target)


@pytest.mark.asyncio
async def test_ocr_skips_files_that_have_text(tmp_path):
    ocr_done = tmp_path / "text.pdf"
    await run_step("ocr", _photo_pdf(tmp_path / "in.pdf", size=(1240, 1754)), ocr_done)

    assert await run_step("ocr", ocr_done, tmp_path / "again.pdf") is False


def _exam_pdf(path: Path, turned: list[int]) -> Path:
    """Pages of text, each lying turned clockwise by that many degrees."""
    font = ImageFont.load_default(40)
    page = Image.new("RGB", (1240, 1754), "white")
    for line in range(24):
        ImageDraw.Draw(page).text(
            (120, 120 + line * 62),
            f"{line + 1}. Explain the time complexity of merge sort.",
            font=font,
            fill="black",
        )
    first, *others = [page.rotate(-angle, expand=True) for angle in turned]
    first.save(path, "PDF", save_all=True, append_images=others, resolution=150)
    return path


@pytest.mark.asyncio
async def test_turn_brings_sideways_pages_upright(tmp_path):
    source = _exam_pdf(tmp_path / "in.pdf", [0, 90, 180, 270])
    target = tmp_path / "out.pdf"

    assert await run_step("turn", source, target) is True

    with pikepdf.open(target) as pdf:
        assert [int(page.get("/Rotate", 0)) for page in pdf.pages] == [0, 270, 180, 90]


@pytest.mark.asyncio
async def test_turn_leaves_upright_files_alone(tmp_path):
    source = _exam_pdf(tmp_path / "in.pdf", [0, 0])

    assert await run_step("turn", source, tmp_path / "out.pdf") is False


@pytest.mark.asyncio
async def test_a_broken_file_is_left_alone(tmp_path):
    source = tmp_path / "in.pdf"
    source.write_bytes(io.BytesIO(b"%PDF-1.4 broken").getvalue())

    assert await run_step("compress", source, tmp_path / "out.pdf") is False
