import json
from datetime import UTC, datetime

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlmodel import select
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.db import session as db_session
from app.main import app
from app.models.models import (
    Archive,
    ArchiveDiscussionMessage,
    ArchiveType,
    Course,
    CourseCategory,
    User,
    UserRoles,
)
from app.utils.auth import get_current_user
from app.utils.discussion_hub import discussion_hub


def _override_user(user_id: int, *, is_admin: bool = False):
    async def _get_current_user():
        return UserRoles(user_id=user_id, is_admin=is_admin)

    return _get_current_user


@pytest.mark.asyncio
async def test_discussion_ws_sends_history_and_ignores_blank(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user(name="ws-user", nickname="Nick")

    async with session_maker() as session:
        course = Course(name="Course", category=CourseCategory.FRESHMAN)
        session.add(course)
        await session.commit()
        await session.refresh(course)

        archive = Archive(
            name="Exam",
            academic_year=2024,
            archive_type=ArchiveType.FINAL,
            professor="Prof",
            has_answers=False,
            object_name="obj.pdf",
            uploader_id=user.id,
            course_id=course.id,
        )
        session.add(archive)
        await session.commit()
        await session.refresh(archive)

        archive_id = archive.id
        course_id = course.id

    purposes = []

    async def fake_ws_payload(websocket, purpose):
        purposes.append(purpose)
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    monkeypatch.setattr(
        "app.api.services.courses.get_ws_ticket_payload", fake_ws_payload
    )
    sessions_opened = []
    session_factory = db_session.AsyncSessionLocal

    def counting_session_factory(*args, **kwargs):
        sessions_opened.append(1)
        return session_factory(*args, **kwargs)

    monkeypatch.setattr(db_session, "AsyncSessionLocal", counting_session_factory)

    with TestClient(app) as ws_client, ws_client.websocket_connect(
        f"/courses/{course_id}/archives/{archive_id}/discussion/ws"
    ) as ws:
        first = ws.receive_json()
        assert first["type"] == "history"
        assert first["messages"] == []
        # The panel shows the user's own name from this, without asking /users/me
        assert first["me"] == {"nickname": "Nick", "name": "ws-user"}
        # The checks and the history share one database session
        assert len(sessions_opened) == 1
        assert purposes == [f"discussion:{archive_id}"]

        ws.send_text(json.dumps({"type": "send", "content": "   "}))

    async with session_maker() as session:
        result = await session.execute(
            select(ArchiveDiscussionMessage).where(
                ArchiveDiscussionMessage.archive_id == archive_id
            )
        )
        assert result.scalars().all() == []


@pytest.mark.asyncio
async def test_discussion_ws_accepts_padded_message_within_limit(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user(name="ws-user-2", nickname="Nick2")

    async with session_maker() as session:
        course = Course(name="Course2", category=CourseCategory.FRESHMAN)
        session.add(course)
        await session.commit()
        await session.refresh(course)

        archive = Archive(
            name="Exam2",
            academic_year=2024,
            archive_type=ArchiveType.FINAL,
            professor="Prof",
            has_answers=False,
            object_name="obj2.pdf",
            uploader_id=user.id,
            course_id=course.id,
        )
        session.add(archive)
        await session.commit()
        await session.refresh(archive)

        archive_id = archive.id
        course_id = course.id

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    monkeypatch.setattr(
        "app.api.services.courses.get_ws_ticket_payload", fake_ws_payload
    )

    content = "a" * 200
    raw = f"  {content}  "

    with TestClient(app) as ws_client, ws_client.websocket_connect(
        f"/courses/{course_id}/archives/{archive_id}/discussion/ws"
    ) as ws:
        ws.receive_json()  # history
        ws.send_text(json.dumps({"type": "send", "content": raw}))
        msg = ws.receive_json()

    assert msg["type"] == "message"
    assert msg["message"]["content"] == content
    assert msg["message"]["user_name"] == "Nick2"

    async with session_maker() as session:
        await session.execute(
            delete(ArchiveDiscussionMessage).where(
                ArchiveDiscussionMessage.archive_id == archive_id
            )
        )
        await session.commit()


@pytest.mark.asyncio
async def test_discussion_ws_rejects_message_too_long(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user(name="ws-user-3", nickname="Nick3")

    async with session_maker() as session:
        course = Course(name="Course3", category=CourseCategory.FRESHMAN)
        session.add(course)
        await session.commit()
        await session.refresh(course)

        archive = Archive(
            name="Exam3",
            academic_year=2024,
            archive_type=ArchiveType.FINAL,
            professor="Prof",
            has_answers=False,
            object_name="obj3.pdf",
            uploader_id=user.id,
            course_id=course.id,
        )
        session.add(archive)
        await session.commit()
        await session.refresh(archive)

        archive_id = archive.id
        course_id = course.id

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    monkeypatch.setattr(
        "app.api.services.courses.get_ws_ticket_payload", fake_ws_payload
    )

    with TestClient(app) as ws_client, ws_client.websocket_connect(
        f"/courses/{course_id}/archives/{archive_id}/discussion/ws"
    ) as ws:
        ws.receive_json()  # history
        ws.send_text(json.dumps({"type": "send", "content": "a" * 201}))
        err = ws.receive_json()

    assert err["type"] == "error"
    assert err["code"] == "message_too_long"

    async with session_maker() as session:
        await session.execute(
            delete(ArchiveDiscussionMessage).where(
                ArchiveDiscussionMessage.archive_id == archive_id
            )
        )
        await session.commit()


@pytest.mark.asyncio
async def test_discussion_delete_requires_owner_or_admin(
    client, session_maker, make_user
):
    owner = await make_user(name="owner", nickname="Owner")
    other = await make_user(name="other", nickname="Other")

    async with session_maker() as session:
        course = Course(name="Course4", category=CourseCategory.FRESHMAN)
        session.add(course)
        await session.commit()
        await session.refresh(course)

        archive = Archive(
            name="Exam4",
            academic_year=2024,
            archive_type=ArchiveType.FINAL,
            professor="Prof",
            has_answers=False,
            object_name="obj4.pdf",
            uploader_id=owner.id,
            course_id=course.id,
        )
        session.add(archive)
        await session.commit()
        await session.refresh(archive)

        message = ArchiveDiscussionMessage(
            archive_id=archive.id,
            user_id=owner.id,
            content="hello",
            created_at=datetime.now(UTC),
        )
        session.add(message)
        await session.commit()
        await session.refresh(message)

        course_id = course.id
        archive_id = archive.id
        message_id = message.id

    app.dependency_overrides[get_current_user] = _override_user(
        other.id, is_admin=False
    )
    try:
        response = await client.delete(
            f"/courses/{course_id}/archives/{archive_id}/discussion/{message_id}"
        )
        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    app.dependency_overrides[get_current_user] = _override_user(
        owner.id, is_admin=False
    )
    try:
        response = await client.delete(
            f"/courses/{course_id}/archives/{archive_id}/discussion/{message_id}"
        )
        assert response.status_code == 200
        assert response.json()["success"] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    async with session_maker() as session:
        await session.execute(
            delete(ArchiveDiscussionMessage).where(
                ArchiveDiscussionMessage.archive_id == archive_id
            )
        )
        await session.commit()


def _access_token(user_id: int) -> str:
    exp = int(datetime.now(UTC).timestamp()) + 3600
    return jwt.encode(
        {"uid": user_id, "exp": exp}, settings.SECRET_KEY, settings.ALGORITHM
    )


async def _make_discussion_archive(session_maker, uploader_id: int, suffix: str):
    async with session_maker() as session:
        course = Course(name=f"Course-{suffix}", category=CourseCategory.FRESHMAN)
        session.add(course)
        await session.commit()
        await session.refresh(course)

        archive = Archive(
            name=f"Exam-{suffix}",
            academic_year=2024,
            archive_type=ArchiveType.FINAL,
            professor="Prof",
            has_answers=False,
            object_name=f"obj-{suffix}.pdf",
            uploader_id=uploader_id,
            course_id=course.id,
        )
        session.add(archive)
        await session.commit()
        await session.refresh(archive)
        return course.id, archive.id


async def _stored_message_count(session_maker, archive_id: int) -> int:
    async with session_maker() as session:
        result = await session.execute(
            select(ArchiveDiscussionMessage).where(
                ArchiveDiscussionMessage.archive_id == archive_id
            )
        )
        return len(result.scalars().all())


@pytest.mark.asyncio
async def test_discussion_ws_closes_when_user_deleted_mid_connection(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user(name="ws-user-deleted", nickname="Gone")
    course_id, archive_id = await _make_discussion_archive(
        session_maker, user.id, "deleted"
    )

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    monkeypatch.setattr(
        "app.api.services.courses.get_ws_ticket_payload", fake_ws_payload
    )

    with TestClient(app) as ws_client, ws_client.websocket_connect(
        f"/courses/{course_id}/archives/{archive_id}/discussion/ws"
    ) as ws:
        ws.receive_json()  # history

        async with session_maker() as session:
            db_user = await session.get(User, user.id)
            db_user.deleted_at = datetime.now(UTC)
            await session.commit()

        ws.send_text(json.dumps({"type": "send", "content": "still here?"}))
        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_json()

    assert exc_info.value.code == 4401
    assert await _stored_message_count(session_maker, archive_id) == 0


@pytest.mark.asyncio
async def test_discussion_ws_closes_when_token_blacklisted_mid_connection(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user(name="ws-user-logout", nickname="Bye")
    course_id, archive_id = await _make_discussion_archive(
        session_maker, user.id, "logout"
    )
    blacklisted = {"value": False}

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    async def fake_is_blacklisted(token):
        return blacklisted["value"]

    monkeypatch.setattr(
        "app.api.services.courses.get_ws_ticket_payload", fake_ws_payload
    )
    monkeypatch.setattr(
        "app.api.services.courses.is_token_blacklisted", fake_is_blacklisted
    )

    with TestClient(app) as ws_client, ws_client.websocket_connect(
        f"/courses/{course_id}/archives/{archive_id}/discussion/ws"
    ) as ws:
        ws.receive_json()  # history
        blacklisted["value"] = True
        ws.send_text(json.dumps({"type": "send", "content": "after logout"}))
        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_json()

    assert exc_info.value.code == 4401
    assert await _stored_message_count(session_maker, archive_id) == 0


@pytest.mark.asyncio
async def test_discussion_ws_opens_with_the_ticket_from_the_preview(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user(name="ws-ticket-user", nickname="Ticket")
    course_id, archive_id = await _make_discussion_archive(
        session_maker, user.id, "ticket"
    )
    token = _access_token(user.id)
    monkeypatch.setattr(
        "app.api.services.courses.presigned_get_url", lambda object_name: "url"
    )

    response = await client.get(
        f"/courses/{course_id}/archives/{archive_id}/preview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    ticket = response.json()["ws_ticket"]
    path = f"/courses/{course_id}/archives/{archive_id}/discussion/ws"

    with TestClient(app) as ws_client:
        with ws_client.websocket_connect(f"{path}?ticket={ticket}") as ws:
            assert ws.receive_json()["type"] == "history"

        # A ticket opens one socket only
        with (
            ws_client.websocket_connect(f"{path}?ticket={ticket}") as ws,
            pytest.raises(WebSocketDisconnect) as reused,
        ):
            ws.receive_json()
        assert reused.value.code == 4401

        # The access token is no longer accepted in the URL
        with (
            ws_client.websocket_connect(f"{path}?token={token}") as ws,
            pytest.raises(WebSocketDisconnect) as with_token,
        ):
            ws.receive_json()
        assert with_token.value.code == 4401


@pytest.mark.asyncio
async def test_discussion_ws_refuses_other_archives_and_suspended_users(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user(name="ws-ticket-suspended", nickname="Gone")
    course_id, archive_id = await _make_discussion_archive(
        session_maker, user.id, "suspended"
    )
    _, other_archive_id = await _make_discussion_archive(
        session_maker, user.id, "suspended-other"
    )
    token = _access_token(user.id)
    monkeypatch.setattr(
        "app.api.services.courses.presigned_get_url", lambda object_name: "url"
    )

    async def preview_ticket() -> str:
        response = await client.get(
            f"/courses/{course_id}/archives/{archive_id}/preview",
            headers={"Authorization": f"Bearer {token}"},
        )
        return response.json()["ws_ticket"]

    # A ticket for one archive does not open another archive's discussion
    ticket = await preview_ticket()
    with (
        TestClient(app) as ws_client,
        ws_client.websocket_connect(
            f"/courses/{course_id}/archives/{other_archive_id}/discussion/ws"
            f"?ticket={ticket}"
        ) as ws,
        pytest.raises(WebSocketDisconnect) as other,
    ):
        ws.receive_json()
    assert other.value.code == 4401

    # Suspended after the ticket was issued: refused although the token is unexpired
    ticket = await preview_ticket()
    async with session_maker() as session:
        stored = await session.get(User, user.id)
        stored.deleted_at = datetime.now(UTC)
        await session.commit()
    with (
        TestClient(app) as ws_client,
        ws_client.websocket_connect(
            f"/courses/{course_id}/archives/{archive_id}/discussion/ws?ticket={ticket}"
        ) as ws,
        pytest.raises(WebSocketDisconnect) as suspended,
    ):
        ws.receive_json()
    assert suspended.value.code == 4401


@pytest.mark.asyncio
async def test_discussion_ws_keeps_messages_posted_while_the_history_is_read(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user(name="ws-race", nickname="Race")
    course_id, archive_id = await _make_discussion_archive(
        session_maker, user.id, "race"
    )

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    async def history_then_new_message(archive_id, db, **_kwargs):
        # Someone's message is saved and broadcast right after the history was read
        await discussion_hub._deliver_local(
            archive_id, {"type": "message", "message": {"id": 1, "content": "late"}}
        )
        return []

    monkeypatch.setattr(
        "app.api.services.courses.get_ws_ticket_payload", fake_ws_payload
    )
    monkeypatch.setattr(
        "app.api.services.courses._fetch_archive_discussion_messages",
        history_then_new_message,
    )

    with (
        TestClient(app) as ws_client,
        ws_client.websocket_connect(
            f"/courses/{course_id}/archives/{archive_id}/discussion/ws"
        ) as ws,
    ):
        # Always answered with an error, so a lost message cannot hang the test
        ws.send_text(json.dumps({"type": "send", "content": "x" * 1000}))
        frames = []
        while not frames or frames[-1]["type"] != "error":
            frames.append(ws.receive_json())

    assert sorted(frame["type"] for frame in frames[:-1]) == ["history", "message"]
    message = next(frame for frame in frames if frame["type"] == "message")
    assert message["message"]["content"] == "late"


@pytest.mark.asyncio
async def test_discussion_ws_leaves_the_hub_when_the_history_fails(
    client, session_maker, make_user, monkeypatch
):
    user = await make_user(name="ws-history-fails", nickname="Fails")
    course_id, archive_id = await _make_discussion_archive(
        session_maker, user.id, "history-fails"
    )
    joined = []

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    async def failing_history(archive_id, db, **_kwargs):
        joined.append(len(discussion_hub._sockets.get(archive_id, ())))
        raise RuntimeError("db down")

    monkeypatch.setattr(
        "app.api.services.courses.get_ws_ticket_payload", fake_ws_payload
    )
    monkeypatch.setattr(
        "app.api.services.courses._fetch_archive_discussion_messages", failing_history
    )

    with (
        pytest.raises(RuntimeError, match="db down"),
        TestClient(app) as ws_client,
        ws_client.websocket_connect(
            f"/courses/{course_id}/archives/{archive_id}/discussion/ws"
        ) as ws,
    ):
        ws.receive_json()

    assert joined == [1]
    assert archive_id not in discussion_hub._sockets
