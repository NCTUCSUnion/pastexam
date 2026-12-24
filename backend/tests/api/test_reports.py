from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.api.services import reports
from app.core.config import settings
from app.main import app
from app.models.models import (
    Archive,
    ArchiveType,
    Course,
    CourseCategory,
    ReviewItem,
    ReviewItemType,
    UserRoles,
)
from app.utils.auth import get_current_user
from app.utils.review_items import add_archive_item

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


@pytest_asyncio.fixture
async def noticed(session_maker, archive, monkeypatch):
    """Adds what the site notices about an archive, and collects the jobs started."""
    jobs = []

    async def start_processing():
        jobs.append("processing")

    monkeypatch.setattr(reports, "start_processing", start_processing)

    async def _add(item_type, details):
        async with session_maker() as session:
            await add_archive_item(session, item_type, archive[0], details)
            await session.commit()
            return await session.scalar(
                select(ReviewItem.id).where(ReviewItem.type == item_type.value)
            )

    _add.jobs = jobs
    return _add


@pytest.mark.asyncio
async def test_an_admin_corrects_the_direction_of_pages(
    client, people, noticed, session_maker
):
    item_id = await noticed(ReviewItemType.ORIENTATION, {"pages": [2, 5]})
    _login(people[2])
    path = f"/reports/admin/items/{item_id}/turn"
    for turns in ({"2": 1}, {"2": 1, "5": 4}, {"2": 1, "5": 0, "6": 1}):
        assert (await client.post(path, json={"turns": turns})).status_code == 422
    # Not an item of this kind
    wrong = await client.post(f"/reports/admin/items/{item_id}/reprocess")
    assert wrong.status_code == 404

    response = await client.post(path, json={"turns": {"2": 1, "5": 0}})
    assert response.status_code == 200
    assert noticed.jobs == ["processing"]
    async with session_maker() as session:
        item = await session.get(ReviewItem, item_id)
        assert item.details == {"pages": [2, 5], "turns": {"2": 1}}
        assert item.handled_by_id == people[2].id
    assert (
        await client.post(path, json={"turns": {"2": 1, "5": 0}})
    ).status_code == 409


@pytest.mark.asyncio
async def test_pages_that_are_right_need_no_job(client, people, noticed):
    item_id = await noticed(ReviewItemType.ORIENTATION, {"pages": [2]})
    _login(people[2])
    response = await client.post(
        f"/reports/admin/items/{item_id}/turn", json={"turns": {"2": 0}}
    )
    assert response.json()["result"] == "確認無誤"
    assert noticed.jobs == []


@pytest.mark.asyncio
async def test_a_failed_file_is_processed_again(
    client, people, noticed, archive, session_maker
):
    item_id = await noticed(ReviewItemType.PROCESSING_FAILED, {"failed": ["ocr"]})
    async with session_maker() as session:
        (await session.get(Archive, archive[0])).processed_at = datetime.now(UTC)
        await session.commit()
    _login(people[2])
    response = await client.post(f"/reports/admin/items/{item_id}/reprocess")
    assert response.status_code == 200
    assert noticed.jobs == ["processing"]
    async with session_maker() as session:
        assert (await session.get(Archive, archive[0])).processed_at is None


@pytest.mark.asyncio
async def test_problems_of_a_deleted_archive_are_not_shown(
    client, people, noticed, archive, session_maker
):
    await noticed(ReviewItemType.ORIENTATION, {"pages": [2]})
    _login(people[2])
    assert (await client.get("/reports/admin/items")).json()["total"] == 1
    async with session_maker() as session:
        (await session.get(Archive, archive[0])).deleted_at = datetime.now(UTC)
        await session.commit()
    assert (await client.get("/reports/admin/items")).json()["total"] == 0
    assert (await client.get("/reports/admin/pending-count")).json() == {"count": 0}


@pytest.mark.asyncio
async def test_only_admins_change_files(client, people, noticed):
    item_id = await noticed(ReviewItemType.ORIENTATION, {"pages": [2]})
    _login(people[0])
    path = f"/reports/admin/items/{item_id}"
    response = await client.post(f"{path}/turn", json={"turns": {"2": 1}})
    assert response.status_code == 403
    assert (await client.post(f"{path}/reprocess")).status_code == 403
