"""Asks ClamAV whether an uploaded file is malware."""

import asyncio
import logging

from app.core.config import settings

logger = logging.getLogger(__name__)

_CHUNK_BYTES = 64 * 1024
# ClamAV answers nothing while it reloads its signatures (about 15 s, once a day).
# Together with the PDF check this stays below nginx's 60 s.
_TIMEOUT_SECONDS = 30


class VirusScanUnavailableError(Exception):
    """ClamAV did not answer, so the file is neither clean nor infected."""


async def _ask(content: bytes) -> str:
    reader, writer = await asyncio.open_connection(
        settings.CLAMAV_HOST, settings.CLAMAV_PORT
    )
    try:
        # https://docs.clamav.net/manual/Usage/Scanning.html#clamd: each chunk
        # starts with its length and an empty one ends the file
        writer.write(b"zINSTREAM\0")
        for start in range(0, len(content), _CHUNK_BYTES):
            chunk = content[start : start + _CHUNK_BYTES]
            writer.write(len(chunk).to_bytes(4, "big") + chunk)
            await writer.drain()
        writer.write((0).to_bytes(4, "big"))
        await writer.drain()
        return (await reader.read()).rstrip(b"\0").decode(errors="replace")
    finally:
        writer.close()


async def is_infected(content: bytes) -> bool:
    """Whether ClamAV recognises the file as malware; False when it is not set up.

    Raises VirusScanUnavailableError when ClamAV is set up but gives no verdict.
    """
    if not settings.CLAMAV_HOST:
        return False
    try:
        answer = await asyncio.wait_for(_ask(content), _TIMEOUT_SECONDS)
    except (OSError, TimeoutError) as error:
        logger.error("ClamAV did not answer: %r", error)
        raise VirusScanUnavailableError from error
    if answer.endswith(" OK"):
        return False
    if answer.endswith(" FOUND"):
        logger.warning("Rejected an upload: %s", answer)
        return True
    logger.error("Unexpected answer from ClamAV: %s", answer)
    raise VirusScanUnavailableError(answer)
