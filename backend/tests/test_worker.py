import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from minio.error import S3Error
from sqlalchemy import delete, select, update

from app import worker
from app.models.models import Archive, ArchiveAttachment, ArchiveType, Course


@pytest.mark.asyncio
async def test_get_redis_pool(monkeypatch):
    async def fake_create_pool(settings):
        return f"pool-for-{settings}"

    monkeypatch.setattr(worker, "create_pool", fake_create_pool)
    pool = await worker.get_redis_pool()
    assert pool == f"pool-for-{worker.WorkerSettings.redis_settings}"


@pytest.mark.asyncio
async def test_get_redis_pool_is_reused_within_an_event_loop():
    first = await worker.get_redis_pool()
    second = await worker.get_redis_pool()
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
        await session.execute(delete(Archive).where(Archive.id == ids[0]))
        await session.execute(delete(Course).where(Course.id == ids[1]))
        await session.commit()


async def _stored(session_maker, archive_id):
    async with session_maker() as session:
        return await session.get(Archive, archive_id)


@pytest.mark.asyncio
async def test_processing_replaces_the_file(uploaded, session_maker, monkeypatch):
    monkeypatch.setattr(worker, "_improve", AsyncMock(return_value=b"smaller"))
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


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict", ["unsafe", "unreadable"])
async def test_a_worse_result_is_not_used(
    uploaded, session_maker, monkeypatch, verdict
):
    monkeypatch.setattr(worker, "_improve", AsyncMock(return_value=b"broken"))
    monkeypatch.setattr(worker, "check_pdf", AsyncMock(return_value=verdict))

    await worker.process_archive_task({"redis": AsyncMock()})

    archive = await _stored(session_maker, uploaded.id)
    assert archive.processed_at is not None
    assert archive.object_name == uploaded.name
    assert uploaded.storage.objects == {uploaded.name: b"original"}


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
async def test_removing_a_file_checks_that_it_is_unused(uploaded):
    uploaded.storage.objects["archives/1/old.pdf"] = b"old"

    await worker.remove_object_task({}, uploaded.name)
    await worker.remove_object_task({}, "archives/1/old.pdf")

    assert uploaded.storage.objects == {uploaded.name: b"original"}


@pytest.mark.asyncio
async def test_attachments_that_no_archive_took_are_removed(uploaded, session_maker):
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

    await worker.remove_unused_attachments_task({})

    kept = {names["just added"], names["used"]}
    assert set(uploaded.storage.objects) == {uploaded.name, *kept}
    ours = ArchiveAttachment.object_name.in_(names.values())
    async with session_maker() as session:
        left = await session.execute(select(ArchiveAttachment.object_name).where(ours))
        assert set(left.scalars()) == kept
        await session.execute(delete(ArchiveAttachment).where(ours))
        await session.commit()
