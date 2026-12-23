from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import delete

from app.core.config import settings
from app.main import app
from app.models.models import (
    Archive,
    ArchiveType,
    Course,
    CourseCategory,
    ReviewItem,
    UserRoles,
)
from app.utils.auth import get_current_user

SITE_ISSUE = {
    "type": "site_issue",
    "reason": "bug",
    "title": "Cannot zoom",
    "description": "Nothing happens",
    "page": "/archive",
}


def _login(user):
    async def _current_user():
        return UserRoles(user_id=user.id, is_admin=user.is_admin)

    app.dependency_overrides[get_current_user] = _current_user


@pytest_asyncio.fixture
async def people(make_user, session_maker):
    async with session_maker() as session:
        await session.execute(delete(ReviewItem))
        await session.commit()
    user, other = await make_user(), await make_user()
    admin = await make_user(is_admin=True)
    yield user, other, admin
    app.dependency_overrides.pop(get_current_user, None)
    async with session_maker() as session:
        await session.execute(delete(ReviewItem))
        await session.commit()


@pytest_asyncio.fixture
async def archive(session_maker, people):
    async with session_maker() as session:
        course = Course(name="Reported course", category=CourseCategory.JUNIOR)
        session.add(course)
        await session.flush()
        archive = Archive(
            name="midterm",
            academic_year=2024,
            archive_type=ArchiveType.MIDTERM,
            professor="Prof",
            object_name="reports/test.pdf",
            course_id=course.id,
            uploader_id=people[0].id,
        )
        session.add(archive)
        await session.commit()
        ids = archive.id, course.id
    yield ids
    async with session_maker() as session:
        await session.execute(delete(ReviewItem))
        await session.execute(delete(Archive).where(Archive.id == ids[0]))
        await session.execute(delete(Course).where(Course.id == ids[1]))
        await session.commit()


@pytest.mark.asyncio
async def test_a_report_is_handled_and_its_result_shown(client, people, archive):
    user, other, admin = people
    archive_id, course_id = archive
    _login(user)
    response = await client.post(
        "/reports",
        json={
            "type": "wrong_archive",
            "archive_id": archive_id,
            "reason": "year_or_type",
            "description": " It is 2023 ",
        },
    )
    assert response.status_code == 201
    assert response.json()["title"] == "Reported course 2024 期中考"

    _login(other)
    assert (await client.get("/reports/mine")).json() == []

    _login(admin)
    assert (await client.get("/reports/admin/pending-count")).json() == {"count": 1}
    page = (await client.get("/reports/admin/items")).json()
    assert page["total"] == 1
    item = page["items"][0]
    assert item["reporter_name"] == user.name
    assert item["description"] == "It is 2023"
    assert (item["archive_id"], item["course_id"]) == (archive_id, course_id)

    path = f"/reports/admin/items/{item['id']}/handle"
    assert (await client.post(path, json={"result": " "})).status_code == 422
    assert (await client.post(path, json={"result": "Corrected"})).status_code == 200
    # Another admin does not overwrite the result
    assert (await client.post(path, json={"result": "Again"})).status_code == 409
    assert (await client.get("/reports/admin/pending-count")).json() == {"count": 0}
    handled = (await client.get("/reports/admin/items?state=handled")).json()["items"]
    assert handled[0]["handled_by_name"] == admin.name

    _login(user)
    mine = (await client.get("/reports/mine")).json()
    assert mine[0]["result"] == "Corrected"
    # Who handled it is not told
    assert "handled_by_name" not in mine[0]


@pytest.mark.asyncio
async def test_a_deleted_archive_keeps_its_report_without_a_link(
    client, people, archive, session_maker
):
    user, _, admin = people
    _login(user)
    body = {"type": "wrong_archive", "archive_id": archive[0], "reason": "unclear"}
    assert (await client.post("/reports", json=body)).status_code == 201
    async with session_maker() as session:
        (await session.get(Archive, archive[0])).deleted_at = datetime.now(UTC)
        await session.commit()

    assert (await client.post("/reports", json=body)).status_code == 404
    _login(admin)
    item = (await client.get("/reports/admin/items")).json()["items"][0]
    assert item["title"] == "Reported course 2024 期中考"
    assert item["archive_id"] is None
    assert item["course_id"] is None


@pytest.mark.asyncio
async def test_other_reports_and_the_type_filter(client, people):
    user, _, admin = people
    _login(user)
    headers = {"user-agent": "Browser/1"}
    response = await client.post("/reports", json=SITE_ISSUE, headers=headers)
    assert response.status_code == 201
    missing = {
        "type": "missing_archive",
        "course": "Probability",
        "professor": "Prof",
        "archive_type": "final",
    }
    response = await client.post("/reports", json=missing)
    assert response.json()["title"] == "Probability Prof 期末考"
    titles = [report["title"] for report in (await client.get("/reports/mine")).json()]
    assert titles == ["Probability Prof 期末考", "Cannot zoom"]

    _login(admin)
    page = (await client.get("/reports/admin/items?type=site_issue")).json()
    assert page["total"] == 1
    assert page["items"][0]["details"] == {
        "page": "/archive",
        "user_agent": "Browser/1",
    }


@pytest.mark.asyncio
async def test_old_handled_reports_are_hidden_but_waiting_ones_stay(
    client, people, session_maker
):
    user = people[0]
    old = datetime.now(UTC) - timedelta(days=200)
    async with session_maker() as session:
        for title, handled_at in (("waiting", None), ("handled", old)):
            session.add(
                ReviewItem(
                    type="site_issue",
                    title=title,
                    reporter_id=user.id,
                    created_at=old,
                    handled_at=handled_at,
                )
            )
        await session.commit()
    _login(user)
    reports = (await client.get("/reports/mine")).json()
    assert [report["title"] for report in reports] == ["waiting"]


@pytest.mark.asyncio
async def test_reports_are_checked_and_limited(client, people, monkeypatch):
    user = people[0]
    _login(user)
    for change in ({"title": " "}, {"type": "downloads"}, {"reason": "nonsense"}):
        response = await client.post("/reports", json={**SITE_ISSUE, **change})
        assert response.status_code == 422
    monkeypatch.setattr(settings, "REPORT_LIMIT_PER_HOUR", 1)
    assert (await client.post("/reports", json=SITE_ISSUE)).status_code == 201
    response = await client.post("/reports", json=SITE_ISSUE)
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


@pytest.mark.asyncio
async def test_only_admins_see_and_handle_reports(client, people):
    _login(people[0])
    assert (await client.get("/reports/admin/items")).status_code == 403
    assert (await client.get("/reports/admin/pending-count")).status_code == 403
    response = await client.post("/reports/admin/items/1/handle", json={"result": "x"})
    assert response.status_code == 403
