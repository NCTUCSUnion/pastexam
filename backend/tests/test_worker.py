import asyncio
import hashlib
import io
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pikepdf
import pypdfium2
import pytest
from minio.error import S3Error
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import delete, select, update

from app import worker
from app.models.models import (
    Archive,
    ArchiveAttachment,
    ArchiveType,
    Course,
    OperationLog,
    ReviewItem,
)
from app.utils import jobs
from app.utils.activity import TAIPEI


@pytest.mark.asyncio
async def test_get_redis_pool(monkeypatch):
    async def fake_create_pool(settings):
        return f"pool-for-{settings}"

    monkeypatch.setattr(jobs, "create_pool", fake_create_pool)
    pool = await jobs.get_redis_pool()
    assert pool == f"pool-for-{worker.WorkerSettings.redis_settings}"


@pytest.mark.asyncio
async def test_get_redis_pool_is_reused_within_an_event_loop():
    first = await jobs.get_redis_pool()
    second = await jobs.get_redis_pool()
    assert first is second
    assert await first.ping()


class FakeObject:
    def __init__(self, data: bytes):
        self._data = data

    def read(self):
        return self._data

    def close(self):
        pass

    def release_conn(self):
        pass


class ProcessingStorage:
    def __init__(self, objects):
        self.objects = objects

    def get_object(self, bucket_name, object_name):
        return FakeObject(self.objects[object_name])

    def put_object(self, *, bucket_name, object_name, data, length, content_type):
        self.objects[object_name] = data.read(length)

    def remove_object(self, *, bucket_name, object_name):
        del self.objects[object_name]


@pytest.fixture
async def uploaded(session_maker, make_user, monkeypatch):
    """An uploaded archive that waits for the worker, and what storage holds."""
    monkeypatch.setattr(worker, "engine", session_maker.kw["bind"])
    user = await make_user()
    name = f"archives/1/{uuid.uuid4()}.pdf"
    storage = ProcessingStorage({name: b"original"})
    monkeypatch.setattr(worker, "get_storage_client", lambda: storage)
    monkeypatch.setattr(worker, "check_pdf", AsyncMock(return_value="safe"))
    async with session_maker() as session:
        # Anything left waiting by other tests would come first
        await session.execute(
            update(Archive)
            .where(Archive.processed_at.is_(None))
            .values(processed_at=datetime.now(UTC))
        )
        course = Course(name=f"Worker {uuid.uuid4().hex[:8]}", category="general")
        session.add(course)
        await session.flush()
        archive = Archive(
            name="final",
            academic_year=2024,
            archive_type=ArchiveType.FINAL,
            professor="Prof",
            object_name=name,
            course_id=course.id,
            uploader_id=user.id,
        )
        session.add(archive)
        await session.commit()
        ids = archive.id, course.id
    yield SimpleNamespace(id=ids[0], name=name, storage=storage)
    async with session_maker() as session:
        await session.execute(delete(ReviewItem).where(ReviewItem.archive_id == ids[0]))
        await session.execute(delete(Archive).where(Archive.id == ids[0]))
        await session.execute(delete(Course).where(Course.id == ids[1]))
        await session.commit()


async def _items(session_maker, archive_id):
    async with session_maker() as session:
        rows = await session.execute(
            select(ReviewItem.type, ReviewItem.details)
            .where(ReviewItem.archive_id == archive_id)
            .order_by(ReviewItem.id)
        )
        return [tuple(row) for row in rows]


async def _stored(session_maker, archive_id):
    async with session_maker() as session:
        return await session.get(Archive, archive_id)


@pytest.mark.asyncio
async def test_processing_replaces_the_file(uploaded, session_maker, monkeypatch):
    monkeypatch.setattr(
        worker, "_improve", AsyncMock(return_value=(b"smaller", [], []))
    )
    redis = AsyncMock()

    await worker.process_archive_task({"redis": redis})

    archive = await _stored(session_maker, uploaded.id)
    assert archive.processed_at is not None
    assert archive.object_name != uploaded.name
    assert uploaded.storage.objects[archive.object_name] == b"smaller"
    assert archive.file_sha256 == hashlib.sha256(b"smaller").hexdigest()
    # Links to the old file work for up to two hours, so it is deleted later
    assert uploaded.name in uploaded.storage.objects
    removal = redis.enqueue_job.await_args_list[0]
    assert removal.args == ("remove_object_task", uploaded.name)
    assert removal.kwargs["_defer_by"] > timedelta(hours=2)
    # Then looks for the next file
    assert redis.enqueue_job.await_args_list[1].args == ("process_archive_task",)


def _photographed_exam(*turned: int) -> bytes:
    """Large photos of a page of text, each turned clockwise by that many degrees."""
    size = (2480, 3508)
    page = Image.effect_noise(size, 20).point(lambda value: 200 + value // 5)
    for line in range(24):
        ImageDraw.Draw(page).text(
            (240, 240 + line * 124),
            f"{line + 1}. Explain the time complexity of merge sort.",
            font=ImageFont.load_default(80),
            fill=0,
        )
    first, *others = [
        page.convert("RGB").rotate(-angle, expand=True) for angle in turned
    ]
    output = io.BytesIO()
    first.save(
        output, "PDF", save_all=True, append_images=others, resolution=300, quality=95
    )
    return output.getvalue()


def _pages(content: bytes) -> list[tuple[int, bool]]:
    """Per page how far it is turned, and whether its text can be found."""
    with pikepdf.open(io.BytesIO(content)) as pdf:
        turns = [int(page.get("/Rotate", 0)) for page in pdf.pages]
    with pypdfium2.PdfDocument(content) as pdf:
        texts = [page.get_textpage().get_text_range() for page in pdf]
    return [
        (turn, "complexity of merge sort" in text)
        for turn, text in zip(turns, texts, strict=True)
    ]


@pytest.mark.asyncio
async def test_an_upload_gets_smaller_upright_and_searchable(uploaded, session_maker):
    original = _photographed_exam(90)
    uploaded.storage.objects[uploaded.name] = original

    await worker.process_archive_task({"redis": AsyncMock()})

    archive = await _stored(session_maker, uploaded.id)
    stored = uploaded.storage.objects[archive.object_name]
    assert _pages(stored) == [(270, True)]
    assert len(stored) < len(original) * 0.8
    assert await _items(session_maker, uploaded.id) == []


@pytest.mark.asyncio
async def test_every_step_that_fails_is_reported(uploaded, session_maker):
    # What is stored here is no PDF
    await worker.process_archive_task({"redis": AsyncMock()})

    assert (await _stored(session_maker, uploaded.id)).object_name == uploaded.name
    assert await _items(session_maker, uploaded.id) == [
        (
            "processing_failed",
            {"failed": ["compress", "turn", "ocr"], "kept_original": True},
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict", ["unsafe", "unreadable"])
async def test_a_worse_result_is_not_used(
    uploaded, session_maker, monkeypatch, verdict
):
    monkeypatch.setattr(worker, "_improve", AsyncMock(return_value=(b"broken", [], [])))
    monkeypatch.setattr(worker, "check_pdf", AsyncMock(return_value=verdict))

    await worker.process_archive_task({"redis": AsyncMock()})

    archive = await _stored(session_maker, uploaded.id)
    assert archive.processed_at is not None
    assert archive.object_name == uploaded.name
    assert uploaded.storage.objects == {uploaded.name: b"original"}
    ((item_type, details),) = await _items(session_maker, uploaded.id)
    assert item_type == "processing_failed"
    assert details == {"failed": ["check"], "kept_original": True}


@pytest.mark.asyncio
async def test_a_file_that_keeps_failing_is_left_alone(
    uploaded, session_maker, monkeypatch
):
    improve = AsyncMock(side_effect=RuntimeError("crash"))
    monkeypatch.setattr(worker, "_improve", improve)

    for _ in range(2):
        with pytest.raises(RuntimeError):
            await worker.process_archive_task({"redis": AsyncMock()})
        assert (await _stored(session_maker, uploaded.id)).processed_at is None
    await worker.process_archive_task({"redis": AsyncMock()})

    archive = await _stored(session_maker, uploaded.id)
    assert improve.await_count == 2
    assert archive.processed_at is not None
    assert archive.object_name == uploaded.name
    ((item_type, details),) = await _items(session_maker, uploaded.id)
    assert item_type == "processing_failed"
    assert details["failed"] == ["interrupted"]


@pytest.mark.asyncio
async def test_problems_are_left_to_an_admin_once(uploaded, session_maker, monkeypatch):
    improve = AsyncMock(return_value=(b"smaller", ["ocr"], [2, 3]))
    monkeypatch.setattr(worker, "_improve", improve)
    for pages in ([2, 3], [3]):
        improve.return_value = (b"smaller", ["ocr"], pages)
        async with session_maker() as session:
            (await session.get(Archive, uploaded.id)).processed_at = None
            await session.commit()
        await worker.process_archive_task({"redis": AsyncMock()})

    assert await _items(session_maker, uploaded.id) == [
        ("processing_failed", {"failed": ["ocr"], "kept_original": True}),
        ("orientation", {"pages": [3]}),
    ]


@pytest.mark.asyncio
async def test_problems_are_noted_even_when_redis_stops(
    uploaded, session_maker, monkeypatch
):
    monkeypatch.setattr(
        worker, "_improve", AsyncMock(return_value=(b"smaller", ["ocr"], [2]))
    )
    redis = AsyncMock()
    redis.enqueue_job.side_effect = ConnectionError

    with pytest.raises(ConnectionError):  # from looking for the next file
        await worker.process_archive_task({"redis": redis})

    assert (await _stored(session_maker, uploaded.id)).processed_at is not None
    assert await _items(session_maker, uploaded.id) == [
        ("processing_failed", {"failed": ["ocr"], "kept_original": False}),
        ("orientation", {"pages": [2]}),
    ]


@pytest.mark.asyncio
async def test_pages_with_a_waiting_correction_are_not_asked_about_again(
    uploaded, session_maker
):
    await _corrected(session_maker, uploaded.id)
    async with session_maker() as session:
        await worker.add_archive_item(
            session, worker.ReviewItemType.ORIENTATION, uploaded.id, {"pages": [3]}
        )
        await session.commit()
    assert await _items(session_maker, uploaded.id) == [
        ("orientation", {"pages": [2, 3], "turns": {"3": 1}})
    ]


async def _corrected(session_maker, archive_id):
    async with session_maker() as session:
        session.add(
            ReviewItem(
                type="orientation",
                title="Exam",
                archive_id=archive_id,
                details={"pages": [2, 3], "turns": {"3": 1}},
                handled_at=datetime.now(UTC),
            )
        )
        (await session.get(Archive, archive_id)).processed_at = datetime.now(UTC)
        await session.commit()


@pytest.mark.asyncio
async def test_corrected_pages_are_turned_once(uploaded, session_maker, monkeypatch):
    turn = AsyncMock(return_value=b"turned")
    monkeypatch.setattr(worker, "_turn_pages", turn)
    await _corrected(session_maker, uploaded.id)

    redis = AsyncMock()
    for _ in range(2):
        await worker.process_archive_task({"redis": redis})

    turn.assert_awaited_once_with(b"original", {"3": 1})
    archive = await _stored(session_maker, uploaded.id)
    assert uploaded.storage.objects[archive.object_name] == b"turned"
    assert archive.file_sha256 == hashlib.sha256(b"turned").hexdigest()
    jobs = [call.args[0] for call in redis.enqueue_job.await_args_list]
    assert jobs == ["remove_object_task", "process_archive_task"]


@pytest.mark.asyncio
async def test_a_corrected_page_is_upright_and_read_again(uploaded, session_maker):
    uploaded.storage.objects[uploaded.name] = _photographed_exam(0, 0, 270)
    await _corrected(session_maker, uploaded.id)

    await worker.process_archive_task({"redis": AsyncMock()})

    archive = await _stored(session_maker, uploaded.id)
    # Only the page that was turned is read
    assert _pages(uploaded.storage.objects[archive.object_name]) == [
        (0, False),
        (0, False),
        (90, True),
    ]


@pytest.mark.asyncio
async def test_pages_that_cannot_be_turned_are_reported(
    uploaded, session_maker, monkeypatch
):
    monkeypatch.setattr(
        worker, "_turn_pages", AsyncMock(side_effect=worker.PdfStepError("rotate"))
    )
    await _corrected(session_maker, uploaded.id)

    await worker.process_archive_task({"redis": AsyncMock()})

    assert (await _stored(session_maker, uploaded.id)).object_name == uploaded.name
    assert await _items(session_maker, uploaded.id) == [
        ("orientation", {"pages": [2, 3]}),
        ("processing_failed", {"failed": ["rotate"], "kept_original": True}),
    ]


@pytest.mark.asyncio
async def test_an_interrupted_correction_is_tried_again(
    uploaded, session_maker, monkeypatch
):
    # A deploy cancels the running job
    turn = AsyncMock(side_effect=[asyncio.CancelledError, b"turned"])
    monkeypatch.setattr(worker, "_turn_pages", turn)
    await _corrected(session_maker, uploaded.id)

    with pytest.raises(asyncio.CancelledError):
        await worker.process_archive_task({"redis": AsyncMock()})
    await worker.process_archive_task({"redis": AsyncMock()})

    archive = await _stored(session_maker, uploaded.id)
    assert uploaded.storage.objects[archive.object_name] == b"turned"
    assert await _items(session_maker, uploaded.id) == [
        ("orientation", {"pages": [2, 3]})
    ]


@pytest.mark.asyncio
async def test_a_correction_that_is_always_interrupted_is_reported(
    uploaded, session_maker, monkeypatch
):
    turn = AsyncMock(side_effect=asyncio.CancelledError)
    monkeypatch.setattr(worker, "_turn_pages", turn)
    await _corrected(session_maker, uploaded.id)

    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            await worker.process_archive_task({"redis": AsyncMock()})
    await worker.process_archive_task({"redis": AsyncMock()})

    assert turn.await_count == 2
    assert await _items(session_maker, uploaded.id) == [
        ("orientation", {"pages": [2, 3]}),
        ("processing_failed", {"failed": ["rotate"], "kept_original": True}),
    ]


@pytest.mark.asyncio
async def test_files_without_a_hash_get_one(uploaded, session_maker):
    async with session_maker() as session:
        # Those of other tests are not in this storage
        await session.execute(
            update(Archive)
            .where(Archive.file_sha256.is_(None), Archive.id != uploaded.id)
            .values(file_sha256="")
        )
        await session.commit()

    await worker.hash_files_task({})
    archive = await _stored(session_maker, uploaded.id)
    assert archive.file_sha256 == hashlib.sha256(b"original").hexdigest()


@pytest.mark.asyncio
async def test_a_missing_file_does_not_stop_the_hashing(
    uploaded, session_maker, monkeypatch
):
    missing = S3Error(None, "NoSuchKey", "", "", "", "")
    monkeypatch.setattr(uploaded.storage, "get_object", Mock(side_effect=missing))
    await worker.hash_files_task({})
    assert (await _stored(session_maker, uploaded.id)).file_sha256 == ""


@pytest.mark.asyncio
async def test_an_unreadable_file_does_not_stop_the_hashing(
    uploaded, session_maker, monkeypatch
):
    async with session_maker() as session:
        archive = await session.get(Archive, uploaded.id)
        await session.execute(
            update(Archive)
            .where(Archive.file_sha256.is_(None), Archive.id != uploaded.id)
            .values(file_sha256="")
        )
        broken = Archive(
            **archive.model_dump(exclude={"id", "object_name"}), object_name="broken"
        )
        session.add(broken)
        await session.commit()
        broken_id = broken.id
    read = worker._read_object

    def read_object(storage_client, object_name):
        if object_name == "broken":
            raise S3Error(None, "InternalError", "", "", "", "")
        return read(storage_client, object_name)

    monkeypatch.setattr(worker, "_read_object", read_object)
    await worker.hash_files_task({})

    assert (await _stored(session_maker, uploaded.id)).file_sha256
    async with session_maker() as session:
        broken = await session.get(Archive, broken_id)
        assert broken.file_sha256 is None  # tried again an hour later
        await session.delete(broken)
        await session.commit()


@pytest.mark.asyncio
async def test_removing_a_file_checks_that_it_is_unused(uploaded):
    uploaded.storage.objects["archives/1/old.pdf"] = b"old"

    await worker.remove_object_task({}, uploaded.name)
    await worker.remove_object_task({}, "archives/1/old.pdf")

    assert uploaded.storage.objects == {uploaded.name: b"original"}


@pytest.mark.asyncio
async def test_attachments_that_no_archive_took_are_removed(
    uploaded, session_maker, monkeypatch
):
    old = datetime.now(UTC) - timedelta(days=2)
    rows = {
        "forgotten": {"created_at": old},
        "just added": {},
        "used": {"created_at": old, "archive_id": uploaded.id},
    }
    names = {name: f"attachments/{uuid.uuid4()}.c" for name in rows}
    uploaded.storage.objects.update({names[name]: b"x" for name in rows})
    async with session_maker() as session:
        session.add_all(
            ArchiveAttachment(name="a.c", size=1, object_name=names[name], **values)
            for name, values in rows.items()
        )
        await session.commit()

    # A file that cannot be deleted now is left for the next run
    monkeypatch.setattr(uploaded.storage, "remove_object", Mock(side_effect=OSError))
    await worker.remove_unused_attachments_task({})
    monkeypatch.undo()
    monkeypatch.setattr(worker, "engine", session_maker.kw["bind"])
    monkeypatch.setattr(worker, "get_storage_client", lambda: uploaded.storage)
    assert names["forgotten"] in uploaded.storage.objects
    await worker.remove_unused_attachments_task({})

    kept = {names["just added"], names["used"]}
    assert set(uploaded.storage.objects) == {uploaded.name, *kept}
    ours = ArchiveAttachment.object_name.in_(names.values())
    async with session_maker() as session:
        left = await session.execute(select(ArchiveAttachment.object_name).where(ours))
        assert set(left.scalars()) == kept
        await session.execute(delete(ArchiveAttachment).where(ours))
        await session.commit()


@pytest.mark.asyncio
async def test_many_downloads_are_listed_once_a_day(session_maker, make_user):
    user = await make_user()
    today = datetime.now(TAIPEI).date()

    async def download(count):
        async with session_maker() as session:
            session.add(
                OperationLog(user_id=user.id, action="download", file_count=count)
            )
            await session.commit()

    async def listed():
        async with session_maker() as session:
            rows = await session.execute(
                select(ReviewItem).where(
                    ReviewItem.type == "downloads", ReviewItem.title == user.name
                )
            )
            return rows.scalars().all()

    try:
        await download(100)
        await worker.flag_downloads_task({})
        assert await listed() == []

        for total in (101, 102):
            await download(1)
            await worker.flag_downloads_task({})
            (item,) = await listed()
            assert item.details == {
                "user_id": user.id,
                "day": today.isoformat(),
                "count": total,
            }

        # Handled: not again on the same day
        async with session_maker() as session:
            await session.execute(
                update(ReviewItem)
                .where(ReviewItem.id == item.id)
                .values(handled_at=datetime.now(UTC))
            )
            await session.commit()
        await download(50)
        await worker.flag_downloads_task({})
        (item,) = await listed()
        assert item.details["count"] == 102
    finally:
        async with session_maker() as session:
            await session.execute(
                delete(ReviewItem).where(ReviewItem.type == "downloads")
            )
            await session.execute(
                delete(OperationLog).where(OperationLog.user_id == user.id)
            )
            await session.commit()
