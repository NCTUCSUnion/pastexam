"""Starting jobs of the worker (app/worker.py)."""

import asyncio
import logging
from weakref import WeakKeyDictionary

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings

from app.core.config import settings

logger = logging.getLogger(__name__)

_redis_pools: WeakKeyDictionary[asyncio.AbstractEventLoop, ArqRedis] = (
    WeakKeyDictionary()
)


async def get_redis_pool() -> ArqRedis:
    """Get the ARQ Redis pool for the running event loop, creating it once"""
    loop = asyncio.get_running_loop()
    pool = _redis_pools.get(loop)
    if pool is None:
        pool = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))
        _redis_pools[loop] = pool
    return pool


async def start_job(name: str, *args, **options) -> None:
    """Let the worker do something. The request that causes it must not fail over it."""
    try:
        pool = await get_redis_pool()
        await pool.enqueue_job(name, *args, **options)
    except Exception:
        logger.warning("Could not start %s", name, exc_info=True)
