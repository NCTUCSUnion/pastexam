import json
import uuid
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import delete, select, update

from app.api.services.courses import (
    create_course,
    delete_archive,
    delete_course,
    get_archive_download_url,
    get_archive_preview_url,
    get_categorized_courses,
    get_course_archives,
    list_all_courses,
    update_archive,
    update_course,
)
from app.main import app
from app.models.models import (
    Archive,
    ArchiveType,
    Course,
    CourseCategory,
    CourseCreate,
    CourseUpdate,
    UserRoles,
)
from app.utils.auth import get_current_token, get_current_user
from app.utils.redis import get_redis


@pytest.fixture(autouse=True)
def _request_token():
    # Endpoints that hand out WebSocket tickets also read the access token
    app.dependency_overrides[get_current_token] = lambda: "test-access-token"
    yield
    app.dependency_overrides.pop(get_current_token, None)


async def _create_course(
    session_maker,
    *,
    name=None,
    category=CourseCategory.GENERAL,
):
    async with session_maker() as session:
        course = Course(
            name=name or f"Course {uuid.uuid4().hex[:6]}",
            category=category,
        )
        session.add(course)
        await session.commit()
        await session.refresh(course)
        return course


async def _create_archive(
    session_maker,
    *,
    course_id: int,
    uploader_id: int,
    name=None,
    deleted: bool = False,
):
    async with session_maker() as session:
        archive = Archive(
            name=name or f"Archive {uuid.uuid4().hex[:6]}",
            academic_year=2024,
            archive_type=ArchiveType.FINAL,
            professor="Prof. Test",
            has_answers=False,
            object_name=f"archives/{course_id}/{uuid.uuid4().hex}.pdf",
            course_id=course_id,
            uploader_id=uploader_id,
        )
        if deleted:
            archive.deleted_at = datetime.now(UTC)
        session.add(archive)
        await session.commit()
        await session.refresh(archive)
        return archive


def _override_user(user):
    async def _get_current_user():
        return UserRoles(user_id=user.id, is_admin=user.is_admin)

    return _get_current_user


@pytest.mark.asyncio
async def test_get_categorized_courses_returns_courses(
    client: AsyncClient,
    session_maker,
    make_user,
):
    user = await make_user()
    course = await _create_course(
        session_maker,
        category=CourseCategory.GENERAL,
    )

    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        response = await client.get("/courses")
        assert response.status_code == 200
        body = response.json()
        general_courses = body["general"]
        assert any(item["id"] == course.id for item in general_courses)
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_get_course_archives_returns_active_archives(
    client: AsyncClient,
    session_maker,
    make_user,
    monkeypatch,
):
    user = await make_user()
    course = await _create_course(session_maker)
    active_archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=user.id
    )
    await _create_archive(
        session_maker,
        course_id=course.id,
        uploader_id=user.id,
        deleted=True,
    )
    monkeypatch.setattr(
        "app.api.services.courses.presigned_get_url",
        lambda object_name: f"https://files.example.com/{object_name}",
    )

    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        response = await client.get(f"/courses/{course.id}/archives")
        assert response.status_code == 200
        body = response.json()
        assert len(body) == 1
        assert body[0]["id"] == active_archive.id
        # The uploader is never exposed, only whether it is the caller
        assert "uploader_id" not in body[0]
        assert body[0]["is_mine"] is True
        # The preview can open without asking for a link first
        assert body[0]["preview_url"] == (
            f"https://files.example.com/{active_archive.object_name}"
        )

        missing_response = await client.get("/courses/999999/archives")
        assert missing_response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.course_id == course.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_search_archives(client: AsyncClient, session_maker, make_user):
    user = await make_user()
    tag = uuid.uuid4().hex[:8]
    course = await _create_course(session_maker, name=f"作業系統 {tag}")
    removed_course = await _create_course(session_maker, name=f"已刪除 {tag}")
    created = {}
    async with session_maker() as session:
        for key, year, archive_type, professor, course_id, deleted in [
            ("midterm", 2024, ArchiveType.MIDTERM, "王小明", course.id, False),
            ("final", 2023, ArchiveType.FINAL, "ＣＨＥＮ", course.id, False),
            ("deleted", 2024, ArchiveType.MIDTERM, "王小明", course.id, True),
            ("orphan", 2024, ArchiveType.MIDTERM, "王小明", removed_course.id, False),
        ]:
            archive = Archive(
                name=f"{key}_100%",
                academic_year=year,
                archive_type=archive_type,
                professor=professor,
                object_name=f"archives/{uuid.uuid4().hex}.pdf",
                course_id=course_id,
                uploader_id=user.id,
                deleted_at=datetime.now(UTC) if deleted else None,
            )
            session.add(archive)
            await session.flush()
            created[archive.id] = key
        await session.execute(
            update(Course)
            .where(Course.id == removed_course.id)
            .values(deleted_at=datetime.now(UTC))
        )
        await session.commit()

    async def search(query):
        response = await client.get("/courses/archives/search", params={"q": query})
        assert response.status_code == 200
        return [created.get(item["id"]) for item in response.json()["items"]]

    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        # Newest first, without deleted archives and courses
        assert await search(tag) == ["midterm", "final"]
        # Every word has to match, in any field and any order
        assert await search(f"王小明 2024 {tag}") == ["midterm"]
        assert await search(f"{tag} 期末") == ["final"]
        assert await search(f"{tag} 王小明 2023") == []
        # Upper and lower case and full-width letters are the same
        assert await search(f"{tag} chen") == ["final"]
        assert await search(f"{tag}　２０２４") == ["midterm"]
        # Wildcards are searched for as they are
        assert await search(f"{tag} m_100%") == ["midterm"]
        assert await search(f"{tag} %term_1") == []
        assert await search("  ") == []

        response = await client.get("/courses/archives/search", params={"q": tag})
        body = response.json()
        assert body["has_more"] is False
        assert body["items"][0]["course_name"] == course.name
        assert "uploader_id" not in body["items"][0]

        too_long = await client.get("/courses/archives/search", params={"q": "a" * 101})
        assert too_long.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.id.in_(created)))
            await session.execute(
                delete(Course).where(Course.id.in_([course.id, removed_course.id]))
            )
            await session.commit()


@pytest.mark.asyncio
async def test_search_archives_lists_a_limited_number(
    client: AsyncClient, session_maker, make_user, monkeypatch
):
    monkeypatch.setattr("app.api.services.courses.MAX_SEARCH_RESULTS", 1)
    user = await make_user()
    course = await _create_course(session_maker)
    for _ in range(2):
        await _create_archive(session_maker, course_id=course.id, uploader_id=user.id)

    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        response = await client.get(
            "/courses/archives/search", params={"q": course.name}
        )
        assert len(response.json()["items"]) == 1
        assert response.json()["has_more"] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.course_id == course.id))
            await session.execute(delete(Course).where(Course.id == course.id))
            await session.commit()


@pytest.mark.asyncio
async def test_search_archives_requires_a_login(client: AsyncClient):
    response = await client.get("/courses/archives/search", params={"q": "a"})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_archive_preview_url_returns_presigned_link(
    client: AsyncClient,
    session_maker,
    make_user,
    monkeypatch,
):
    user = await make_user()
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=user.id
    )

    preview_url = "https://preview.example.com/resource"

    def fake_presigned(obj_name, *, download_name=None):
        assert obj_name == archive.object_name
        # Shown inline in the preview, not saved
        assert download_name is None
        return preview_url

    monkeypatch.setattr(
        "app.api.services.courses.presigned_get_url", fake_presigned
    )
    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        response = await client.get(
            f"/courses/{course.id}/archives/{archive.id}/preview"
        )
        assert response.status_code == 200
        body = response.json()
        assert body["url"] == preview_url
        # A ticket for the preview's discussion socket, so it needs no extra request
        ticket = json.loads(await get_redis().get(f"ws_ticket:{body['ws_ticket']}"))
        assert ticket == {
            "uid": user.id,
            "purpose": f"discussion:{archive.id}",
            "token": "test-access-token",
        }
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_batch_download_links(
    client: AsyncClient, session_maker, make_user, monkeypatch
):
    user = await make_user()
    course = await _create_course(session_maker)
    other_course = await _create_course(session_maker)
    first, second, deleted = [
        await _create_archive(session_maker, course_id=course.id, uploader_id=user.id)
        for _ in range(3)
    ]
    elsewhere = await _create_archive(
        session_maker, course_id=other_course.id, uploader_id=user.id
    )
    async with session_maker() as session:
        await session.execute(
            update(Archive)
            .where(Archive.id == deleted.id)
            .values(deleted_at=datetime.now(UTC))
        )
        await session.commit()
    monkeypatch.setattr(
        "app.api.services.courses.presigned_get_url", lambda name: f"signed:{name}"
    )

    path = f"/courses/{course.id}/archives/download-links"
    ids = [first.id, second.id, deleted.id, elsewhere.id]
    assert (await client.post(path, json={"archive_ids": ids})).status_code == 401

    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        response = await client.post(path, json={"archive_ids": ids})
        assert response.status_code == 200
        assert sorted(response.json(), key=lambda link: link["id"]) == [
            {
                "id": archive.id,
                "url": f"signed:{archive.object_name}",
                "attachments": [],
            }
            for archive in (first, second)
        ]
        async with session_maker() as session:
            counts = [
                (await session.get(Archive, archive_id)).download_count
                for archive_id in ids
            ]
        assert counts == [1, 1, 0, 0]

        for bad in ([], list(range(1, 202))):
            response = await client.post(path, json={"archive_ids": bad})
            assert response.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.id.in_(ids)))
            await session.execute(
                delete(Course).where(Course.id.in_([course.id, other_course.id]))
            )
            await session.commit()


@pytest.mark.asyncio
async def test_get_archive_download_url_increments_count(
    client: AsyncClient,
    session_maker,
    make_user,
    monkeypatch,
):
    user = await make_user()
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=user.id
    )

    download_url = "https://download.example.com/file"

    def fake_presigned(obj_name, *, download_name=None):
        assert obj_name == archive.object_name
        # The same name the site used to give the file it saved itself
        assert download_name == (
            f"{archive.academic_year}_{course.name}_{archive.professor}_"
            f"{archive.name}.pdf"
        )
        return download_url

    monkeypatch.setattr(
        "app.api.services.courses.presigned_get_url", fake_presigned
    )
    path = f"/courses/{course.id}/archives/{archive.id}/download"
    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        # The browser would show storage's own error page for these
        def storage_down(_object_name):
            raise ConnectionError

        exists = "app.api.services.courses.object_exists"
        monkeypatch.setattr(exists, storage_down)
        assert (await client.get(path)).status_code == 503
        monkeypatch.setattr(exists, lambda object_name: False)
        assert (await client.get(path)).status_code == 404

        monkeypatch.setattr(exists, lambda name: name == archive.object_name)
        response = await client.get(path)
        assert response.status_code == 200
        assert response.json() == {"url": download_url}

        async with session_maker() as session:
            refreshed = await session.get(Archive, archive.id)
            assert refreshed.download_count == 1
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_update_archive_requires_admin(
    client: AsyncClient,
    session_maker,
    make_user,
):
    user = await make_user()
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=user.id
    )

    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        response = await client.patch(
            f"/courses/{course.id}/archives/{archive.id}",
            data={"name": "New Name"},
        )
        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_admin_update_archive_changes_fields(
    client: AsyncClient,
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=admin.id
    )

    app.dependency_overrides[get_current_user] = _override_user(admin)
    try:
        response = await client.patch(
            f"/courses/{course.id}/archives/{archive.id}",
            data={
                "name": "Updated Archive",
                "professor": "Prof. New",
                "archive_type": ArchiveType.MIDTERM.value,
                "has_answers": "true",
                "academic_year": 2025,
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["name"] == "Updated Archive"
        assert body["professor"] == "Prof. New"
        assert body["archive_type"] == ArchiveType.MIDTERM.value
        assert body["has_answers"] is True
        assert body["academic_year"] == 2025
        # Same shape as the archive list: no uploader id or storage path
        assert body["is_mine"] is True
        assert "uploader_id" not in body
        assert "object_name" not in body
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_delete_course_soft_deletes_its_archives(
    client: AsyncClient, session_maker, make_user
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)
    live = [
        await _create_archive(session_maker, course_id=course.id, uploader_id=admin.id)
        for _ in range(2)
    ]
    already_deleted = await _create_archive(
        session_maker, course_id=course.id, uploader_id=admin.id, deleted=True
    )

    app.dependency_overrides[get_current_user] = _override_user(admin)
    try:
        response = await client.delete(f"/courses/admin/courses/{course.id}")
        assert response.status_code == 200
        assert response.json()["deleted_archives"] == 2

        async with session_maker() as session:
            for archive in live:
                assert (await session.get(Archive, archive.id)).deleted_at is not None
            # An earlier deletion keeps its own time
            earlier = await session.get(Archive, already_deleted.id)
            assert earlier.deleted_at == already_deleted.deleted_at
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.course_id == course.id))
            await session.execute(delete(Course).where(Course.id == course.id))
            await session.commit()


@pytest.mark.asyncio
async def test_admin_course_crud_flow(
    client: AsyncClient,
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    app.dependency_overrides[get_current_user] = _override_user(admin)

    course_name = f"Course {uuid.uuid4().hex[:6]}"
    course_id = None

    try:
        response = await client.post(
            "/courses/admin/courses",
            json={
                "name": course_name,
                "category": CourseCategory.GENERAL.value,
            },
        )
        assert response.status_code == 200
        created = response.json()
        course_id = created["id"]

        response = await client.put(
            f"/courses/admin/courses/{course_id}",
            json={"name": f"{course_name} Updated"},
        )
        assert response.status_code == 200
        updated = response.json()
        assert updated["name"] == f"{course_name} Updated"

        response = await client.get("/courses/admin/courses")
        assert response.status_code == 200
        all_courses = response.json()
        assert any(course["id"] == course_id for course in all_courses)

        response = await client.delete(f"/courses/admin/courses/{course_id}")
        assert response.status_code == 200
        assert "deleted successfully" in response.json()["message"]
        assert response.json()["deleted_archives"] == 0

        async with session_maker() as session:
            soft_deleted = await session.get(Course, course_id)
            assert soft_deleted.deleted_at is not None
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        if course_id is not None:
            async with session_maker() as session:
                await session.execute(
                    delete(Archive).where(Archive.course_id == course_id)
                )
                await session.execute(
                    delete(Course).where(Course.id == course_id)
                )
                await session.commit()


@pytest.mark.asyncio
async def test_admin_course_endpoints_require_admin(
    client: AsyncClient,
    session_maker,
    make_user,
):
    user = await make_user()
    course = await _create_course(session_maker)
    app.dependency_overrides[get_current_user] = _override_user(user)

    try:
        response = await client.post(
            "/courses/admin/courses",
            json={
                "name": f"Forbidden {uuid.uuid4().hex[:4]}",
                "category": CourseCategory.GENERAL.value,
            },
        )
        assert response.status_code == 403

        response = await client.put(
            f"/courses/admin/courses/{course.id}",
            json={"name": "Should Not Update"},
        )
        assert response.status_code == 403

        response = await client.delete(f"/courses/admin/courses/{course.id}")
        assert response.status_code == 403

        response = await client.get("/courses/admin/courses")
        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_update_archive_move_transfers_to_existing_course(
    client: AsyncClient,
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course_a = await _create_course(session_maker, name="Course A")
    course_b = await _create_course(session_maker, name="Course B")
    archive = await _create_archive(
        session_maker,
        course_id=course_a.id,
        uploader_id=admin.id,
    )

    app.dependency_overrides[get_current_user] = _override_user(admin)

    try:
        response = await client.patch(
            f"/courses/{course_a.id}/archives/{archive.id}",
            data={"target_course_id": course_b.id},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["course"]["id"] == course_b.id
        assert body["course_created"] is False

        async with session_maker() as session:
            refreshed = await session.get(Archive, archive.id)
            assert refreshed.course_id == course_b.id
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(
                    Course.id.in_([course_a.id, course_b.id])
                )
            )
            await session.commit()


@pytest.mark.asyncio
async def test_update_archive_move_creates_new_course_when_missing(
    client: AsyncClient,
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    original = await _create_course(session_maker, name="Original Course")
    archive = await _create_archive(
        session_maker,
        course_id=original.id,
        uploader_id=admin.id,
    )

    app.dependency_overrides[get_current_user] = _override_user(admin)

    try:
        response = await client.patch(
            f"/courses/{original.id}/archives/{archive.id}",
            data={
                "name": "Renamed Together",
                "target_course_name": "New Course",
                "target_course_category": CourseCategory.GENERAL.value,
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["course_created"] is True
        assert body["course"]["name"] == "New Course"
        assert body["course"]["category"] == CourseCategory.GENERAL.value
        assert body["name"] == "Renamed Together"

        async with session_maker() as session:
            refreshed = await session.get(Archive, archive.id)
            assert refreshed.course_id == body["course"]["id"] != original.id
            assert refreshed.name == "Renamed Together"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(
                    Course.name.in_(["Original Course", "New Course"])
                )
            )
            await session.commit()


@pytest.mark.asyncio
async def test_update_archive_move_rejects_same_course(
    client: AsyncClient,
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker, name="SameCourse")
    archive = await _create_archive(
        session_maker,
        course_id=course.id,
        uploader_id=admin.id,
    )

    app.dependency_overrides[get_current_user] = _override_user(admin)

    try:
        response = await client.patch(
            f"/courses/{course.id}/archives/{archive.id}",
            data={"name": "Not Saved", "target_course_id": course.id},
        )
        assert response.status_code == 400
        assert "same course" in response.json()["detail"]
        async with session_maker() as session:
            # Nothing of a rejected edit is saved
            assert (await session.get(Archive, archive.id)).name == archive.name
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_delete_archive_admin_success(
    client: AsyncClient,
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker,
        course_id=course.id,
        uploader_id=admin.id,
    )

    app.dependency_overrides[get_current_user] = _override_user(admin)

    try:
        response = await client.delete(
            f"/courses/{course.id}/archives/{archive.id}"
        )
        assert response.status_code == 200
        assert response.json()["message"] == "Archive deleted successfully"

        async with session_maker() as session:
            refreshed = await session.get(Archive, archive.id)
            assert refreshed.deleted_at is not None
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_get_categorized_courses_direct(session_maker, make_user):
    user = await make_user()
    course_general = await _create_course(
        session_maker,
        category=CourseCategory.GENERAL,
    )
    course_graduate = await _create_course(
        session_maker,
        category=CourseCategory.GRADUATE,
    )

    try:
        async with session_maker() as session:
            result = await get_categorized_courses(
                current_user=UserRoles(user_id=user.id, is_admin=False),
                db=session,
            )
        payload = result.model_dump()
        assert any(
            item["id"] == course_general.id
            for item in payload["general"]
        )
        assert any(
            item["id"] == course_graduate.id
            for item in payload["graduate"]
        )
    finally:
        async with session_maker() as session:
            await session.execute(
                delete(Course).where(
                    Course.id.in_([course_general.id, course_graduate.id])
                )
            )
            await session.commit()


@pytest.mark.asyncio
async def test_get_course_archives_hides_other_uploaders(
    client: AsyncClient, session_maker, make_user, monkeypatch
):
    uploader = await make_user()
    viewer = await make_user()
    course = await _create_course(session_maker)
    await _create_archive(session_maker, course_id=course.id, uploader_id=uploader.id)
    monkeypatch.setattr(
        "app.api.services.courses.presigned_get_url", lambda object_name: "url"
    )

    app.dependency_overrides[get_current_user] = _override_user(viewer)
    try:
        body = (await client.get(f"/courses/{course.id}/archives")).json()
        assert body[0]["is_mine"] is False
        assert "uploader_id" not in body[0]
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.course_id == course.id))
            await session.execute(delete(Course).where(Course.id == course.id))
            await session.commit()


@pytest.mark.asyncio
async def test_get_course_archives_direct_errors_when_course_missing(
    session_maker,
    make_user,
):
    user = await make_user()
    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await get_course_archives(
                course_id=999999,
                current_user=UserRoles(user_id=user.id, is_admin=False),
                db=session,
            )
        assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_archive_preview_and_download_direct(
    session_maker,
    make_user,
    monkeypatch,
):
    user = await make_user()
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=user.id
    )

    preview_url = "https://example.com/preview"
    download_url = "https://example.com/download"

    def fake_presigned(object_name: str, *, download_name=None):
        return download_url if download_name else preview_url

    monkeypatch.setattr(
        "app.api.services.courses.presigned_get_url",
        fake_presigned,
    )
    monkeypatch.setattr(
        "app.api.services.courses.object_exists", lambda object_name: True
    )

    try:
        async with session_maker() as session:
            preview = await get_archive_preview_url(
                course.id,
                archive.id,
                current_user=UserRoles(user_id=user.id, is_admin=False),
                token="test-access-token",
                db=session,
            )
            download = await get_archive_download_url(
                course.id,
                archive.id,
                current_user=UserRoles(user_id=user.id, is_admin=False),
                db=session,
            )
            assert preview["url"] == preview_url
            assert download == {"url": download_url}

        async with session_maker() as session:
            refreshed = await session.get(Archive, archive.id)
            assert refreshed.download_count == 1
    finally:
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_get_archive_preview_url_not_found(
    client: AsyncClient,
    make_user,
):
    user = await make_user()

    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        response = await client.get("/courses/999/archives/1/preview")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_archive_download_url_not_found(
    client: AsyncClient,
    make_user,
):
    user = await make_user()

    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        response = await client.get("/courses/123/archives/456/download")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_update_archive_direct_sets_fields(
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=admin.id
    )

    try:
        async with session_maker() as session:
            updated = await update_archive(
                course_id=course.id,
                archive_id=archive.id,
                name="Flashcards",
                professor="Prof. Direct",
                archive_type=ArchiveType.QUIZ,
                has_answers=True,
                academic_year=2026,
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
            assert updated.name == "Flashcards"
            assert updated.professor == "Prof. Direct"
            assert updated.archive_type == ArchiveType.QUIZ
            assert updated.has_answers is True
            assert updated.academic_year == 2026
    finally:
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_update_archive_direct_404_when_missing(
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await update_archive(
                course_id=course.id,
                archive_id=9999,
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 404

    async with session_maker() as session:
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


@pytest.mark.asyncio
async def test_update_archive_move_keeps_no_new_course_when_the_move_fails(
    session_maker, make_user
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=admin.id
    )
    new_name = f"Orphan Course {uuid.uuid4().hex[:6]}"

    async with session_maker() as session:
        original_commit = session.commit

        async def commit_failing_on_move():
            # The archive move cannot be saved
            if any(isinstance(obj, Archive) for obj in session.dirty):
                await session.rollback()
                raise RuntimeError("db down")
            await original_commit()

        session.commit = commit_failing_on_move
        with pytest.raises(RuntimeError):
            await update_archive(
                course_id=course.id,
                archive_id=archive.id,
                target_course_name=new_name,
                target_course_category=CourseCategory.GENERAL,
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )

    try:
        # The new course is saved together with the move, or not at all
        async with session_maker() as session:
            result = await session.execute(
                select(Course).where(Course.name == new_name)
            )
            assert result.scalar_one_or_none() is None
    finally:
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.id == archive.id))
            await session.execute(
                delete(Course).where(Course.name.in_([course.name, new_name]))
            )
            await session.commit()


@pytest.mark.asyncio
async def test_update_archive_move_requires_admin(
    client: AsyncClient, session_maker, make_user
):
    user = await make_user()
    course = await _create_course(session_maker)
    other = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=user.id
    )

    app.dependency_overrides[get_current_user] = _override_user(user)
    try:
        response = await client.patch(
            f"/courses/{course.id}/archives/{archive.id}",
            data={"target_course_id": other.id},
        )
        assert response.status_code == 403
        async with session_maker() as session:
            assert (await session.get(Archive, archive.id)).course_id == course.id
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(Archive).where(Archive.id == archive.id))
            await session.execute(
                delete(Course).where(Course.id.in_([course.id, other.id]))
            )
            await session.commit()


@pytest.mark.asyncio
async def test_update_archive_move_missing_payload_raises(
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=admin.id
    )

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            # A new course needs both a name and a category
            await update_archive(
                course_id=course.id,
                archive_id=archive.id,
                target_course_name="Half a Target",
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 400

    async with session_maker() as session:
        await session.execute(delete(Archive).where(Archive.id == archive.id))
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


@pytest.mark.asyncio
async def test_update_archive_move_target_course_missing(
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=admin.id
    )

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await update_archive(
                course_id=course.id,
                archive_id=archive.id,
                target_course_id=999999,
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 404

    async with session_maker() as session:
        await session.execute(delete(Archive).where(Archive.id == archive.id))
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


@pytest.mark.asyncio
async def test_update_archive_move_same_course_by_name_rejected(
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker, name="OverlapCourse")
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=admin.id
    )

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await update_archive(
                course_id=course.id,
                archive_id=archive.id,
                target_course_name=course.name,
                target_course_category=course.category,
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 400

    async with session_maker() as session:
        await session.execute(delete(Archive).where(Archive.id == archive.id))
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


@pytest.mark.asyncio
async def test_update_archive_move_archive_missing(
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await update_archive(
                course_id=course.id,
                archive_id=123456,
                target_course_id=course.id,
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 404

    async with session_maker() as session:
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


@pytest.mark.asyncio
async def test_delete_archive_direct_forbidden_for_non_owner(
    session_maker,
    make_user,
):
    owner = await make_user()
    other = await make_user()
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker, course_id=course.id, uploader_id=owner.id
    )

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await delete_archive(
                course_id=course.id,
                archive_id=archive.id,
                current_user=UserRoles(user_id=other.id, is_admin=False),
                db=session,
            )
        assert exc.value.status_code == 403

    async with session_maker() as session:
        await session.execute(delete(Archive).where(Archive.id == archive.id))
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


@pytest.mark.asyncio
async def test_create_course_duplicate_rejected(
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(
        session_maker,
        name="Duplicate Course",
        category=CourseCategory.GENERAL,
    )

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await create_course(
                course_data=CourseCreate(
                    name="Duplicate Course",
                    category=CourseCategory.GENERAL,
                ),
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 400

    async with session_maker() as session:
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


@pytest.mark.asyncio
async def test_update_course_duplicate_name_rejected(
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    original = await _create_course(session_maker, name="Original-Name")
    other = await _create_course(session_maker, name="Existing-Name")

    try:
        async with session_maker() as session:
            with pytest.raises(HTTPException) as exc:
                await update_course(
                    course_id=original.id,
                    course_data=CourseUpdate(name="Existing-Name"),
                    current_user=UserRoles(user_id=admin.id, is_admin=True),
                    db=session,
                )
            assert exc.value.status_code == 400
    finally:
        async with session_maker() as session:
            await session.execute(
                delete(Course).where(Course.id.in_([original.id, other.id]))
            )
            await session.commit()


@pytest.mark.asyncio
async def test_update_course_not_found_direct(session_maker, make_user):
    admin = await make_user(is_admin=True)

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await update_course(
                course_id=424242,
                course_data=CourseUpdate(name="Missing"),
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_delete_course_not_found_direct(session_maker, make_user):
    admin = await make_user(is_admin=True)

    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await delete_course(
                course_id=123123,
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_admin_delete_course_soft_deletes_archives(
    client: AsyncClient,
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker)
    archive = await _create_archive(
        session_maker,
        course_id=course.id,
        uploader_id=admin.id,
    )

    app.dependency_overrides[get_current_user] = _override_user(admin)
    try:
        response = await client.delete(
            f"/courses/admin/courses/{course.id}"
        )
        assert response.status_code == 200
        body = response.json()
        assert "1 associated archives" in body["message"]

        async with session_maker() as session:
            refreshed_course = await session.get(Course, course.id)
            refreshed_archive = await session.get(Archive, archive.id)
            assert refreshed_course.deleted_at is not None
            assert refreshed_archive.deleted_at is not None
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Archive).where(Archive.id == archive.id)
            )
            await session.execute(
                delete(Course).where(Course.id == course.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_list_all_courses_direct_returns_courses(
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    course = await _create_course(session_maker, name="Visible Course")

    try:
        async with session_maker() as session:
            courses = await list_all_courses(
                current_user=UserRoles(user_id=admin.id, is_admin=True),
                db=session,
            )
            assert any(item.id == course.id for item in courses)
    finally:
        async with session_maker() as session:
            await session.execute(delete(Course).where(Course.id == course.id))
            await session.commit()
