import asyncio
import hashlib
import io
import logging
import os
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar
from weakref import WeakKeyDictionary

from arq import ArqRedis, create_pool, cron, func
from arq.connections import RedisSettings
from minio.error import S3Error
from sqlalchemy import delete, update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.db.init_db import engine
from app.models.models import Archive, ArchiveAttachment
from app.utils.archive_processing import (
    COMPRESSING,
    READING_TEXT,
    count_attempt,
    set_step,
)
from app.utils.pdf_processing import run_step
from app.utils.pdf_safety import SAFE, check_pdf
from app.utils.storage import SIGNED_URL_LIFETIME, get_storage_client

logger = logging.getLogger(__name__)


def _read_object(storage_client, object_name: str) -> bytes:
    response = storage_client.get_object(
        bucket_name=settings.RUSTFS_BUCKET_NAME,
        object_name=object_name,
    )
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


# One file at a time: the server has two cores and little memory to spare
_processing = asyncio.Lock()
_MAX_PROCESSING_ATTEMPTS = 2


async def _improve(archive_id: int, content: bytes) -> bytes:
    """The PDF, smaller, upright and searchable as far as that worked."""
    with tempfile.TemporaryDirectory(prefix="pastexam-pdf-") as folder:
        current = Path(folder) / "original.pdf"
        current.write_bytes(content)
        for name, step in (
            ("compress", COMPRESSING),
            ("turn", READING_TEXT),
            ("ocr", READING_TEXT),
        ):
            await set_step(archive_id, step)
            target = Path(folder) / f"{name}.pdf"
            if await run_step(name, current, target):
                current = target
        return current.read_bytes()


async def process_archive_task(ctx) -> None:
    """Compress and read the newest upload that is still waiting for it."""
    if _processing.locked():
        return  # the running job looks for the next file when it is done
    async with _processing:
        async with AsyncSession(engine) as db:
            waiting = (
                await db.execute(
                    select(Archive.id, Archive.object_name)
                    .where(Archive.processed_at.is_(None), Archive.deleted_at.is_(None))
                    .order_by(Archive.id.desc())
                    .limit(1)
                )
            ).first()
        if waiting is None:
            return
        archive_id, object_name = waiting

        new_name = object_name
        new_hash = None
        storage_client = await asyncio.to_thread(get_storage_client)
        # Counted first: a file that takes the whole worker down is not tried forever
        if await count_attempt(archive_id) > _MAX_PROCESSING_ATTEMPTS:
            logger.error("Leaving archive %s as it was uploaded", archive_id)
        else:
            content = await asyncio.to_thread(_read_object, storage_client, object_name)
            improved = await _improve(archive_id, content)
            if improved != content and await check_pdf(improved) == SAFE:
                # A new name, since browsers keep what they loaded under the old one
                folder, _ = os.path.split(object_name)
                new_name = f"{folder}/{uuid.uuid4()}.pdf"
                new_hash = hashlib.sha256(improved).hexdigest()
                await asyncio.to_thread(
                    storage_client.put_object,
                    bucket_name=settings.RUSTFS_BUCKET_NAME,
                    object_name=new_name,
                    data=io.BytesIO(improved),
                    length=len(improved),
                    content_type="application/pdf",
                )

        async with AsyncSession(engine) as db:
            await db.execute(
                update(Archive)
                .where(Archive.id == archive_id, Archive.object_name == object_name)
                .values(
                    object_name=new_name,
                    processed_at=datetime.now(UTC),
                    **({"file_sha256": new_hash} if new_hash else {}),
                )
            )
            await db.commit()

        if new_name != object_name:
            # Pages that are open now still hold links to the old file
            await ctx["redis"].enqueue_job(
                "remove_object_task",
                object_name,
                _defer_by=SIGNED_URL_LIFETIME + timedelta(minutes=5),
            )
    await ctx["redis"].enqueue_job("process_archive_task")


async def hash_files_task(_ctx) -> None:
    """Note the hash of files stored before hashes were kept, or changed by hand."""
    storage_client = await asyncio.to_thread(get_storage_client)
    while True:
        async with AsyncSession(engine) as db:
            waiting = (
                await db.execute(
                    select(Archive.id, Archive.object_name)
                    .where(Archive.file_sha256.is_(None), Archive.deleted_at.is_(None))
                    .limit(1)
                )
            ).first()
        if waiting is None:
            return
        archive_id, object_name = waiting
        try:
            content = await asyncio.to_thread(_read_object, storage_client, object_name)
            file_hash = hashlib.sha256(content).hexdigest()
        except S3Error as error:
            if error.code != "NoSuchKey":
                raise
            file_hash = ""
        async with AsyncSession(engine) as db:
            await db.execute(
                update(Archive)
                .where(Archive.id == archive_id, Archive.object_name == object_name)
                .values(file_sha256=file_hash)
            )
            await db.commit()


async def remove_object_task(_ctx, object_name: str) -> None:
    """Delete a stored file, unless an archive still uses it."""
    async with AsyncSession(engine) as db:
        in_use = (
            await db.execute(
                select(Archive.id).where(Archive.object_name == object_name).limit(1)
            )
        ).first()
    if in_use:
        return
    storage_client = await asyncio.to_thread(get_storage_client)
    await asyncio.to_thread(
        storage_client.remove_object,
        bucket_name=settings.RUSTFS_BUCKET_NAME,
        object_name=object_name,
    )


# Longer than anyone needs to finish the form after adding a file to it
_ATTACHMENT_WAITS = timedelta(days=1)


async def remove_unused_attachments_task(_ctx) -> None:
    """Delete attachments whose archive was never saved."""
    async with AsyncSession(engine) as db:
        object_names = (
            await db.execute(
                delete(ArchiveAttachment)
                .where(
                    ArchiveAttachment.archive_id.is_(None),
                    ArchiveAttachment.created_at
                    < datetime.now(UTC) - _ATTACHMENT_WAITS,
                )
                .returning(ArchiveAttachment.object_name)
            )
        ).scalars().all()
        await db.commit()
    for object_name in object_names:
        await remove_object_task(_ctx, object_name)


class WorkerSettings:
    """ARQ worker settings"""

    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    functions: ClassVar[list] = [
        func(process_archive_task, keep_result=0, timeout=20 * 60),
        remove_object_task,
    ]
    # Uploads start their job themselves. This picks up what a restart interrupted.
    cron_jobs: ClassVar[list] = [
        cron(
            process_archive_task,
            minute=set(range(0, 60, 5)),
            run_at_startup=True,
            keep_result=0,
            timeout=20 * 60,
        ),
        cron(remove_unused_attachments_task, minute=17, keep_result=0),
        cron(
            hash_files_task,
            minute=37,
            run_at_startup=True,
            keep_result=0,
            timeout=20 * 60,
        ),
    ]

    # The cron job above picks up what an interrupted job left, so ARQ need not
    retry_jobs = False
    max_tries = 1
    # On shutdown (e.g. a deploy) give the running job a chance to finish first; keep it
    # below the worker's stop_grace_period in docker-compose.yml
    job_completion_wait = 60


_redis_pools: WeakKeyDictionary[asyncio.AbstractEventLoop, ArqRedis] = (
    WeakKeyDictionary()
)


async def get_redis_pool() -> ArqRedis:
    """Get the ARQ Redis pool for the running event loop, creating it once"""
    loop = asyncio.get_running_loop()
    pool = _redis_pools.get(loop)
    if pool is None:
        pool = await create_pool(WorkerSettings.redis_settings)
        _redis_pools[loop] = pool
    return pool
