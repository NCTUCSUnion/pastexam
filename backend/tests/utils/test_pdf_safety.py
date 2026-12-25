import asyncio
import fcntl
import io
import zlib

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name

from app.utils import pdf_safety
from app.utils.pdf_safety import SAFE, UNREADABLE, UNSAFE, check_pdf, inspect_pdf


def _pdf(change=None, **save_options) -> bytes:
    pdf = pikepdf.new()
    pdf.add_blank_page()
    if change:
        change(pdf)
    output = io.BytesIO()
    pdf.save(output, **save_options)
    return output.getvalue()


def _open_action(**action):
    def change(pdf):
        pdf.Root.OpenAction = Dictionary(**action)

    return change


def _link(**action):
    def change(pdf):
        # The action sits inside the annotation inside the array, not on its own
        pdf.pages[0].Annots = Array(
            [Dictionary(Subtype=Name.Link, Rect=[0, 0, 9, 9], A=Dictionary(**action))]
        )

    return change


def _attachment(file_name):
    def change(pdf):
        pdf.Root.AF = Array(
            [
                Dictionary(
                    Type=Name.Filespec,
                    UF=file_name,
                    EF=Dictionary(F=pdf.make_stream(b"data")),
                )
            ]
        )

    return change


@pytest.mark.parametrize(
    "change",
    [
        None,
        _link(S=Name.URI, URI="https://example.com"),
        _link(S=Name.GoTo, D="page1"),
        # What Acrobat and Word attach to ordinary exams
        _attachment("pageEntities.json"),
        _attachment("equation-1.xml"),
        # Only text that mentions a script, in a string with escaped parentheses
        lambda pdf: pdf.docinfo.__setitem__("/Title", "a) (/JS /JavaScript /Launch"),
    ],
)
def test_ordinary_pdfs_are_safe(change):
    assert inspect_pdf(_pdf(change)) == SAFE


@pytest.mark.parametrize(
    "change",
    [
        _open_action(S=Name.JavaScript, JS="app.alert(1)"),
        _link(S=Name.JavaScript, JS="app.alert(1)"),
        _link(S=Name.Launch, F="calc.exe"),
        _link(S=Name.SubmitForm, F="https://example.com"),
        _link(S=Name.GoToE, D="x"),
        lambda pdf: pdf.Root.__setitem__("/AcroForm", Dictionary(XFA="x")),
        _attachment("invoice.exe"),
        _attachment("notes.pdf"),
        _attachment("equation.xml.js"),
    ],
)
@pytest.mark.parametrize(
    "object_streams",
    [pikepdf.ObjectStreamMode.disable, pikepdf.ObjectStreamMode.generate],
)
def test_active_content_is_unsafe(change, object_streams):
    content = _pdf(change, object_stream_mode=object_streams)

    assert inspect_pdf(content) == UNSAFE


def _with_catalog_in_trailer(entries: bytes) -> bytes:
    content = b"%PDF-1.7\n"
    offsets = []
    for item in (
        b"1 0 obj<</Type/Pages/Kids[2 0 R]/Count 1>>endobj\n",
        b"2 0 obj<</Type/Page/Parent 1 0 R/MediaBox[0 0 9 9]>>endobj\n",
        b"3 0 obj<</Length 4>>stream\ndata\nendstream endobj\n",
    ):
        offsets.append(len(content))
        content += item
    start = len(content)
    content += b"xref\n0 4\n0000000000 65535 f \n"
    content += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    content += b"trailer<</Size 4/Root<</Type/Catalog/Pages 1 0 R" + entries
    return content + b">>>>\nstartxref\n%d\n%%%%EOF" % start


@pytest.mark.parametrize(
    ("entries", "verdict"),
    [
        (b"", SAFE),
        (b"/OpenAction<</S/JavaScript/JS(app.alert\\(1\\))>>", UNSAFE),
        (b"/OpenAction<</S/Launch/F(calc.exe)>>", UNSAFE),
        (b"/AF[<</Type/Filespec/UF(data.xml)/EF<</F 3 0 R>>>>]", SAFE),
        (b"/AF[<</Type/Filespec/UF(invoice.exe)/EF<</F 3 0 R>>>>]", UNSAFE),
    ],
)
def test_catalog_written_in_the_trailer_is_checked(entries, verdict):
    assert inspect_pdf(_with_catalog_in_trailer(entries)) == verdict


def test_empty_script_entry_is_safe():
    # One existing archive has this
    content = _pdf(
        lambda pdf: pdf.Root.__setitem__("/Names", Dictionary(JavaScript="abc")),
        object_stream_mode=pikepdf.ObjectStreamMode.disable,
    )
    assert content.count(b"/JavaScript (abc)") == 1

    assert inspect_pdf(content.replace(b"(abc)", b"null ")) == SAFE


def test_file_the_parser_has_to_guess_about_is_unreadable():
    content = _pdf(object_stream_mode=pikepdf.ObjectStreamMode.disable)

    assert inspect_pdf(content[: content.rindex(b"startxref")]) == UNREADABLE


def test_escaped_names_are_recognised():
    content = _pdf(
        _open_action(S=Name.JavaScript, JS="xxxx"),
        object_stream_mode=pikepdf.ObjectStreamMode.disable,
    )
    # The shorter script makes room, so nothing after it moves
    hidden = content.replace(b"/JavaScript", b"/J#61vaScript").replace(b"/JS", b"/#4AS")
    hidden = hidden.replace(b"(xxxx)", b"()")
    assert b"/JavaScript" not in hidden and b"/JS" not in hidden

    assert inspect_pdf(hidden) == UNSAFE


@pytest.mark.asyncio
async def test_check_runs_in_a_separate_process():
    assert await check_pdf(_pdf()) == SAFE
    assert await check_pdf(_pdf(_link(S=Name.Launch, F="calc.exe"))) == UNSAFE
    assert await check_pdf(b"%PDF-1.4 but nothing else") == UNREADABLE


@pytest.mark.asyncio
async def test_password_protected_pdf_is_unreadable():
    content = _pdf(encryption=pikepdf.Encryption(user="secret", owner="secret"))

    assert await check_pdf(content) == UNREADABLE


@pytest.mark.asyncio
async def test_file_that_unpacks_past_the_memory_limit_only_ends_the_check():
    packer = zlib.compressobj(1)
    megabyte = b" " * (1024 * 1024)
    packed = b"4 0 (x)" + megabyte
    packed = packer.compress(packed)
    for _ in range(pdf_safety._MEMORY_LIMIT_BYTES // len(megabyte)):
        packed += packer.compress(megabyte)
    packed += packer.flush()
    objects = [
        b"1 0 obj<</Type/Catalog/Pages 2 0 R/Extra 4 0 R>>endobj\n",
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n",
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]>>endobj\n",
        b"5 0 obj<</Type/ObjStm/N 1/First 4/Filter/FlateDecode/Length "
        + str(len(packed)).encode()
        + b">>stream\n"
        + packed
        + b"\nendstream endobj\n",
    ]
    content = b"%PDF-1.5\n"
    offsets = []
    for item in objects:
        offsets.append(len(content))
        content += item
    # Object 4 is the first object inside the packed stream, object 5
    entries = [(0, 0), *((1, offset) for offset in offsets[:3]), (2, 5)]
    entries += [(1, offsets[3]), (1, len(content))]
    table = b"".join(
        bytes([kind]) + at.to_bytes(4, "big") + b"\0" for kind, at in entries
    )
    start = len(content)
    content += b"6 0 obj<</Type/XRef/Size 7/W[1 4 1]/Root 1 0 R/Length "
    content += str(len(table)).encode() + b">>stream\n" + table
    content += b"\nendstream endobj\nstartxref\n" + str(start).encode() + b"\n%%EOF"
    assert len(content) < 10 * 1024 * 1024

    assert await check_pdf(content) == UNREADABLE


@pytest.mark.asyncio
async def test_waiting_for_a_turn_is_limited(monkeypatch):
    monkeypatch.setattr(pdf_safety, "_QUEUE_TIMEOUT_SECONDS", 0.05)

    # A lock of its own, like that of another uvicorn process
    with pdf_safety._LOCK_FILE.open("w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        with pytest.raises(pdf_safety.PdfCheckBusyError):
            await check_pdf(_pdf())

    # The turn is free again afterwards
    assert await check_pdf(_pdf()) == SAFE


@pytest.mark.asyncio
async def test_checking_process_does_not_get_the_secrets(monkeypatch):
    seen = {}
    start = asyncio.create_subprocess_exec

    async def record(*args, **kwargs):
        seen.update(kwargs)
        return await start(*args, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", record)

    assert await check_pdf(_pdf()) == SAFE
    assert seen["env"] == {}


@pytest.mark.asyncio
async def test_slow_check_is_stopped(monkeypatch):
    monkeypatch.setattr(pdf_safety, "_TIMEOUT_SECONDS", 0)

    assert await check_pdf(_pdf()) == UNREADABLE
