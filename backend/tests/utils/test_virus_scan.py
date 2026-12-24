import asyncio
from contextlib import asynccontextmanager

import pytest

from app.core.config import settings
from app.utils.virus_scan import VirusScanUnavailableError, is_infected


@asynccontextmanager
async def _clamd(monkeypatch, answer: bytes):
    received = bytearray()

    async def handle(reader, writer):
        assert await reader.readexactly(10) == b"zINSTREAM\0"
        while size := int.from_bytes(await reader.readexactly(4), "big"):
            received.extend(await reader.readexactly(size))
        writer.write(answer)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    monkeypatch.setattr(settings, "CLAMAV_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "CLAMAV_PORT", server.sockets[0].getsockname()[1])
    async with server:
        yield received


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "infected"),
    [(b"stream: OK\0", False), (b"stream: Eicar-Signature FOUND\0", True)],
)
async def test_sends_the_whole_file_and_reads_the_verdict(
    monkeypatch, answer, infected
):
    content = b"%PDF-" + b"x" * 200_000
    async with _clamd(monkeypatch, answer) as received:
        assert await is_infected(content) is infected
    assert bytes(received) == content


@pytest.mark.asyncio
async def test_an_error_is_no_verdict(monkeypatch):
    async with _clamd(monkeypatch, b"INSTREAM size limit exceeded. ERROR\0"):
        with pytest.raises(VirusScanUnavailableError):
            await is_infected(b"%PDF-")


@pytest.mark.asyncio
async def test_unreachable_scanner_is_no_verdict(monkeypatch):
    monkeypatch.setattr(settings, "CLAMAV_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "CLAMAV_PORT", 1)
    with pytest.raises(VirusScanUnavailableError):
        await is_infected(b"%PDF-")


@pytest.mark.asyncio
async def test_without_a_scanner_nothing_is_checked(monkeypatch):
    monkeypatch.setattr(settings, "CLAMAV_HOST", "")
    assert await is_infected(b"%PDF-") is False
