"""Rejects PDFs that carry scripts, launch actions or attached programs.

The site itself only draws pages, but people open downloaded files in desktop
readers, which may run what a PDF contains.
"""

import asyncio
import fcntl
import io
import itertools
import logging
import re
import resource
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path, PurePath

logger = logging.getLogger(__name__)

SAFE = "safe"
UNSAFE = "unsafe"
UNREADABLE = "unreadable"

# Exams never need these: scripts, starting programs, sending form data, opening
# embedded documents, embedded players and XFA forms (which carry scripts)
_ACTIVE_NAMES = re.compile(
    rb"/(?:JavaScript|JS|Launch|SubmitForm|ImportData|GoToE|RichMedia|XFA)"
    rb"(?=[\s/<>\[\](]|$)"
)
_FILE_SPEC = re.compile(rb"/EF(?=[\s/<>\[\](]|$)")
_STRING = re.compile(rb"\((?:\\.|[^\\)])*\)", re.DOTALL)
# Word, Acrobat and LaTeX attach page data and equations as plain text files
_DATA_SUFFIXES = {".json", ".xml", ".mml", ".mathml", ".tex", ".txt", ".css", ".csv"}
_FILE_NAME_KEYS = ("/UF", "/F", "/DOS", "/Mac", "/Unix")

# The parser skips what it cannot read and carries on, which could hide something a
# reader would still find. Only these repairs are harmless.
_HARMLESS_WARNINGS = (
    "empty object treated as null",
    "a common error handled correctly by qpdf",
    "Resources is missing or invalid; repairing",
)

# The parser is C++ code reading untrusted, compressed data, so it runs in its own
# process with limits: a crafted file can only end that process
_MEMORY_LIMIT_BYTES = 256 * 1024 * 1024
# Real exams take well under a second
_CPU_LIMIT_SECONDS = 5
_TIMEOUT_SECONDS = 15
# Waiting and checking together stay below nginx's 60 s, after which the page would
# show an error for an upload that is still saved
_QUEUE_TIMEOUT_SECONDS = 20
# The server has little memory to spare, so all uvicorn processes share one turn
_LOCK_FILE = Path(tempfile.gettempdir()) / "pastexam-pdf-check.lock"


class PdfCheckBusyError(Exception):
    """Too many files are waiting to be checked."""


@asynccontextmanager
async def _turn():
    deadline = time.monotonic() + _QUEUE_TIMEOUT_SECONDS
    # Closing the file gives the turn back, also when this process dies
    with _LOCK_FILE.open("w") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise PdfCheckBusyError from None
                await asyncio.sleep(0.05)
        yield


def _attaches_only_data(value) -> bool:
    """Whether every file attached in this object (not what it refers to) is data."""
    import pikepdf

    if isinstance(value, pikepdf.Stream):
        value = value.stream_dict
    if isinstance(value, pikepdf.Dictionary):
        if "/EF" in value:
            names = [str(value[key]) for key in _FILE_NAME_KEYS if key in value]
            if not names or any(
                PurePath(name).suffix.lower() not in _DATA_SUFFIXES for name in names
            ):
                return False
        children = [child for _, child in value.items()]
    elif isinstance(value, pikepdf.Array):
        children = list(value)
    else:
        return True
    return all(
        _attaches_only_data(child)
        for child in children
        if isinstance(child, pikepdf.Object) and not child.is_indirect
    )


def inspect_pdf(content: bytes) -> str:
    import pikepdf

    try:
        with pikepdf.open(io.BytesIO(content)) as pdf:
            # The catalog can be written directly in the trailer, which is not an object
            for item in itertools.chain(pdf.objects, [pdf.trailer]):
                if not isinstance(item, pikepdf.Object):
                    continue  # plain numbers and booleans
                # Written out by the parser, so names cannot hide behind #xx escapes
                # or compressed object streams. Text in strings is not a name.
                if isinstance(item, pikepdf.Stream):
                    written = item.stream_dict.unparse()
                else:
                    written = item.unparse(resolved=True)
                names = _STRING.sub(b"()", written)
                if _ACTIVE_NAMES.search(names):
                    return UNSAFE
                if _FILE_SPEC.search(names) and not _attaches_only_data(item):
                    return UNSAFE
            for warning in pdf.get_warnings():
                if not any(text in str(warning) for text in _HARMLESS_WARNINGS):
                    return UNREADABLE
    except (
        pikepdf.PdfError,
        pikepdf.PasswordError,
        MemoryError,
        RecursionError,
        ValueError,
    ):
        return UNREADABLE
    return SAFE


async def check_pdf(content: bytes) -> str:
    """Inspect a PDF in a separate process: SAFE, UNSAFE or UNREADABLE.

    Can take many seconds, so callers must not hold a database connection meanwhile.
    Raises PdfCheckBusyError when the file did not get its turn in time.
    """
    async with _turn():
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            __file__,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            # Not the server's environment, which holds its secrets
            env={},
        )
        try:
            output, errors = await asyncio.wait_for(
                process.communicate(content), _TIMEOUT_SECONDS
            )
        except TimeoutError:
            logger.warning("PDF check timed out")
            return UNREADABLE
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()

    verdict = output.decode().strip()
    if process.returncode == 0 and verdict in (SAFE, UNSAFE, UNREADABLE):
        return verdict
    if process.returncode < 0:
        # Stopped by a limit or crashed on this file
        logger.warning("PDF check ended by signal %d", -process.returncode)
        return UNREADABLE
    raise RuntimeError(f"PDF check failed: {errors.decode(errors='replace')[-500:]}")


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (_MEMORY_LIMIT_BYTES, _MEMORY_LIMIT_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (_CPU_LIMIT_SECONDS, _CPU_LIMIT_SECONDS))
    print(inspect_pdf(sys.stdin.buffer.read()))
