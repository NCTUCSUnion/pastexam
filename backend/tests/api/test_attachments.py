import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select, update

from app.core.config import settings
from app.main import app
from app.models.models import (
    Archive,
    ArchiveAttachment,
    ArchiveType,
    Course,
    CourseCategory,
    UserRoles,
)
from app.utils.auth import get_current_user
from app.utils.rate_limit import KEY_PREFIX
from app.utils.redis import get_redis
from app.utils.virus_scan import VirusScanUnavailableError

MODULE = "app.api.services.attachments"


class FakeStorage:
    def __init__(self):
        self.objects = {}

    def put_object(self, *, object_name, data, content_type, **_kwargs):
        self.objects[object_name] = (data.read(), content_type)

    def remove_object(self, *, object_name, **_kwargs):
        del self.objects[object_name]


@pytest.fixture
def storage(monkeypatch):
    storage = FakeStorage()
    monkeypatch.setattr(f"{MODULE}.get_storage_client", lambda: storage)
    monkeypatch.setattr(f"{MODULE}.object_exists", lambda name: name in storage.objects)
    return storage


@pytest.fixture
def scan(monkeypatch):
    """What the virus scan answers; set `scan["answer"]` to change it."""
    result = {"answer": False}

    async def is_infected(_content):
        if isinstance(result["answer"], Exception):
            raise result["answer"]
        return result["answer"]

    monkeypatch.setattr(f"{MODULE}.is_infected", is_infected)
    return result


@pytest.fixture
def log_in():
    def _log_in(user, *, is_admin=False):
        app.dependency_overrides[get_current_user] = lambda: UserRoles(
            user_id=user.id, is_admin=is_admin
        )

    yield _log_in
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
async def exam(session_maker, make_user):
    """An archive with its uploader and the path of its attachments."""
    user = await make_user()
    async with session_maker() as session:
        course = Course(
            name=f"Attachments {uuid.uuid4().hex[:8]}", category=CourseCategory.GENERAL
        )
        session.add(course)
        await session.flush()
        archive = Archive(
            name="final",
            academic_year=2024,
            archive_type=ArchiveType.FINAL,
            professor="Prof",
            object_name=f"archives/{uuid.uuid4()}.pdf",
            uploader_id=user.id,
            course_id=course.id,
        )
        session.add(archive)
        await session.commit()
    path = f"/courses/{course.id}/archives/{archive.id}/attachments"
    yield user, course, SimpleNamespace(id=archive.id, path=path)
    await get_redis().delete(f"{KEY_PREFIX}attachment:{user.id}")
    async with session_maker() as session:
        await session.execute(
            delete(ArchiveAttachment).where(ArchiveAttachment.archive_id == archive.id)
        )
        await session.execute(delete(Archive).where(Archive.id == archive.id))
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


def _add(client, path, name="midterm.pka", content=b"packet tracer"):
    return client.post(path, files={"file": (name, content, "text/html")})


@pytest.mark.asyncio
async def test_attachment_from_upload_to_deletion(
    client: AsyncClient, exam, storage, scan, log_in, monkeypatch
):
    user, course, archive = exam
    assert (await _add(client, archive.path)).status_code == 401

    log_in(user)
    added = await _add(client, archive.path, "C:\\data\\期中 q4.C")
    assert added.status_code == 200
    attachment = added.json()
    assert attachment == {"id": attachment["id"], "name": "期中 q4.C", "size": 13}
    [(object_name, stored)] = storage.objects.items()
    assert object_name.startswith(f"attachments/{archive.id}/")
    assert object_name.endswith(".c")
    # Stored as plain bytes, whatever type the uploader claimed
    assert stored == (b"packet tracer", "application/octet-stream")

    archives = f"/courses/{course.id}/archives"
    [listed] = (await client.get(archives)).json()
    assert listed["attachments"] == [attachment]

    links = await client.post(
        f"{archives}/download-links", json={"archive_ids": [archive.id]}
    )
    [link] = links.json()[0]["attachments"]
    assert link["name"] == "期中 q4.C"
    assert object_name in link["url"]

    one = f"{archive.path}/{attachment['id']}"
    url = (await client.get(f"{one}/download")).json()["url"]
    assert object_name in url
    assert "attachment" in url and "q4.C" in url

    assert (await client.delete(one)).status_code == 200
    assert (await client.get(f"{one}/download")).status_code == 404
    assert (await client.delete(one)).status_code == 404
    [listed] = (await client.get(archives)).json()
    assert listed["attachments"] == []


@pytest.mark.asyncio
async def test_only_the_uploader_and_admins_change_attachments(
    client: AsyncClient, exam, make_user, storage, scan, log_in
):
    user, _course, archive = exam
    other = await make_user()
    log_in(user)
    own = (await _add(client, archive.path)).json()

    log_in(other)
    assert (await _add(client, archive.path, "other.c")).status_code == 403
    one = f"{archive.path}/{own['id']}"
    assert (await client.delete(one)).status_code == 403
    # Everyone who is signed in may download
    assert (await client.get(f"{one}/download")).status_code == 200

    log_in(other, is_admin=True)
    assert (await _add(client, archive.path, "other.c")).status_code == 200
    assert (await client.delete(one)).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "content", "detail"),
    [
        ("page.html", b"x", "Attachment type is not allowed"),
        ("tool.exe", b"x", "Attachment type is not allowed"),
        ("notes", b"x", "Attachment type is not allowed"),
        (".c", b"x", "Attachment type is not allowed"),
        (f"{'a' * 120}.c", b"x", "Invalid attachment name"),
        ("empty.c", b"", "File is empty"),
        ("big.txt", b"x" * (10 * 1024 * 1024 + 1), "File size exceeds 10MB limit"),
    ],
)
async def test_unsuitable_files_are_refused(
    client: AsyncClient, exam, storage, scan, log_in, name, content, detail
):
    user, _course, archive = exam
    log_in(user)
    response = await _add(client, archive.path, name, content)
    assert (response.status_code, response.json()["detail"]) == (400, detail)
    assert not storage.objects


@pytest.mark.asyncio
async def test_malware_and_a_missing_scan_are_refused(
    client: AsyncClient, exam, storage, scan, log_in
):
    user, _course, archive = exam
    log_in(user)
    scan["answer"] = True
    assert (await _add(client, archive.path)).status_code == 400
    scan["answer"] = VirusScanUnavailableError()
    assert (await _add(client, archive.path)).status_code == 503
    assert not storage.objects


@pytest.mark.asyncio
async def test_names_are_unique_and_the_number_is_limited(
    client: AsyncClient, exam, storage, scan, log_in, monkeypatch
):
    user, _course, archive = exam
    log_in(user)
    monkeypatch.setattr(f"{MODULE}.MAX_ATTACHMENTS", 2)
    assert (await _add(client, archive.path, "a.c")).status_code == 200
    same = await _add(client, archive.path, "A.c")
    assert same.json()["detail"] == "An attachment with this name already exists"
    assert (await _add(client, archive.path, "b.c")).status_code == 200
    third = await _add(client, archive.path, "c.c")
    assert third.json()["detail"] == "Too many attachments"
    assert len(storage.objects) == 2


@pytest.mark.asyncio
async def test_a_file_stored_for_a_deleted_archive_is_removed(
    client: AsyncClient, exam, storage, scan, log_in, session_maker, monkeypatch
):
    user, _course, archive = exam
    log_in(user)

    async def deleted_while_scanning(_content):
        async with session_maker() as session:
            await session.execute(
                update(Archive)
                .where(Archive.id == archive.id)
                .values(deleted_at=datetime.now(UTC))
            )
            await session.commit()
        return False

    monkeypatch.setattr(f"{MODULE}.is_infected", deleted_while_scanning)
    assert (await _add(client, archive.path)).status_code == 404
    assert not storage.objects
    async with session_maker() as session:
        rows = await session.execute(
            select(ArchiveAttachment).where(ArchiveAttachment.archive_id == archive.id)
        )
        assert rows.first() is None


@pytest.mark.asyncio
async def test_attachments_are_limited_per_hour_for_regular_users(
    client: AsyncClient, exam, storage, scan, log_in, monkeypatch
):
    user, _course, archive = exam
    monkeypatch.setattr(settings, "ATTACHMENT_LIMIT_PER_HOUR", 1)
    log_in(user)
    assert (await _add(client, archive.path, "a.c")).status_code == 200
    assert (await _add(client, archive.path, "b.c")).status_code == 429
    log_in(user, is_admin=True)
    assert (await _add(client, archive.path, "b.c")).status_code == 200
