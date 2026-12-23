import logging

from fastapi import HTTPException, status

from app.utils.redis import get_redis

logger = logging.getLogger(__name__)

KEY_PREFIX = "ratelimit:"


async def hit(key: str, limit: int, window_seconds: int) -> int | None:
    """Count one hit atomically; return seconds to wait if it went over `limit`.

    Counting before the caller does any work means concurrent requests cannot all
    pass a check made before any of them was recorded.
    """
    try:
        redis = get_redis()
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(f"{KEY_PREFIX}{key}")
            pipe.expire(f"{KEY_PREFIX}{key}", window_seconds, nx=True)
            pipe.ttl(f"{KEY_PREFIX}{key}")
            count, _, ttl = await pipe.execute()
    except Exception:
        # Fail open: an unavailable Redis must not lock users out
        logger.warning("Failed to record rate limit %s", key, exc_info=True)
        return None
    if int(count) > limit:
        return max(ttl, 1)
    return None


async def limit_requests(
    key: str, limit: int, window_seconds: int, detail: str
) -> None:
    """Count a request and refuse it once there were more than `limit`."""
    retry_after = await hit(key, limit, window_seconds)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={"Retry-After": str(retry_after)},
        )


async def reset(key: str) -> None:
    try:
        await get_redis().delete(f"{KEY_PREFIX}{key}")
    except Exception:
        logger.warning("Failed to reset rate limit %s", key, exc_info=True)
