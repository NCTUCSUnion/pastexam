import uuid
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, func, select

from app.api.services.push import MAX_DEVICES_PER_USER
from app.core.config import settings
from app.main import app
from app.models.models import (
    Course,
    CourseSubscription,
    Notification,
    PushSubscription,
    UserRoles,
)
from app.utils.auth import get_current_user
from app.utils.redis import get_redis
from app.utils.vapid import b64url_encode, encode_public_key, load_private_key

PRIVATE_KEY = b64url_encode(b"\x07" * 32)
# Any valid public key does for a device that gets nothing
P256DH = encode_public_key(load_private_key(b64url_encode(b"\x08" * 32)))
AUTH = b64url_encode(b"\x01" * 16)


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", PRIVATE_KEY)


@pytest.fixture
def sign_in():
    def _sign_in(user, is_admin=False):
        app.dependency_overrides[get_current_user] = lambda: UserRoles(
            user_id=user.id, is_admin=is_admin
        )

    yield _sign_in
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
async def course(session_maker):
    async with session_maker() as session:
        course = Course(name=f"Push {uuid.uuid4().hex[:8]}", category="general")
        session.add(course)
        await session.commit()
    yield course
    async with session_maker() as session:
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


def _endpoint() -> str:
    return f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}"


def _device(endpoint: str, **preferences) -> dict:
    return {
        "endpoint": endpoint,
        "keys": {"p256dh": P256DH, "auth": AUTH},
        "preferences": preferences,
    }


async def _state(client, endpoint=None) -> dict:
    response = await client.post("/push/state", json={"endpoint": endpoint})
    assert response.status_code == 200
    # Not even the user's own
    assert "endpoint" not in response.text
    assert P256DH not in response.text
    return response.json()


async def test_push_needs_a_login(client):
    for method, path in (
        ("POST", "/push/state"),
        ("PUT", "/push/device"),
        ("POST", "/push/device/remove"),
        ("PUT", "/push/courses/1"),
        ("DELETE", "/push/courses/1"),
    ):
        response = await client.request(method, path, json={})
        assert response.status_code in (401, 403)


async def test_a_device_is_saved_changed_and_removed(client, make_user, sign_in):
    sign_in(await make_user())
    endpoint = _endpoint()
    state = await _state(client, endpoint)
    assert state["preferences"] is None
    assert len(state["public_key"]) == 87

    response = await client.put("/push/device", json=_device(endpoint))
    assert response.status_code == 204
    state = await _state(client, endpoint)
    assert state["preferences"] == {
        "announcement": True,
        "course_exam": True,
        "report_result": True,
    }
    # Other browsers of the same user are not affected
    assert (await _state(client, _endpoint()))["preferences"] is None
    assert (await _state(client))["preferences"] is None

    await client.put("/push/device", json=_device(endpoint, announcement=False))
    state = await _state(client, endpoint)
    assert state["preferences"] == {
        "announcement": False,
        "course_exam": True,
        "report_result": True,
    }

    response = await client.post("/push/device/remove", json={"endpoint": endpoint})
    assert response.status_code == 204
    assert (await _state(client, endpoint))["preferences"] is None


async def test_a_browser_only_notifies_the_user_who_enabled_it_last(
    client, make_user, sign_in, session_maker
):
    first, second = await make_user(), await make_user()
    endpoint = _endpoint()
    sign_in(first)
    await client.put("/push/device", json=_device(endpoint, announcement=False))

    sign_in(second)
    assert (await _state(client, endpoint))["preferences"] is None
    # Someone else's device cannot be removed
    await client.post("/push/device/remove", json={"endpoint": endpoint})
    async with session_maker() as session:
        owner = select(PushSubscription.user_id).where(
            PushSubscription.endpoint == endpoint
        )
        assert await session.scalar(owner) == first.id

    await client.put("/push/device", json=_device(endpoint))
    state = await _state(client, endpoint)
    assert state["preferences"] == {
        "announcement": True,
        "course_exam": True,
        "report_result": True,
    }
    sign_in(first)
    assert (await _state(client, endpoint))["preferences"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"endpoint": "https://169.254.169.254/latest/meta-data"},
        {"endpoint": "http://fcm.googleapis.com/fcm/send/abc"},
        {"endpoint": "https://fcm.googleapis.com/" + "a" * 3000},
        {"keys": {"p256dh": "AAAA", "auth": AUTH}},
        {"preferences": {"unknown": True}},
    ],
)
async def test_unsupported_devices_are_refused(client, make_user, sign_in, change):
    sign_in(await make_user())
    response = await client.put("/push/device", json={**_device(_endpoint()), **change})
    assert response.status_code == 422


async def test_the_oldest_device_makes_room(client, make_user, sign_in, session_maker):
    user = await make_user()
    sign_in(user)
    endpoints = [_endpoint() for _ in range(MAX_DEVICES_PER_USER + 1)]
    for endpoint in endpoints:
        await client.put("/push/device", json=_device(endpoint))

    async with session_maker() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(PushSubscription)
            .where(PushSubscription.user_id == user.id)
        )
    assert count == MAX_DEVICES_PER_USER
    assert (await _state(client, endpoints[0]))["preferences"] is None
    assert (await _state(client, endpoints[-1]))["preferences"] is not None


async def test_saving_devices_is_rate_limited(client, make_user, sign_in, monkeypatch):
    monkeypatch.setattr(settings, "PUSH_DEVICE_LIMIT_PER_HOUR", 1)
    user = await make_user()
    sign_in(user)
    endpoint = _endpoint()
    assert (await client.put("/push/device", json=_device(endpoint))).status_code == 204
    response = await client.put("/push/device", json=_device(endpoint))
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    await get_redis().delete(f"ratelimit:push-device:{user.id}")


async def test_disabled_push_offers_no_key(client, make_user, sign_in, monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "")
    sign_in(await make_user())
    assert (await _state(client))["public_key"] is None
    response = await client.put("/push/device", json=_device(_endpoint()))
    assert response.status_code == 503


async def test_courses_are_subscribed_and_unsubscribed(
    client, make_user, sign_in, session_maker, course
):
    user = await make_user()
    sign_in(user)
    for _ in range(2):
        response = await client.put(f"/push/courses/{course.id}")
        assert response.status_code == 204
    assert (await _state(client))["courses"] == [{"id": course.id, "name": course.name}]

    sign_in(await make_user())
    assert (await _state(client))["courses"] == []
    await client.delete(f"/push/courses/{course.id}")

    async with session_maker() as session:
        rows = await session.scalars(
            select(CourseSubscription.user_id).where(
                CourseSubscription.course_id == course.id
            )
        )
        assert rows.all() == [user.id]

    sign_in(user)
    response = await client.delete(f"/push/courses/{course.id}")
    assert response.status_code == 204
    assert (await _state(client))["courses"] == []
    assert (await client.put("/push/courses/999999999")).status_code == 404


async def test_logging_out_removes_the_device(client, make_user):
    async def log_in(user) -> dict:
        response = await client.post(
            "/auth/login", data={"username": user.name, "password": user.password}
        )
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    first, second = await make_user(), await make_user()
    first_login, second_login = await log_in(first), await log_in(second)
    endpoint = _endpoint()
    await client.put("/push/device", json=_device(endpoint), headers=first_login)

    # A tab of another user in the same browser
    response = await client.post(
        "/auth/logout", json={"push_endpoint": endpoint}, headers=second_login
    )
    assert response.status_code == 200
    body = {"endpoint": endpoint}
    state = await client.post("/push/state", json=body, headers=first_login)
    assert state.json()["preferences"] is not None

    await client.post(
        "/auth/logout", json={"push_endpoint": endpoint}, headers=first_login
    )
    state = await client.post("/push/state", json=body, headers=await log_in(first))
    assert state.json()["preferences"] is None


async def test_a_push_that_cannot_be_queued_fails_no_announcement(
    client, make_user, sign_in, session_maker, monkeypatch
):
    pool = AsyncMock(side_effect=ConnectionError)
    monkeypatch.setattr("app.utils.jobs.get_redis_pool", pool)
    sign_in(await make_user(), is_admin=True)
    response = await client.post(
        "/notifications/admin/notifications", json={"title": "Title", "body": "Body"}
    )
    assert response.status_code == 201
    pool.assert_awaited_once()
    async with session_maker() as session:
        await session.execute(
            delete(Notification).where(Notification.id == response.json()["id"])
        )
        await session.commit()
