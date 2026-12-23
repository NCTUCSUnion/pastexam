"""Progress of the worker's work on uploaded files, kept in Redis."""

import logging

from app.utils.redis import get_redis

logger = logging.getLogger(__name__)

WAITING = "waiting"
COMPRESSING = "compressing"
READING_TEXT = "reading_text"
DONE = "done"

_LIFETIME_SECONDS = 24 * 60 * 60


async def set_step(archive_id: int, step: str) -> None:
    await get_redis().set(f"archive:step:{archive_id}", step, ex=_LIFETIME_SECONDS)


async def get_step(archive_id: int) -> str | None:
    return await get_redis().get(f"archive:step:{archive_id}")


def _attempts_key(work: int | str) -> str:
    return f"archive:attempts:{work}"


async def forget_attempts(archive_id: int) -> None:
    await get_redis().delete(_attempts_key(archive_id))


async def count_attempt(work: int | str) -> int:
    """Count for an archive, or for other work with a name of its own."""
    key = _attempts_key(work)
    async with get_redis().pipeline() as pipe:
        attempts, _ = await pipe.incr(key).expire(key, _LIFETIME_SECONDS).execute()
    return attempts


async def start_processing() -> None:
    """Let the worker look for waiting files now; it also does so by itself."""
    from app.worker import get_redis_pool

    try:
        pool = await get_redis_pool()
        await pool.enqueue_job("process_archive_task")
    except Exception:
        logger.warning("Could not start the processing", exc_info=True)
