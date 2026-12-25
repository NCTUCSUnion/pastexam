import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import delete

from app.main import app
from app.models.models import (
    Notification,
    NotificationCreate,
    NotificationSeverity,
    UserRoles,
)
from app.utils.auth import get_current_user


async def _create_notification(session_maker, **overrides):
    now = datetime.now(UTC)
    data = NotificationCreate(
        title=f"Test Notification {uuid.uuid4().hex[:6]}",
        body="Hello world",
        severity=NotificationSeverity.INFO,
        is_active=True,
        starts_at=overrides.pop("starts_at", now - timedelta(minutes=5)),
        ends_at=overrides.pop("ends_at", now + timedelta(minutes=5)),
    )
    for field, value in overrides.items():
        setattr(data, field, value)

    async with session_maker() as session:
        notification = Notification(
            **data.model_dump(),
            created_at=now,
            updated_at=now,
        )
        session.add(notification)
        await session.commit()
        await session.refresh(notification)
        return notification


def _override_user(user):
    async def _get_current_user():
        return UserRoles(user_id=user["id"], is_admin=user["is_admin"])

    return _get_current_user


@pytest.mark.asyncio
async def test_public_notification_endpoints_return_active_only(
    client: AsyncClient,
    session_maker,
):
    async with session_maker() as session:
        await session.execute(delete(Notification))
        await session.commit()

    active = await _create_notification(session_maker)
    await _create_notification(
        session_maker,
        is_active=False,
        starts_at=datetime.now(UTC) - timedelta(days=2),
        ends_at=datetime.now(UTC) - timedelta(days=1),
    )

    response = await client.get("/notifications/active")
    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [active.id]

    async with session_maker() as session:
        await session.execute(delete(Notification))
        await session.commit()


@pytest.mark.asyncio
async def test_admin_can_crud_notifications(
    client: AsyncClient,
    session_maker,
    make_user,
):
    admin = await make_user(is_admin=True)
    app.dependency_overrides[get_current_user] = _override_user(
        {"id": admin.id, "is_admin": True}
    )

    created_id = None

    try:
        start_time = datetime.now(UTC)
        end_time = start_time + timedelta(hours=1)
        payload = {
            "title": "Site maintenance",
            "body": "Expected downtime",
            "severity": NotificationSeverity.DANGER.value,
            "is_active": True,
            "starts_at": start_time.isoformat(),
            "ends_at": end_time.isoformat(),
        }
        response = await client.post(
            "/notifications/admin/notifications",
            json=payload,
        )
        assert response.status_code == 201
        created = response.json()
        created_id = created["id"]
        assert created["title"] == payload["title"]

        update_payload = {"title": "Updated title", "is_active": False}
        response = await client.put(
            f"/notifications/admin/notifications/{created_id}",
            json=update_payload,
        )
        assert response.status_code == 200
        updated = response.json()
        assert updated["title"] == "Updated title"
        assert updated["is_active"] is False

        response = await client.get("/notifications/admin/notifications")
        assert response.status_code == 200
        admin_list = response.json()
        assert any(item["id"] == created_id for item in admin_list)

        response = await client.delete(
            f"/notifications/admin/notifications/{created_id}"
        )
        assert response.status_code == 204
        created_id = None
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(Notification))
            await session.commit()


@pytest.mark.asyncio
async def test_update_notification_not_found(client: AsyncClient, make_user):
    admin = await make_user(is_admin=True)
    app.dependency_overrides[get_current_user] = _override_user(
        {"id": admin.id, "is_admin": True}
    )

    try:
        response = await client.put(
            "/notifications/admin/notifications/99999",
            json={"title": "Missing"},
        )
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_delete_notification_not_found(client: AsyncClient, make_user):
    admin = await make_user(is_admin=True)
    app.dependency_overrides[get_current_user] = _override_user(
        {"id": admin.id, "is_admin": True}
    )

    try:
        response = await client.delete("/notifications/admin/notifications/424242")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_admin_notifications_require_admin(
    client: AsyncClient,
    session_maker,
    make_user,
):
    user = await make_user()
    app.dependency_overrides[get_current_user] = _override_user(
        {"id": user.id, "is_admin": False}
    )

    try:
        start_time = datetime.now(UTC)
        end_time = start_time + timedelta(hours=1)
        payload = {
            "title": "Forbidden",
            "body": "Nope",
            "severity": NotificationSeverity.INFO.value,
            "is_active": True,
            "starts_at": start_time.isoformat(),
            "ends_at": end_time.isoformat(),
        }

        response = await client.get("/notifications/admin/notifications")
        assert response.status_code == 403

        response = await client.post("/notifications/admin/notifications", json=payload)
        assert response.status_code == 403

        response = await client.put(
            "/notifications/admin/notifications/1", json={"title": "Nope"}
        )
        assert response.status_code == 403

        response = await client.delete("/notifications/admin/notifications/1")
        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(Notification))
            await session.commit()


@pytest.mark.asyncio
async def test_notification_rejects_invalid_updates(
    client: AsyncClient, session_maker, make_user
):
    admin = await make_user(is_admin=True)
    app.dependency_overrides[get_current_user] = _override_user(
        {"id": admin.id, "is_admin": True}
    )
    now = datetime.now(UTC)
    notification = await _create_notification(
        session_maker, starts_at=now, ends_at=now + timedelta(hours=1)
    )
    path = f"/notifications/admin/notifications/{notification.id}"

    try:
        # Columns that cannot be empty
        for field in ("title", "body", "severity", "is_active"):
            response = await client.put(path, json={field: None})
            assert response.status_code == 422, field

        # An end before the start it would be combined with
        response = await client.put(
            path, json={"ends_at": (now - timedelta(hours=1)).isoformat()}
        )
        assert response.status_code == 422

        # Clearing the dates stays allowed
        response = await client.put(path, json={"starts_at": None, "ends_at": None})
        assert response.status_code == 200
        assert response.json()["ends_at"] is None
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(Notification).where(Notification.id == notification.id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_create_notification_rejects_an_end_before_the_start(
    client: AsyncClient, make_user
):
    admin = await make_user(is_admin=True)
    app.dependency_overrides[get_current_user] = _override_user(
        {"id": admin.id, "is_admin": True}
    )
    now = datetime.now(UTC)
    try:
        response = await client.post(
            "/notifications/admin/notifications",
            json={
                "title": "Backwards",
                "body": "Ends before it starts",
                "starts_at": now.isoformat(),
                "ends_at": (now - timedelta(minutes=1)).isoformat(),
            },
        )
        assert response.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_notification_title_is_limited_to_what_fits(
    client: AsyncClient, make_user
):
    admin = await make_user(is_admin=True)
    app.dependency_overrides[get_current_user] = _override_user(
        {"id": admin.id, "is_admin": True}
    )
    path = "/notifications/admin/notifications"

    try:
        longest = {"title": "公" * 150, "body": "Hello"}
        too_long = {"title": "公" * 151, "body": "Hello"}
        created = await client.post(path, json=longest)
        assert created.status_code == 201
        path_of_it = f"{path}/{created.json()['id']}"

        assert (await client.put(path_of_it, json=longest)).status_code == 200
        assert (await client.put(path_of_it, json=too_long)).status_code == 422
        assert (await client.post(path, json=too_long)).status_code == 422

        assert (await client.delete(path_of_it)).status_code == 204
    finally:
        app.dependency_overrides.pop(get_current_user, None)
