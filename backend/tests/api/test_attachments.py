import asyncio
import io
import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import uvicorn
from fastapi import HTTPException, Request, UploadFile
from httpx import AsyncClient
from sqlalchemy import delete, select

from app.api.services.attachments import upload_attachment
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
SAMPLE_PDF = b"%PDF-1.4 sample"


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
    """An archive with its uploader and its path."""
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
    path = f"/courses/{course.id}/archives/{archive.id}"
    yield user, course, SimpleNamespace(id=archive.id, path=path)
    await get_redis().delete(f"{KEY_PREFIX}attachment:{user.id}")
    async with session_maker() as session:
        await session.execute(
            delete(ArchiveAttachment).where(ArchiveAttachment.uploader_id == user.id)
        )
        await session.execute(delete(Archive).where(Archive.course_id == course.id))
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


def _add(client, name="midterm.pka", content=b"packet tracer"):
    return client.post("/attachments", files={"file": (name, content, "text/html")})


async def _added(client, *names):
    return [(await _add(client, name)).json()["id"] for name in names]


@pytest.mark.asyncio
async def test_waiting_for_the_scan_holds_no_database_connection(
    session_maker, make_user, monkeypatch
):
    user = await make_user()
    held = []
    async with session_maker() as session:

        async def slow(_content):
            held.append(session.in_transaction())
            raise VirusScanUnavailableError

        monkeypatch.setattr(f"{MODULE}.is_infected", slow)
        await session.execute(select(1))  # checking the login already used it
        with pytest.raises(HTTPException):
            await upload_attachment(
                file=UploadFile(io.BytesIO(b"packet"), filename="a.pka"),
                current_user=UserRoles(user_id=user.id, is_admin=True),
                db=session,
            )
    assert held == [False]


def _save(client, archive, ids):
    return client.patch(archive.path, data={"attachment_ids": json.dumps(ids)})


def _upload(client, course, ids, content=SAMPLE_PDF):
    return client.post(
        "/archives/upload",
        files={"file": ("a.pdf", content, "application/pdf")},
        data={
            "subject": course.name,
            "category": course.category.value,
            "professor": "Prof",
            "archive_type": "final",
            "has_answers": "false",
            "filename": "final",
            "academic_year": 2024,
            "attachment_ids": json.dumps(ids),
        },
    )


async def _names(client, course, archive_id):
    listed = (await client.get(f"/courses/{course.id}/archives")).json()
    [archive] = [item for item in listed if item["id"] == archive_id]
    return [attachment["name"] for attachment in archive["attachments"]]


@pytest.fixture
def pdf_uploads(storage, monkeypatch):
    """Uploads of the exam itself, whose checks have their own tests."""
    module = "app.api.services.archives"
    monkeypatch.setattr(f"{module}.get_storage_client", lambda: storage)
    monkeypatch.setattr(f"{module}.check_pdf", AsyncMock())
    monkeypatch.setattr(f"{module}.is_infected", AsyncMock(return_value=False))
    monkeypatch.setattr("app.utils.jobs.get_redis_pool", AsyncMock())


@pytest.mark.asyncio
async def test_attachment_from_upload_to_deletion(
    client: AsyncClient, exam, storage, scan, log_in
):
    user, course, archive = exam
    assert (await _add(client)).status_code == 401

    log_in(user, is_admin=True)
    added = await _add(client, "C:\\data\\期中 q4.C")
    assert added.status_code == 200
    attachment = added.json()
    assert attachment == {"id": attachment["id"], "name": "期中 q4.C", "size": 13}
    [(object_name, stored)] = storage.objects.items()
    assert object_name.startswith("attachments/")
    assert object_name.endswith(".c")
    # Stored as plain bytes, whatever type the uploader claimed
    assert stored == (b"packet tracer", "application/octet-stream")
    # Not there until the archive is saved with it
    assert await _names(client, course, archive.id) == []

    saved = await _save(client, archive, [attachment["id"]])
    assert saved.status_code == 200
    assert saved.json()["attachments"] == [attachment]
    assert await _names(client, course, archive.id) == ["期中 q4.C"]

    links = await client.post(
        f"/courses/{course.id}/archives/download-links",
        json={"archive_ids": [archive.id]},
    )
    [link] = links.json()[0]["attachments"]
    assert link["name"] == "期中 q4.C"
    assert object_name in link["url"]

    download = f"{archive.path}/attachments/{attachment['id']}/download"
    url = (await client.get(download)).json()["url"]
    assert object_name in url
    assert "attachment" in url and "q4.C" in url

    # Changing something else leaves them alone
    renamed = await client.patch(archive.path, data={"name": "midterm"})
    assert renamed.json()["attachments"] == [attachment]
    assert (await _save(client, archive, [])).json()["attachments"] == []
    assert (await client.get(download)).status_code == 404
    assert (await _save(client, archive, "x")).status_code == 422
    # A deleted one cannot come back
    assert (await _save(client, archive, [attachment["id"]])).status_code == 400


@pytest.mark.asyncio
async def test_attachments_changed_meanwhile_are_kept(
    client: AsyncClient, exam, storage, scan, log_in
):
    user, course, archive = exam
    log_in(user, is_admin=True)
    [first, second, third] = await _added(client, "a.c", "b.c", "c.c")
    await _save(client, archive, [first])
    await _save(client, archive, [first, second])

    async def save(known):
        return await client.patch(
            archive.path,
            data={
                "name": "midterm",
                "attachment_ids": json.dumps([first, third]),
                "known_attachment_ids": json.dumps(known),
            },
        )

    # Opened before the second one was added
    assert (await save([first])).status_code == 409
    listed = (await client.get(f"/courses/{course.id}/archives")).json()
    assert listed[0]["name"] == "final"
    assert await _names(client, course, archive.id) == ["a.c", "b.c"]

    assert (await save([second, first])).status_code == 200
    assert await _names(client, course, archive.id) == ["a.c", "c.c"]


@pytest.mark.asyncio
async def test_exam_is_uploaded_with_its_attachments(
    client: AsyncClient, exam, storage, scan, log_in, pdf_uploads
):
    user, course, _archive = exam
    log_in(user)
    ids = await _added(client, "a.c", "b.c")
    uploaded = await _upload(client, course, ids)
    assert uploaded.status_code == 200
    archive = uploaded.json()["archive"]
    assert [attachment["id"] for attachment in archive["attachments"]] == ids
    assert await _names(client, course, archive["id"]) == ["a.c", "b.c"]


@pytest.mark.asyncio
async def test_cancelled_upload_saves_nothing(
    client: AsyncClient, exam, storage, scan, log_in, pdf_uploads, monkeypatch
):
    user, course, archive = exam
    log_in(user)
    ids = await _added(client, "a.c")
    stored = set(storage.objects)
    with monkeypatch.context() as patch:
        patch.setattr(Request, "is_disconnected", AsyncMock(return_value=True))
        assert (await _upload(client, course, ids)).status_code == 499
    assert set(storage.objects) == stored
    listed = (await client.get(f"/courses/{course.id}/archives")).json()
    assert [item["id"] for item in listed] == [archive.id]
    # The attachments are still there for another try
    assert (await _upload(client, course, ids)).status_code == 200


@pytest.mark.asyncio
async def test_upload_cancelled_during_the_scan_saves_nothing(
    client: AsyncClient, exam, storage, log_in, pdf_uploads, monkeypatch
):
    """With a real connection, as the server stops reading from it after a large file."""
    user, course, archive = exam
    log_in(user)
    scanning, cancelled = asyncio.Event(), asyncio.Event()

    async def is_infected(_content):
        scanning.set()
        await cancelled.wait()
        return False

    monkeypatch.setattr("app.api.services.archives.is_infected", is_infected)
    server = uvicorn.Server(
        uvicorn.Config(app, port=0, lifespan="off", log_level="error")
    )
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    async with AsyncClient(base_url=f"http://127.0.0.1:{port}") as browser:
        content = SAMPLE_PDF.ljust(1_000_000)
        upload = asyncio.create_task(_upload(browser, course, [], content))
        await scanning.wait()
        upload.cancel()
    await asyncio.sleep(0.1)
    cancelled.set()
    server.should_exit = True
    await serving

    assert storage.objects == {}
    listed = (await client.get(f"/courses/{course.id}/archives")).json()
    assert [item["id"] for item in listed] == [archive.id]


@pytest.mark.asyncio
@pytest.mark.parametrize("wrong", ["missing", "of someone else", "used", "same name"])
async def test_nothing_is_saved_when_an_attachment_cannot_be(
    client: AsyncClient,
    exam,
    make_user,
    storage,
    scan,
    log_in,
    pdf_uploads,
    session_maker,
    wrong,
):
    user, course, archive = exam
    other = await make_user()
    log_in(other)
    [others] = await _added(client, "other.c")
    log_in(user, is_admin=True)
    [used, good, same] = await _added(client, "used.c", "a.c", "A.C")
    assert (await _save(client, archive, [used])).status_code == 200
    stored = set(storage.objects)

    bad = {"missing": 0, "of someone else": others, "used": used, "same name": same}
    ids = [good, bad[wrong]]
    assert (await _upload(client, course, ids)).status_code == 400
    assert set(storage.objects) == stored
    async with session_maker() as session:
        archives = await session.execute(
            select(Archive.id).where(Archive.course_id == course.id)
        )
        assert archives.scalars().all() == [archive.id]

    if wrong != "used":
        assert (await _save(client, archive, ids)).status_code == 400
    assert await _names(client, course, archive.id) == ["used.c"]
    # The good one is still there for the next try
    assert (await _save(client, archive, [used, good])).status_code == 200

    async with session_maker() as session:
        await session.execute(
            delete(ArchiveAttachment).where(ArchiveAttachment.id == others)
        )
        await session.commit()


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
    user, _course, _archive = exam
    log_in(user)
    response = await _add(client, name, content)
    assert (response.status_code, response.json()["detail"]) == (400, detail)
    assert not storage.objects


@pytest.mark.asyncio
async def test_malware_and_a_missing_scan_are_refused(
    client: AsyncClient, exam, storage, scan, log_in
):
    user, _course, _archive = exam
    log_in(user)
    scan["answer"] = True
    assert (await _add(client)).status_code == 400
    scan["answer"] = VirusScanUnavailableError()
    assert (await _add(client)).status_code == 503
    assert not storage.objects


@pytest.mark.asyncio
async def test_the_number_of_attachments_is_limited(
    client: AsyncClient, exam, storage, scan, log_in, monkeypatch
):
    user, _course, archive = exam
    log_in(user, is_admin=True)
    monkeypatch.setattr(f"{MODULE}.MAX_ATTACHMENTS", 2)
    ids = await _added(client, "a.c", "b.c", "c.c")
    refused = await _save(client, archive, ids)
    assert refused.json()["detail"] == "Too many attachments"
    # One that goes makes room for another
    assert (await _save(client, archive, ids[:2])).status_code == 200
    assert (await _save(client, archive, ids[1:])).status_code == 200


@pytest.mark.asyncio
async def test_stored_file_is_removed_when_it_cannot_be_recorded(
    session_maker, make_user, storage, scan, monkeypatch
):
    user = await make_user()
    async with session_maker() as session:
        monkeypatch.setattr(session, "commit", AsyncMock(side_effect=RuntimeError))
        with pytest.raises(HTTPException) as error:
            await upload_attachment(
                file=UploadFile(io.BytesIO(b"x"), filename="a.c"),
                current_user=UserRoles(user_id=user.id, is_admin=True),
                db=session,
            )
    assert error.value.status_code == 500
    assert not storage.objects


@pytest.mark.asyncio
async def test_attachments_are_limited_per_hour_for_regular_users(
    client: AsyncClient, exam, storage, scan, log_in, monkeypatch
):
    user, _course, _archive = exam
    monkeypatch.setattr(settings, "ATTACHMENT_LIMIT_PER_HOUR", 1)
    log_in(user)
    assert (await _add(client, "a.c")).status_code == 200
    assert (await _add(client, "b.c")).status_code == 429
    log_in(user, is_admin=True)
    assert (await _add(client, "b.c")).status_code == 200
