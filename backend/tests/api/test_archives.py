import hashlib
import io
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pikepdf
import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import delete, func, select, update
from starlette.datastructures import UploadFile

from app.api.services.archives import upload_archive
from app.core.config import settings
from app.main import app
from app.models.models import Archive, Course, CourseCategory, User, UserRoles
from app.utils.archive_processing import set_step
from app.utils.auth import get_current_user
from app.utils.pdf_safety import PdfCheckBusyError
from app.utils.virus_scan import VirusScanUnavailableError


def _make_pdf(open_action=None) -> bytes:
    pdf = pikepdf.new()
    pdf.add_blank_page()
    if open_action:
        pdf.Root.OpenAction = pikepdf.Dictionary(open_action)
    output = io.BytesIO()
    pdf.save(output)
    return output.getvalue()


SAMPLE_PDF = _make_pdf()


@pytest.fixture(autouse=True)
def queued_jobs(monkeypatch):
    """Uploads only queue their processing here; a running worker must not see it."""
    pool = AsyncMock()
    monkeypatch.setattr("app.worker.get_redis_pool", AsyncMock(return_value=pool))
    return pool.enqueue_job


async def _course_exists(session_maker, name: str) -> bool:
    async with session_maker() as session:
        result = await session.execute(select(Course).where(Course.name == name))
        return result.scalar_one_or_none() is not None


@pytest.mark.asyncio
async def test_waiting_for_the_pdf_check_holds_no_database_connection(
    session_maker, make_user, monkeypatch
):
    user = await make_user()
    held = []

    async with session_maker() as session:

        async def busy(_content):
            held.append(session.in_transaction())
            raise PdfCheckBusyError

        monkeypatch.setattr("app.api.services.archives.check_pdf", busy)
        with pytest.raises(HTTPException) as error:
            await upload_archive(
                file=UploadFile(io.BytesIO(SAMPLE_PDF), filename="a.pdf"),
                subject="Never Created",
                category=CourseCategory.GENERAL,
                professor="Prof",
                archive_type="final",
                has_answers=False,
                filename="final",
                academic_year=2024,
                current_user=UserRoles(user_id=user.id, is_admin=False),
                db=session,
            )

    assert held == [False]
    assert error.value.status_code == 503
    assert not await _course_exists(session_maker, "Never Created")


@pytest.mark.asyncio
async def test_upload_archive_creates_course_and_archive(
    client: AsyncClient,
    session_maker,
    make_user,
    monkeypatch,
    queued_jobs,
):
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "enabled")
    unique = uuid.uuid4().hex[:8]
    user = await make_user()
    user_id = user.id

    async def fake_get_current_user():
        return UserRoles(user_id=user_id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    fake_pdf = io.BytesIO(SAMPLE_PDF)
    unique_course = f"Test Course {unique}"

    class FakeStorage:
        def put_object(self, **kwargs):
            return None

    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client",
        lambda: FakeStorage(),
    )

    try:
        response = await client.post(
            "/archives/upload",
            files={"file": ("sample.pdf", fake_pdf, "application/pdf")},
            data={
                "subject": unique_course,
                "category": CourseCategory.GENERAL.value,
                "professor": "Prof. Test",
                "archive_type": "final",
                "has_answers": "true",
                "filename": f"Final Exam {unique}",
                "academic_year": 2024,
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["success"] is True
        archive_data = body["archive"]
        assert archive_data["name"] == f"Final Exam {unique}"
        assert archive_data["professor"] == "Prof. Test"
        # The list entry the page can show without reloading the course
        assert archive_data["academic_year"] == 2024
        assert archive_data["archive_type"] == "final"
        assert archive_data["is_mine"] is True
        assert archive_data["download_count"] == 0
        assert "uploader_id" not in archive_data
        assert body["course_created"] is True
        assert body["course"]["name"] == unique_course
        assert body["course"]["category"] == CourseCategory.GENERAL.value

        async with session_maker() as session:
            result = await session.execute(
                select(Course).where(Course.name == unique_course)
            )
            course = result.scalar_one_or_none()
            assert course is not None

            result = await session.execute(
                select(Archive).where(Archive.id == archive_data["id"])
            )
            archive = result.scalar_one_or_none()
            assert archive is not None
            assert archive.course_id == course.id
            assert archive.uploader_id == user_id
            assert body["course"]["id"] == course.id
        queued_jobs.assert_any_await("push_exam_task", archive_data["id"])
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_upload_archive_returns_404_when_user_missing(
    client: AsyncClient,
    make_user,
    session_maker,
):
    user = await make_user()
    async with session_maker() as session:
        db_user = await session.get(User, user.id)
        await session.delete(db_user)
        await session.commit()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.post(
            "/archives/upload",
            files={
                "file": (
                    "sample.pdf",
                    io.BytesIO(b"%PDF-1.4"),
                    "application/pdf",
                )
            },
            data={
                "subject": "Missing User Course",
                "category": CourseCategory.GENERAL.value,
                "professor": "Prof. Missing",
                "archive_type": "midterm",
                "has_answers": "false",
                "filename": "Should Fail",
                "academic_year": 2024,
            },
        )
        assert response.status_code == 404
        assert response.json()["detail"] == "User not found"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_upload_archive_reuses_existing_course(
    client: AsyncClient,
    session_maker,
    make_user,
    monkeypatch,
):
    user = await make_user()
    subject = "Existing Course"

    async with session_maker() as session:
        course = Course(name=subject, category=CourseCategory.GENERAL)
        session.add(course)
        await session.commit()
        await session.refresh(course)

    class FakeStorage:
        def put_object(self, **kwargs):
            return None

    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client",
        lambda: FakeStorage(),
    )

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    try:
        response = await client.post(
            "/archives/upload",
            files={
                "file": (
                    "sample.pdf",
                    io.BytesIO(SAMPLE_PDF),
                    "application/pdf",
                )
            },
            data={
                "subject": subject,
                "category": CourseCategory.GENERAL.value,
                "professor": "Prof. Existing",
                "archive_type": "quiz",
                "has_answers": "false",
                "filename": "Reuse Archive",
                "academic_year": 2023,
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["course_created"] is False
        assert body["course"] == {
            "id": course.id,
            "name": subject,
            "category": CourseCategory.GENERAL.value,
        }

        async with session_maker() as session:
            count = await session.execute(
                select(func.count()).where(Course.name == subject)
            )
            assert count.scalar() == 1
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.uploader_id == user.id)
            )
            await session.execute(delete(Course).where(Course.name == subject))
            await session.commit()


@pytest.mark.asyncio
async def test_upload_archive_rejects_large_file(
    client: AsyncClient,
    make_user,
    session_maker,
    monkeypatch,
):
    user = await make_user()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    class FakeStorage:
        def put_object(self, **kwargs):
            raise AssertionError("should not upload oversized file")

    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client",
        lambda: FakeStorage(),
    )

    try:
        big_content = b"x" * (10 * 1024 * 1024 + 1)
        response = await client.post(
            "/archives/upload",
            files={
                "file": (
                    "huge.pdf",
                    io.BytesIO(big_content),
                    "application/pdf",
                )
            },
            data={
                "subject": "Oversized Course",
                "category": CourseCategory.GENERAL.value,
                "professor": "Prof. Big",
                "archive_type": "midterm",
                "has_answers": "true",
                "filename": "Too Large",
                "academic_year": 2024,
            },
        )
        assert response.status_code == 400
        assert response.json()["detail"] == "File size exceeds 10MB limit"
        assert not await _course_exists(session_maker, "Oversized Course")
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Course).where(Course.name == "Oversized Course")
            )
            await session.commit()


@pytest.mark.asyncio
async def test_upload_archive_handles_storage_failure(
    client: AsyncClient,
    make_user,
    session_maker,
    monkeypatch,
):
    user = await make_user()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    class FailingStorage:
        def put_object(self, **kwargs):
            raise RuntimeError("storage unavailable")

    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client",
        lambda: FailingStorage(),
    )

    try:
        response = await client.post(
            "/archives/upload",
            files={
                "file": (
                    "sample.pdf",
                    io.BytesIO(SAMPLE_PDF),
                    "application/pdf",
                )
            },
            data={
                "subject": "Fail Course",
                "category": CourseCategory.GENERAL.value,
                "professor": "Prof. Fail",
                "archive_type": "final",
                "has_answers": "false",
                "filename": "Failure",
                "academic_year": 2024,
            },
        )
        assert response.status_code == 500
        assert "Failed to upload file" in response.json()["detail"]
        assert not await _course_exists(session_maker, "Fail Course")
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Course).where(Course.name == "Fail Course")
            )
            await session.commit()


@pytest.mark.asyncio
async def test_upload_archive_function_covers_creation_and_reuse(
    session_maker,
    make_user,
    monkeypatch,
):
    user = await make_user()
    uploads = []
    first_id = None
    second_id = None
    course_id = None

    class RecordingStorage:
        def __init__(self):
            self.calls = []

        def put_object(self, **kwargs):
            self.calls.append(kwargs)

    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client",
        lambda: RecordingStorage(),
    )

    async with session_maker() as session:
        uploader = UserRoles(user_id=user.id, is_admin=False)

        async def _call(subject, filename):
            upload = UploadFile(
                filename=filename,
                file=io.BytesIO(SAMPLE_PDF),
            )
            uploads.append(upload)
            return await upload_archive(
                file=upload,
                subject=subject,
                category=CourseCategory.GENERAL,
                professor="Prof. Direct",
                archive_type="final",
                has_answers=True,
                filename=filename,
                academic_year=2024,
                current_user=uploader,
                db=session,
            )

        first = await _call("Direct Subject", "Direct Archive.pdf")
        second = await _call("Direct Subject", "Second Archive.pdf")

        assert first["success"] is True
        assert second["success"] is True
        assert first["archive"]["name"] == "Direct Archive.pdf"
        assert second["archive"]["name"] == "Second Archive.pdf"

        # Ensure both archives share the same course
        first_id = first["archive"]["id"]
        second_id = second["archive"]["id"]
        first_archive = await session.get(Archive, first_id)
        second_archive = await session.get(Archive, second_id)
        assert first_archive.course_id == second_archive.course_id
        course_id = first_archive.course_id

    if first_id and second_id and course_id:
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(
                    Archive.id.in_([first_id, second_id])
                )
            )
            await session.execute(
                delete(Course).where(Course.id == course_id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_upload_archive_requires_pdf(
    client: AsyncClient,
    make_user,
    session_maker,
):
    user = await make_user()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    try:
        response = await client.post(
            "/archives/upload",
            files={"file": ("sample.txt", io.BytesIO(b"text"), "text/plain")},
            data={
                "subject": "Non PDF Course",
                "category": CourseCategory.GENERAL.value,
                "professor": "Prof. Fake",
                "archive_type": "midterm",
                "has_answers": "false",
                "filename": "Not PDF",
                "academic_year": 2024,
            },
        )
        assert response.status_code == 400
        assert response.json()["detail"] == "Only PDF files are allowed"
        assert not await _course_exists(session_maker, "Non PDF Course")
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_upload_archive_function_user_missing(
    session_maker,
    make_user,
):
    user = await make_user()
    async with session_maker() as session:
        db_user = await session.get(User, user.id)
        await session.delete(db_user)
        await session.commit()

    upload = UploadFile(
        filename="missing.pdf",
        file=io.BytesIO(b"%PDF missing user"),
    )

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await upload_archive(
                file=upload,
                subject="Missing Subject",
                category=CourseCategory.GENERAL,
                professor="Prof. Missing",
                archive_type="midterm",
                has_answers=False,
                filename="Missing Archive",
                academic_year=2024,
                current_user=UserRoles(user_id=user.id, is_admin=False),
                db=session,
            )
        assert exc.value.status_code == 404


class _CountingFile(io.BytesIO):
    """Records how many bytes the handler pulls out of the upload."""

    def __init__(self, data: bytes):
        super().__init__(data)
        self.bytes_read = 0

    def read(self, size=-1):
        chunk = super().read(size)
        self.bytes_read += len(chunk)
        return chunk


@pytest.mark.asyncio
@pytest.mark.parametrize("declare_size", [True, False])
async def test_upload_archive_does_not_read_oversized_files_whole(
    session_maker, make_user, declare_size
):
    user = await make_user()
    limit = 10 * 1024 * 1024
    content = b"%PDF-1.4 " + b"x" * (3 * limit)
    raw = _CountingFile(content)
    upload = UploadFile(
        filename="huge.pdf",
        file=raw,
        size=len(content) if declare_size else None,
    )

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await upload_archive(
                file=upload,
                subject="Huge Subject",
                category=CourseCategory.GENERAL,
                professor="Prof. Huge",
                archive_type="midterm",
                has_answers=False,
                filename="Huge Archive",
                academic_year=2024,
                current_user=UserRoles(user_id=user.id, is_admin=True),
                db=session,
            )
    assert exc.value.status_code == 400
    assert exc.value.detail == "File size exceeds 10MB limit"
    # A known size is rejected without reading; otherwise at most one byte past the limit
    assert raw.bytes_read == (0 if declare_size else limit + 1)


@pytest.mark.asyncio
async def test_upload_archive_function_rejects_non_pdf(
    session_maker,
    make_user,
):
    user = await make_user()
    upload = UploadFile(filename="invalid.txt", file=io.BytesIO(b"text"))

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await upload_archive(
                file=upload,
                subject="Bad File",
                category=CourseCategory.GENERAL,
                professor="Prof. Text",
                archive_type="midterm",
                has_answers=False,
                filename="Bad File",
                academic_year=2024,
                current_user=UserRoles(user_id=user.id, is_admin=False),
                db=session,
            )
        assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_upload_archive_function_handles_storage_error(
    session_maker,
    make_user,
    monkeypatch,
):
    user = await make_user()

    class FailingStorage:
        def put_object(self, **kwargs):
            raise RuntimeError("storage down")

    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client",
        lambda: FailingStorage(),
    )

    upload = UploadFile(filename="fail.pdf", file=io.BytesIO(SAMPLE_PDF))

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await upload_archive(
                file=upload,
                subject="Failure",
                category=CourseCategory.GENERAL,
                professor="Prof. Fail",
                archive_type="final",
                has_answers=False,
                filename="Failure",
                academic_year=2024,
                current_user=UserRoles(user_id=user.id, is_admin=False),
                db=session,
            )
        assert exc.value.status_code == 500


class RecordingStorage:
    def __init__(self):
        self.put = []
        self.removed = []

    def put_object(self, **kwargs):
        self.put.append(kwargs["object_name"])

    def remove_object(self, **kwargs):
        self.removed.append(kwargs["object_name"])


def _upload_form(**overrides):
    data = {
        "subject": f"Course {uuid.uuid4().hex[:8]}",
        "category": CourseCategory.GENERAL.value,
        "professor": "Prof. Test",
        "archive_type": "final",
        "has_answers": "false",
        "filename": "final",
        "academic_year": 2024,
    }
    data.update(overrides)
    return data


async def _post_upload(client, user_id, content=SAMPLE_PDF, **form):
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=user_id, is_admin=False
    )
    try:
        return await client.post(
            "/archives/upload",
            files={"file": ("exam.pdf", io.BytesIO(content), "application/pdf")},
            data=_upload_form(**form),
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_upload_rejects_unknown_archive_type_before_storing(
    client, make_user, monkeypatch
):
    user = await make_user()
    storage = RecordingStorage()
    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client", lambda: storage
    )

    response = await _post_upload(client, user.id, archive_type="exam")

    assert response.status_code == 422
    assert storage.put == []


@pytest.mark.asyncio
async def test_upload_rejects_non_pdf_content(client, make_user, monkeypatch):
    user = await make_user()
    storage = RecordingStorage()
    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client", lambda: storage
    )

    response = await _post_upload(client, user.id, content=b"PK\x03\x04 docx")

    assert response.status_code == 400
    assert response.json()["detail"] == "File is not a valid PDF"
    assert storage.put == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "detail"),
    [
        (b"%PDF-1.4 but nothing else", "File is not a valid PDF"),
        (
            _make_pdf({"/S": pikepdf.Name.JavaScript, "/JS": "app.alert(1)"}),
            "PDF contains scripts or attachments",
        ),
    ],
)
async def test_upload_rejects_broken_and_active_pdfs(
    client, make_user, monkeypatch, session_maker, content, detail
):
    user = await make_user()
    storage = RecordingStorage()
    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client", lambda: storage
    )
    subject = f"Rejected {uuid.uuid4().hex[:8]}"

    response = await _post_upload(client, user.id, content=content, subject=subject)

    assert response.status_code == 400
    assert response.json()["detail"] == detail
    assert storage.put == []
    assert not await _course_exists(session_maker, subject)


@pytest.mark.asyncio
async def test_upload_removes_stored_file_when_database_write_fails(
    session_maker, make_user, monkeypatch
):
    user = await make_user()
    storage = RecordingStorage()
    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client", lambda: storage
    )

    async with session_maker() as session:

        async def failing_commit():
            raise RuntimeError("INSERT INTO archives ... secret parameters")

        monkeypatch.setattr(session, "commit", failing_commit)
        with pytest.raises(HTTPException) as exc:
            await upload_archive(
                file=UploadFile(filename="x.pdf", file=io.BytesIO(SAMPLE_PDF)),
                subject=f"Course {uuid.uuid4().hex[:8]}",
                category=CourseCategory.GENERAL,
                professor="Prof",
                archive_type="final",
                has_answers=False,
                filename="final",
                academic_year=2024,
                current_user=UserRoles(user_id=user.id, is_admin=True),
                db=session,
            )

    assert exc.value.status_code == 500
    assert exc.value.detail == "Failed to upload file"
    assert storage.removed == storage.put
    assert len(storage.put) == 1


@pytest.mark.asyncio
async def test_upload_matches_existing_course_ignoring_width_and_spaces(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user()
    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client", lambda: RecordingStorage()
    )
    suffix = uuid.uuid4().hex[:6]
    async with session_maker() as session:
        course = Course(name=f"微積分(一){suffix}", category=CourseCategory.GENERAL)
        session.add(course)
        await session.commit()
        await session.refresh(course)
        course_id = course.id

    try:
        response = await _post_upload(
            client,
            user.id,
            subject=f"  微積分（一）{suffix} ",
            professor="  王小明 ",
        )
        assert response.status_code == 200
        assert response.json()["archive"]["professor"] == "王小明"

        async with session_maker() as session:
            archive = await session.get(Archive, response.json()["archive"]["id"])
            assert archive.course_id == course_id
            count = await session.scalar(
                select(func.count())
                .select_from(Course)
                .where(Course.name.like(f"%{suffix}%"))
            )
            assert count == 1
    finally:
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.course_id == course_id))
            await session.execute(delete(Course).where(Course.id == course_id))
            await session.commit()


@pytest.mark.asyncio
async def test_upload_rejects_blank_names(client, make_user, monkeypatch):
    user = await make_user()
    monkeypatch.setattr(
        "app.api.services.archives.get_storage_client", lambda: RecordingStorage()
    )

    response = await _post_upload(client, user.id, professor="   ")

    assert response.status_code == 400
    assert response.json()["detail"] == "Professor cannot be empty"


async def _upload(client: AsyncClient, subject: str):
    return await client.post(
        "/archives/upload",
        files={"file": ("sample.pdf", io.BytesIO(SAMPLE_PDF), "application/pdf")},
        data={
            "subject": subject,
            "category": CourseCategory.GENERAL.value,
            "professor": "Prof",
            "archive_type": "final",
            "filename": "final",
            "academic_year": 2024,
        },
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scan", "status_code"),
    [
        (AsyncMock(return_value=True), 400),
        (AsyncMock(side_effect=VirusScanUnavailableError), 503),
    ],
)
async def test_upload_needs_a_clean_virus_scan(
    client, session_maker, make_user, monkeypatch, scan, status_code
):
    user = await make_user()
    monkeypatch.setattr("app.api.services.archives.is_infected", scan)
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=user.id, is_admin=False
    )
    try:
        response = await _upload(client, "Never Scanned")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == status_code
    assert not await _course_exists(session_maker, "Never Scanned")


@pytest.mark.asyncio
async def test_processing_status_follows_the_worker(client, session_maker, make_user):
    user = await make_user()
    subject = f"Processing {uuid.uuid4().hex[:8]}"
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=user.id, is_admin=False
    )
    try:
        archive_id = (await _upload(client, subject)).json()["archive"]["id"]
        url = f"/archives/{archive_id}/processing"

        assert (await client.get(url)).json() == {"step": "waiting", "file_size": None}
        await set_step(archive_id, "compressing")
        assert (await client.get(url)).json()["step"] == "compressing"

        async with session_maker() as session:
            archive = await session.get(Archive, archive_id)
            archive.processed_at = datetime.now(UTC)
            await session.commit()
        assert (await client.get(url)).json() == {
            "step": "done",
            "file_size": len(SAMPLE_PDF),
        }

        async with session_maker() as session:
            archive = await session.get(Archive, archive_id)
            archive.deleted_at = datetime.now(UTC)
            await session.commit()
        assert (await client.get(url)).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.uploader_id == user.id))
            await session.execute(delete(Course).where(Course.name == subject))
            await session.commit()


@pytest.mark.asyncio
async def test_same_file_is_found_by_the_picked_and_the_stored_file(
    client, session_maker, make_user
):
    user = await make_user()
    subject = f"Same file {uuid.uuid4().hex[:8]}"
    # Unlike any other upload, as every test sends the same PDF
    content = SAMPLE_PDF + b"\n%" + uuid.uuid4().hex.encode()
    picked = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
    stored = hashlib.sha256(content).hexdigest()

    async def find(sha256):
        app.dependency_overrides[get_current_user] = lambda: UserRoles(
            user_id=user.id, is_admin=False
        )
        try:
            return await client.get("/archives/same-file", params={"sha256": sha256})
        finally:
            app.dependency_overrides.pop(get_current_user, None)

    try:
        assert (await find(picked)).json() is None

        response = await _post_upload(
            client, user.id, content, subject=subject, original_sha256=picked
        )
        assert response.status_code == 200
        archive_id = response.json()["archive"]["id"]
        for sha256 in (picked, stored):
            found = (await find(sha256)).json()
            assert found["id"] == archive_id
            assert found["course_name"] == subject
            assert "uploader_id" not in found

        # The same file can still be uploaded
        again = await _post_upload(
            client, user.id, content, subject=subject, original_sha256=picked
        )
        assert again.status_code == 200

        async with session_maker() as session:
            await session.execute(
                update(Archive)
                .where(Archive.uploader_id == user.id)
                .values(deleted_at=datetime.now(UTC))
            )
            await session.commit()
        assert (await find(picked)).json() is None
        assert (await find("not a hash")).status_code == 422
    finally:
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.uploader_id == user.id))
            await session.execute(delete(Course).where(Course.name == subject))
            await session.commit()


@pytest.mark.asyncio
async def test_same_file_requires_a_login(client):
    response = await client.get("/archives/same-file", params={"sha256": "0" * 64})
    assert response.status_code == 401
