import asyncio
import hashlib
import io
import json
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

from app.api.services.notifications import shown_now
from app.core.config import settings
from app.db.init_db import engine
from app.models.models import (
    Archive,
    ArchiveAttachment,
    Course,
    CourseSubscription,
    Notification,
    PushSubscription,
    PushType,
    ReviewItem,
    ReviewItemType,
    User,
)
from app.utils.activity import TAIPEI
from app.utils.archive_processing import (
    COMPRESSING,
    READING_TEXT,
    count_attempt,
    set_step,
)
from app.utils.operation_log import delete_old_logs
from app.utils.pdf_processing import PdfStepError, run_step, unsure_pages_file
from app.utils.pdf_safety import SAFE, check_pdf
from app.utils.push import PushDeviceAddress, PushMessage, send_push
from app.utils.review_items import add_archive_item, flag_many_downloads
from app.utils.storage import SIGNED_URL_LIFETIME, get_storage_client
from app.utils.system_checks import (
    WORKER_SEEN_EVERY_SECONDS,
    check_system,
    report_worker_alive,
    report_worker_start,
)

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


async def _improve(
    archive_id: int, content: bytes
) -> tuple[bytes, list[str], list[int]]:
    """The PDF, smaller, upright and searchable as far as that worked, the steps that
    failed, and the pages whose direction someone should look at."""
    failed = []
    unsure = []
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
            try:
                if await run_step(name, current, target):
                    current = target
            except PdfStepError:
                failed.append(name)
            if unsure_pages_file(target).exists():
                unsure = json.loads(unsure_pages_file(target).read_text())
        return current.read_bytes(), failed, unsure


async def _replace_file(
    ctx, archive_id: int, old_name: str, content: bytes, **values
) -> None:
    """Store a new file for an archive and delete the old one later."""
    # A new name, since browsers keep what they loaded under the old one
    folder, _ = os.path.split(old_name)
    new_name = f"{folder}/{uuid.uuid4()}.pdf"
    storage_client = await asyncio.to_thread(get_storage_client)
    await asyncio.to_thread(
        storage_client.put_object,
        bucket_name=settings.RUSTFS_BUCKET_NAME,
        object_name=new_name,
        data=io.BytesIO(content),
        length=len(content),
        content_type="application/pdf",
    )
    async with AsyncSession(engine) as db:
        await db.execute(
            update(Archive)
            .where(Archive.id == archive_id, Archive.object_name == old_name)
            .values(
                object_name=new_name,
                file_sha256=hashlib.sha256(content).hexdigest(),
                **values,
            )
        )
        await db.commit()
    # Pages that are open now still hold links to the old file
    await ctx["redis"].enqueue_job(
        "remove_object_task",
        old_name,
        _defer_by=SIGNED_URL_LIFETIME + timedelta(minutes=5),
    )


async def _report_failure(archive_id: int, failed: list[str], kept: bool) -> None:
    async with AsyncSession(engine) as db:
        await add_archive_item(
            db,
            ReviewItemType.PROCESSING_FAILED,
            archive_id,
            {"failed": failed, "kept_original": kept},
        )
        await db.commit()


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

        content = improved = None
        failed, unsure = [], []
        # Counted first: a file that takes the whole worker down is not tried forever
        if await count_attempt(archive_id) > _MAX_PROCESSING_ATTEMPTS:
            logger.error("Leaving archive %s as it was uploaded", archive_id)
            failed = ["interrupted"]
        else:
            storage_client = await asyncio.to_thread(get_storage_client)
            content = await asyncio.to_thread(_read_object, storage_client, object_name)
            improved, failed, unsure = await _improve(archive_id, content)
            if improved != content and await check_pdf(improved) != SAFE:
                improved = content
                failed.append("check")

        done = {"processed_at": datetime.now(UTC)}
        if improved != content:
            await _replace_file(ctx, archive_id, object_name, improved, **done)
        else:
            async with AsyncSession(engine) as db:
                await db.execute(
                    update(Archive)
                    .where(Archive.id == archive_id, Archive.object_name == object_name)
                    .values(**done)
                )
                await db.commit()
        if failed:
            await _report_failure(archive_id, failed, kept=improved == content)
        if unsure:
            async with AsyncSession(engine) as db:
                await add_archive_item(
                    db, ReviewItemType.ORIENTATION, archive_id, {"pages": unsure}
                )
                await db.commit()
    await ctx["redis"].enqueue_job("process_archive_task")


async def _turn_pages(content: bytes, turns: dict[str, int]) -> bytes:
    """The PDF with pages turned, and with their text read again."""
    with tempfile.TemporaryDirectory(prefix="pastexam-pdf-") as folder:
        original, turned, reread = (
            Path(folder) / f"{name}.pdf" for name in ("original", "turned", "reread")
        )
        original.write_bytes(content)
        await run_step("rotate", original, turned, json.dumps(turns))
        try:
            await run_step("reread", turned, reread, ",".join(sorted(turns, key=int)))
        except PdfStepError:
            return turned.read_bytes()  # upright, but found by its old text
        return reread.read_bytes()


async def turn_pages_task(ctx) -> None:
    """Turn the pages of the exams whose direction an admin has corrected."""
    while await _turn_next_file(ctx):
        # Uploads that came meanwhile were left to whoever held the lock
        await ctx["redis"].enqueue_job("process_archive_task")


async def _turn_next_file(ctx) -> bool:
    async with _processing:
        async with AsyncSession(engine) as db:
            row = (
                await db.execute(
                    select(ReviewItem.id, ReviewItem.details, Archive)
                    .join(Archive, Archive.id == ReviewItem.archive_id)
                    .where(
                        ReviewItem.type == ReviewItemType.ORIENTATION.value,
                        ReviewItem.details.has_key("turns"),
                        Archive.deleted_at.is_(None),
                    )
                    .order_by(ReviewItem.id)
                    .limit(1)
                )
            ).first()
            if row is None:
                return False
            item_id, details, archive = row
            # Done before the work: turning the pages twice would be wrong
            turns = details["turns"]
            await db.execute(
                update(ReviewItem)
                .where(ReviewItem.id == item_id)
                .values(details={"pages": details["pages"], "turned": turns})
            )
            archive_id, object_name = archive.id, archive.object_name
            await db.commit()
        try:
            storage_client = await asyncio.to_thread(get_storage_client)
            content = await asyncio.to_thread(_read_object, storage_client, object_name)
            turned = await _turn_pages(content, turns)
            if await check_pdf(turned) != SAFE:
                raise PdfStepError("check")
            await _replace_file(ctx, archive_id, object_name, turned)
        except Exception:
            logger.exception("Could not turn pages of archive %s", archive_id)
            await _report_failure(archive_id, ["rotate"], kept=True)
        return True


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
            (
                await db.execute(
                    delete(ArchiveAttachment)
                    .where(
                        ArchiveAttachment.archive_id.is_(None),
                        ArchiveAttachment.created_at
                        < datetime.now(UTC) - _ATTACHMENT_WAITS,
                    )
                    .returning(ArchiveAttachment.object_name)
                )
            )
            .scalars()
            .all()
        )
        await db.commit()
    for object_name in object_names:
        await remove_object_task(_ctx, object_name)


async def _push(push_type: PushType, message: PushMessage, *conditions) -> None:
    """Send a message to the devices that want its type and meet the conditions."""
    async with AsyncSession(engine) as db:
        rows = await db.execute(
            select(
                PushSubscription.id,
                PushSubscription.endpoint,
                PushSubscription.p256dh,
                PushSubscription.auth,
            )
            .join(User, User.id == PushSubscription.user_id)
            .where(
                User.deleted_at.is_(None),
                PushSubscription.muted_types.any(push_type.value).is_(False),
                *conditions,
            )
        )
        devices = [PushDeviceAddress(*row) for row in rows]
    gone = await send_push(devices, message)
    if gone:
        async with AsyncSession(engine) as db:
            await db.execute(
                delete(PushSubscription).where(PushSubscription.id.in_(gone))
            )
            await db.commit()


async def push_announcements_task(_ctx) -> None:
    """Push the announcements users can see since the last time this ran."""
    async with AsyncSession(engine) as db:
        # Marked before sending, so none is ever sent twice. Also marked while push is
        # disabled: enabling it must not send all the old ones.
        announcements = (
            await db.execute(
                update(Notification)
                .where(Notification.pushed_at.is_(None), shown_now())
                .values(pushed_at=datetime.now(UTC))
                .returning(Notification.id, Notification.title)
                .execution_options(synchronize_session=False)
            )
        ).all()
        await db.commit()
    for announcement_id, title in announcements:
        await _push(
            PushType.ANNOUNCEMENT,
            PushMessage(
                title="系統公告",
                body=title,
                url="/archive?notifications=open",
                tag=f"announcement-{announcement_id}",
            ),
        )


async def push_exam_task(_ctx, archive_id: int) -> None:
    """Push a new exam to the users who subscribed to its course, but its uploader."""
    async with AsyncSession(engine) as db:
        row = (
            await db.execute(
                select(Archive, Course.name)
                .join(Course, Course.id == Archive.course_id)
                .where(Archive.id == archive_id, Archive.deleted_at.is_(None))
            )
        ).one_or_none()
    if row is None:
        return
    archive, course_name = row
    subscribers = select(CourseSubscription.user_id).where(
        CourseSubscription.course_id == archive.course_id,
        CourseSubscription.user_id.is_distinct_from(archive.uploader_id),
    )
    await _push(
        PushType.COURSE_EXAM,
        PushMessage(
            title=course_name,
            body=f"新考古題：{archive.academic_year} {archive.professor} {archive.name}",
            url=f"/archive?course={archive.course_id}&archive={archive.id}",
            # The newest of several uploads replaces the others
            tag=f"course-{archive.course_id}",
        ),
        PushSubscription.user_id.in_(subscribers),
    )


async def push_report_result_task(_ctx, item_id: int) -> None:
    """Tell a user that their report was handled."""
    async with AsyncSession(engine) as db:
        item = await db.get(ReviewItem, item_id)
    if item is None or item.reporter_id is None:
        return
    await _push(
        PushType.REPORT_RESULT,
        PushMessage(
            title="回報已處理",
            body=item.title,
            url="/archive?reports=open",
            tag=f"report-{item.id}",
        ),
        PushSubscription.user_id == item.reporter_id,
    )


async def delete_old_logs_task(_ctx) -> None:
    async with AsyncSession(engine) as db:
        deleted = await delete_old_logs(db)
    logger.info("Deleted %d old operation log records", deleted)


async def flag_downloads_task(_ctx) -> None:
    today = datetime.now(TAIPEI).date()
    async with AsyncSession(engine) as db:
        # Yesterday too, for what came after its last run
        for day in (today - timedelta(days=1), today):
            await flag_many_downloads(db, day)
        await db.commit()


async def check_system_task(_ctx) -> None:
    await check_system()


async def _report_alive() -> None:
    """Keep telling the system status page that this worker runs."""
    while True:
        await asyncio.sleep(WORKER_SEEN_EVERY_SECONDS)
        try:
            await report_worker_alive()
        except Exception:
            logger.warning("Could not report that the worker runs", exc_info=True)


async def start_reporting(ctx) -> None:
    try:
        await report_worker_start()
    except Exception:
        # Not worth keeping uploads waiting for
        logger.warning("Could not report that the worker started", exc_info=True)
    ctx["reporting"] = asyncio.create_task(_report_alive())


async def stop_reporting(ctx) -> None:
    ctx["reporting"].cancel()


class WorkerSettings:
    """ARQ worker settings"""

    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    functions: ClassVar[list] = [
        func(process_archive_task, keep_result=0, timeout=20 * 60),
        func(turn_pages_task, keep_result=0, timeout=20 * 60),
        remove_object_task,
        func(push_announcements_task, keep_result=0, timeout=10 * 60),
        func(push_exam_task, keep_result=0, timeout=10 * 60),
        func(push_report_result_task, keep_result=0, timeout=10 * 60),
    ]
    cron_jobs: ClassVar[list] = [
        # Uploads start their job themselves. This picks up what a restart interrupted.
        cron(
            process_archive_task,
            minute=set(range(0, 60, 5)),
            run_at_startup=True,
            keep_result=0,
            timeout=20 * 60,
        ),
        # The same, for corrected pages
        cron(
            turn_pages_task,
            minute=set(range(2, 60, 5)),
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
        # Every minute, for announcements that start later
        cron(push_announcements_task, keep_result=0, timeout=10 * 60),
        # 03:40 in Taiwan
        cron(delete_old_logs_task, hour=19, minute=40, keep_result=0),
        cron(flag_downloads_task, minute=7, keep_result=0),
        cron(check_system_task, minute=0, run_at_startup=True, keep_result=0),
    ]
    on_startup = start_reporting
    on_shutdown = stop_reporting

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
