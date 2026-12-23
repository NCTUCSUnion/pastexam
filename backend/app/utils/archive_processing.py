"""Progress of the worker's work on uploaded files, kept in Redis."""

from app.utils.redis import get_redis

WAITING = "waiting"
COMPRESSING = "compressing"
READING_TEXT = "reading_text"
DONE = "done"

_LIFETIME_SECONDS = 24 * 60 * 60


async def set_step(archive_id: int, step: str) -> None:
    await get_redis().set(f"archive:step:{archive_id}", step, ex=_LIFETIME_SECONDS)


async def get_step(archive_id: int) -> str | None:
    return await get_redis().get(f"archive:step:{archive_id}")


async def count_attempt(archive_id: int) -> int:
    key = f"archive:attempts:{archive_id}"
    async with get_redis().pipeline() as pipe:
        attempts, _ = await pipe.incr(key).expire(key, _LIFETIME_SECONDS).execute()
    return attempts
