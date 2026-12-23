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


def _attempts_key(archive_id: int) -> str:
    return f"archive:attempts:{archive_id}"


async def forget_attempts(archive_id: int) -> None:
    await get_redis().delete(_attempts_key(archive_id))


async def count_attempt(archive_id: int) -> int:
    key = _attempts_key(archive_id)
    async with get_redis().pipeline() as pipe:
        attempts, _ = await pipe.incr(key).expire(key, _LIFETIME_SECONDS).execute()
    return attempts


async def start_job(name: str) -> None:
    """Let the worker look for waiting files now; it also does so by itself."""
    from app.worker import get_redis_pool

    try:
        pool = await get_redis_pool()
        await pool.enqueue_job(name)
    except Exception:
        logger.warning("Could not start %s", name, exc_info=True)
