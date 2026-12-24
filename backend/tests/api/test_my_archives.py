import asyncio
import uuid
from datetime import UTC, datetime

import pytest_asyncio
from sqlalchemy import delete, func, select, update

from app.api.services import my_archives
from app.main import app
from app.models.models import (
    Archive,
    ArchiveFavorite,
    ArchiveType,
    ArchiveView,
    Course,
    CourseCategory,
    User,
    UserRoles,
)
from app.utils.auth import get_current_user


@pytest_asyncio.fixture
async def make_course(session_maker):
    """Factory fixture for a course with some archives: (course id, archive ids)"""
    course_ids: list[int] = []

    async def _make_course(archives: int = 0):
        async with session_maker() as session:
            course = Course(
                name=f"Course {uuid.uuid4().hex[:6]}", category=CourseCategory.GENERAL
            )
            session.add(course)
            await session.flush()
            items = [
                Archive(
                    name=f"exam{index}",
                    academic_year=2024,
                    archive_type=ArchiveType.MIDTERM,
                    professor="Prof. Test",
                    object_name=f"archives/{uuid.uuid4().hex}.pdf",
                    course_id=course.id,
                )
                for index in range(archives)
            ]
            session.add_all(items)
            await session.commit()
        course_ids.append(course.id)
        return course.id, [item.id for item in items]

    yield _make_course

    async with session_maker() as session:
        await session.execute(delete(Archive).where(Archive.course_id.in_(course_ids)))
        await session.execute(delete(Course).where(Course.id.in_(course_ids)))
        await session.commit()


@pytest_asyncio.fixture
async def user(make_user):
    user = await make_user()
    _sign_in(user)
    yield user
    app.dependency_overrides.pop(get_current_user, None)


def _sign_in(user):
    app.dependency_overrides[get_current_user] = lambda: UserRoles(user_id=user.id)


def _ids(items) -> list[int]:
    return [item["id"] for item in items]


async def _put(client, kind: str, archive_id: int):
    response = await client.put(f"/users/me/{kind}/{archive_id}")
    assert response.status_code == 200
    return response.json()


async def _get_mine(client) -> dict:
    response = await client.get("/users/me/archives")
    assert response.status_code == 200
    return response.json()


async def _count(session_maker, table, user_id: int) -> int:
    async with session_maker() as session:
        return await session.scalar(
            select(func.count()).select_from(table).where(table.user_id == user_id)
        )


async def test_requires_login(client):
    for method, path in (
        ("GET", "/users/me/archives"),
        ("GET", "/users/me/favorites"),
        ("PUT", "/users/me/favorites/1"),
        ("DELETE", "/users/me/favorites/1"),
        ("PUT", "/users/me/recent/1"),
    ):
        assert (await client.request(method, path)).status_code in (401, 403)


async def test_favorites_are_listed_newest_first(client, user, make_course):
    course_id, archives = await make_course(7)
    for archive_id in archives:
        answer = await _put(client, "favorites", archive_id)

    newest_first = archives[::-1]
    mine = await _get_mine(client)
    # Every change answers with the same as the archive page loads
    assert mine["favorites"] == answer
    assert _ids(answer["items"]) == newest_first[:5]
    assert answer["ids"] == newest_first
    assert mine["recent"] == []

    everything = (await client.get("/users/me/favorites")).json()
    assert _ids(everything) == newest_first
    assert everything[0] == {
        "id": archives[-1],
        "name": "exam6",
        "academic_year": 2024,
        "archive_type": "midterm",
        "professor": "Prof. Test",
        "course_id": course_id,
        "course_name": everything[0]["course_name"],
    }


async def test_favoriting_and_removing_twice_is_harmless(
    client, user, make_course, session_maker
):
    _, (first, second) = await make_course(2)
    await _put(client, "favorites", first)
    await _put(client, "favorites", second)
    # Keeps its place
    assert (await _put(client, "favorites", first))["ids"] == [second, first]
    assert await _count(session_maker, ArchiveFavorite, user.id) == 2

    for _ in range(2):
        response = await client.delete(f"/users/me/favorites/{second}")
        assert response.status_code == 200
        assert response.json()["ids"] == [first]


async def test_favorites_are_limited(client, user, make_course, monkeypatch):
    monkeypatch.setattr(my_archives, "MAX_FAVORITES", 2)
    _, archives = await make_course(4)

    # Also when they arrive at the same time
    responses = await asyncio.gather(
        *(client.put(f"/users/me/favorites/{archive_id}") for archive_id in archives)
    )
    assert sorted(response.status_code for response in responses) == [200, 200, 409, 409]
    refused = next(response for response in responses if response.status_code == 409)
    assert refused.json()["detail"] == "最多只能收藏 2 份考古題"

    kept = (await _get_mine(client))["favorites"]["ids"]
    # One that is already a favorite is still fine
    await _put(client, "favorites", kept[0])
    await client.delete(f"/users/me/favorites/{kept[0]}")
    await _put(client, "favorites", kept[0])


async def test_recent_keeps_the_last_five_without_doubles(
    client, user, make_course, session_maker
):
    _, archives = await make_course(7)
    for archive_id in archives:
        await _put(client, "recent", archive_id)
    a, b, c, d, e = archives[2:]
    assert _ids((await _get_mine(client))["recent"]) == [e, d, c, b, a]
    assert await _count(session_maker, ArchiveView, user.id) == 5

    # Seen again: moves to the front
    assert _ids(await _put(client, "recent", b)) == [b, e, d, c, a]
    assert (await _get_mine(client))["favorites"] == {"items": [], "ids": []}


async def test_lists_belong_to_one_user(client, user, make_user, make_course):
    _, (archive_id,) = await make_course(1)
    await _put(client, "favorites", archive_id)
    await _put(client, "recent", archive_id)

    other = await make_user()
    _sign_in(other)
    assert await _get_mine(client) == {
        "favorites": {"items": [], "ids": []},
        "recent": [],
    }
    await client.delete(f"/users/me/favorites/{archive_id}")
    _sign_in(user)
    assert (await _get_mine(client))["favorites"]["ids"] == [archive_id]


async def test_deleted_archives_disappear(client, user, make_course, session_maker):
    _, (deleted, kept) = await make_course(2)
    gone_course_id, (of_gone_course,) = await make_course(1)
    for archive_id in (deleted, kept, of_gone_course):
        await _put(client, "favorites", archive_id)
        await _put(client, "recent", archive_id)

    async with session_maker() as session:
        for table, row_id in ((Archive, deleted), (Course, gone_course_id)):
            await session.execute(
                update(table)
                .where(table.id == row_id)
                .values(deleted_at=datetime.now(UTC))
            )
        await session.commit()

    mine = await _get_mine(client)
    assert mine["favorites"]["ids"] == _ids(mine["favorites"]["items"]) == [kept]
    assert _ids(mine["recent"]) == [kept]
    assert _ids((await client.get("/users/me/favorites")).json()) == [kept]

    for archive_id in (deleted, of_gone_course, 2_000_000_000):
        for kind in ("favorites", "recent"):
            response = await client.put(f"/users/me/{kind}/{archive_id}")
            assert response.status_code == 404

    # Deleted ones do not take up a place among the last five
    _, more = await make_course(4)
    for archive_id in more:
        await _put(client, "recent", archive_id)
    assert _ids((await _get_mine(client))["recent"]) == [*more[::-1], kept]


async def test_moved_archives_show_their_new_course(
    client, user, make_course, session_maker
):
    _, (archive_id,) = await make_course(1)
    target_id, _ = await make_course()
    await _put(client, "favorites", archive_id)
    await _put(client, "recent", archive_id)

    async with session_maker() as session:
        await session.execute(
            update(Archive).where(Archive.id == archive_id).values(course_id=target_id)
        )
        await session.commit()
        name = await session.scalar(select(Course.name).where(Course.id == target_id))

    mine = await _get_mine(client)
    for item in (*mine["favorites"]["items"], *mine["recent"]):
        assert (item["course_id"], item["course_name"]) == (target_id, name)


async def test_rows_go_away_with_the_user_or_the_archive(
    client, user, make_user, make_course, session_maker
):
    _, (first, second) = await make_course(2)
    for archive_id in (first, second):
        await _put(client, "favorites", archive_id)
        await _put(client, "recent", archive_id)

    async with session_maker() as session:
        await session.execute(delete(Archive).where(Archive.id == first))
        await session.commit()
    for table in (ArchiveFavorite, ArchiveView):
        assert await _count(session_maker, table, user.id) == 1

    async with session_maker() as session:
        await session.execute(delete(User).where(User.id == user.id))
        await session.commit()
    for table in (ArchiveFavorite, ArchiveView):
        assert await _count(session_maker, table, user.id) == 0
