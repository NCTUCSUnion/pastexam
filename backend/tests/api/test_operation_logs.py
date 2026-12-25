import json
import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select, update

from app.core.config import settings
from app.main import app
from app.models.models import (
    Archive,
    ArchiveAttachment,
    ArchiveType,
    Course,
    CourseCategory,
    LogAction,
    Notification,
    OperationLog,
    ReviewItem,
    User,
    UserRoles,
)
from app.utils import operation_log
from app.utils.auth import get_current_user
from app.utils.operation_log import count_downloaded_files, delete_old_logs
from app.utils.rate_limit import KEY_PREFIX
from app.utils.redis import get_redis

SAMPLE_PDF = b"%PDF-1.4 sample"
ARCHIVES = "app.api.services.archives"
ATTACHMENTS = "app.api.services.attachments"
CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
)


class FakeStorage:
    def put_object(self, **_kwargs):
        pass

    def remove_object(self, **_kwargs):
        pass


@pytest.fixture(autouse=True)
async def empty_log(session_maker):
    async def empty():
        async with session_maker() as session:
            await session.execute(delete(OperationLog))
            await session.commit()

    await empty()
    yield
    app.dependency_overrides.pop(get_current_user, None)
    await empty()


@pytest.fixture
def visitor(client):
    """A client with a known address (its own, so no limit is shared) and browser."""
    ip = f"203.0.113.{uuid.uuid4().int % 250 + 1}"
    client.headers.update(
        {
            "X-Real-IP": ip,
            # What a visitor can make up
            "X-Forwarded-For": f"8.8.8.8, {ip}",
            "User-Agent": CHROME,
        }
    )
    client.ip = ip
    return client


@pytest.fixture
def fake_files(monkeypatch):
    """Storage and scans that are fine with everything."""
    monkeypatch.setattr(settings, "CLAMAV_HOST", "clamav")
    for module in (ARCHIVES, ATTACHMENTS):
        monkeypatch.setattr(f"{module}.get_storage_client", FakeStorage)
        monkeypatch.setattr(f"{module}.is_infected", AsyncMock(return_value=False))
    monkeypatch.setattr(f"{ARCHIVES}.check_pdf", AsyncMock(return_value="safe"))
    monkeypatch.setattr(f"{ATTACHMENTS}.object_exists", lambda name: True)
    monkeypatch.setattr("app.api.services.courses.object_exists", lambda name: True)
    monkeypatch.setattr("app.utils.jobs.get_redis_pool", AsyncMock())


@pytest.fixture
async def site(session_maker, make_user):
    """An admin who is logged in, and a course with two exams."""
    admin = await make_user(is_admin=True)
    _log_in(admin, is_admin=True)
    async with session_maker() as session:
        course = Course(
            name=f"Logged {uuid.uuid4().hex[:8]}", category=CourseCategory.SENIOR
        )
        session.add(course)
        await session.flush()
        archives = [
            Archive(
                name=name,
                academic_year=2018,
                archive_type=ArchiveType.MIDTERM,
                professor="Prof",
                object_name=f"archives/{uuid.uuid4()}.pdf",
                uploader_id=admin.id,
                course_id=course.id,
            )
            for name in ("midterm", "final")
        ]
        session.add_all(archives)
        await session.commit()
    yield SimpleNamespace(
        admin=admin,
        course=course,
        archives=archives,
        path=f"/courses/{course.id}/archives",
    )
    async with session_maker() as session:
        courses = select(Course.id).where(Course.name.like(f"{course.name}%"))
        exams = select(Archive.id).where(Archive.course_id.in_(courses))
        await session.execute(
            delete(ArchiveAttachment).where(
                ArchiveAttachment.archive_id.in_(exams)
                | (ArchiveAttachment.uploader_id == admin.id)
            )
        )
        await session.execute(delete(Archive).where(Archive.course_id.in_(courses)))
        await session.execute(delete(Course).where(Course.name.like(f"{course.name}%")))
        await session.commit()


def _log_in(user, *, is_admin=False):
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=user.id, is_admin=is_admin
    )


async def _records(session_maker) -> list[OperationLog]:
    async with session_maker() as session:
        rows = await session.execute(select(OperationLog).order_by(OperationLog.id))
        return rows.scalars().all()


async def _only_record(session_maker) -> OperationLog:
    [record] = await _records(session_maker)
    return record


def _password_login(client, name, password):
    return client.post("/auth/login", data={"username": name, "password": password})


def _upload(client, course_name, ids=(), content=SAMPLE_PDF):
    return client.post(
        "/archives/upload",
        files={"file": ("我的考卷.pdf", content, "application/pdf")},
        data={
            "subject": course_name,
            "category": "senior",
            "professor": "Prof",
            "archive_type": "final",
            "has_answers": "false",
            "filename": "final",
            "academic_year": 2024,
            "attachment_ids": json.dumps(list(ids)),
        },
    )


def _attach(client, name, **data):
    return client.post("/attachments", files={"file": (name, b"data")}, data=data)


async def test_login_and_logout_are_recorded(visitor, session_maker, make_user):
    user = await make_user()

    login = await _password_login(visitor, user.name, user.password)
    token = login.json()["access_token"]
    for _ in range(2):  # a token that was logged out already adds nothing
        await visitor.post("/auth/logout", headers={"Authorization": f"Bearer {token}"})

    records = await _records(session_maker)
    assert [record.action for record in records] == ["login", "logout"]
    for record in records:
        assert (record.user_id, record.user_name) == (user.id, user.name)
        assert record.success
        # Not the first address of X-Forwarded-For, which the visitor can choose
        assert record.ip == visitor.ip
        assert record.device == "Chrome，Windows"
        assert record.user_agent == CHROME
        assert token not in json.dumps(record.details)
    assert records[0].details == {"provider": "local"}


async def test_failed_logins_say_why_and_never_what_was_typed(
    visitor, session_maker, make_user, monkeypatch
):
    monkeypatch.setattr(settings, "LOGIN_FAILURE_LIMIT", 1)
    user = await make_user()
    suspended = await make_user(deleted_at=datetime.now(UTC))
    oauth_user = await make_user(is_local=False, password_hash=None)
    typed = f"MySecret{uuid.uuid4().hex[:8]}"

    for name in (user.name, user.name, suspended.name, oauth_user.name, typed):
        await _password_login(visitor, name, "guessed-password")

    records = await _records(session_maker)
    assert [(record.user_name, record.details["reason"]) for record in records] == [
        (user.name, "wrong_password"),
        (user.name, "too_many_attempts"),
        (suspended.name, "suspended"),
        (oauth_user.name, "no_password"),
        (None, "unknown_account"),
    ]
    assert not any(record.success for record in records)
    stored = json.dumps([record.model_dump(mode="json") for record in records])
    assert typed not in stored
    assert "guessed-password" not in stored


async def test_failed_logins_from_one_address_are_not_recorded_without_end(
    visitor, session_maker, monkeypatch
):
    monkeypatch.setattr("app.api.services.auth.FAILED_LOGIN_LOGS_PER_HOUR", 2)
    key = f"{KEY_PREFIX}login-log:{visitor.ip}"
    await get_redis().delete(key)
    try:
        for _ in range(3):
            await _password_login(visitor, uuid.uuid4().hex, "x")
        assert len(await _records(session_maker)) == 2
    finally:
        await get_redis().delete(key)


async def test_oauth_logins_are_recorded_with_their_provider(
    visitor, session_maker, make_user, monkeypatch
):
    sub = f"sub-{uuid.uuid4().hex[:8]}"
    user = await make_user(
        is_local=False, password_hash=None, oauth_provider="nycu", oauth_sub=sub
    )
    info = {"provider": "nycu", "sub": sub, "email": user.email, "name": user.name}
    monkeypatch.setattr(
        "app.api.services.auth.oauth_callback", AsyncMock(return_value=info)
    )

    async def callback():
        answer = await visitor.get("/auth/nycu/callback?code=provider-code&state=s")
        return parse_qs(urlparse(answer.headers["location"]).query)

    [code] = (await callback())["code"]
    # Only trading the code for a token is a login
    assert await _records(session_maker) == []
    await visitor.post("/auth/oauth/exchange", json={"code": code})
    record = await _only_record(session_maker)
    assert (record.action, record.success, record.user_id) == ("login", True, user.id)
    assert record.details == {"provider": "nycu"}

    await visitor.post("/auth/oauth/exchange", json={"code": code})
    async with session_maker() as session:
        await session.execute(
            update(User).where(User.id == user.id).values(deleted_at=datetime.now(UTC))
        )
        await session.commit()
    assert await callback() == {"error": ["suspended"]}
    monkeypatch.setattr(
        "app.api.services.auth.oauth_callback",
        AsyncMock(side_effect=HTTPException(502, "NYCU said provider-code")),
    )
    assert await callback() == {"error": ["provider"]}

    records = (await _records(session_maker))[1:]
    assert [(r.details["reason"], r.user_id) for r in records] == [
        ("code", None),
        ("suspended", user.id),
        ("provider", None),
    ]
    assert not any(record.success for record in records)
    stored = json.dumps([record.model_dump(mode="json") for record in records])
    assert code not in stored
    assert "provider-code" not in stored


async def test_downloads_are_recorded_and_counted_by_file(
    visitor, session_maker, make_user, site, fake_files
):
    first, second = site.archives
    user = await make_user()
    _log_in(user)

    await visitor.get(f"{site.path}/{first.id}/download")
    for ids in ([first.id, second.id], [second.id], [0]):
        await visitor.post(f"{site.path}/download-links", json={"archive_ids": ids})
    # Looking at an exam or a list is not recorded
    await visitor.get(f"{site.path}/{first.id}/preview")
    await visitor.get(site.path)

    records = await _records(session_maker)
    assert {record.action for record in records} == {"download"}
    assert [
        (record.target_type, record.target_id, record.target_name, record.file_count)
        for record in records
    ] == [
        ("archive", first.id, f"{site.course.name} 2018 midterm", 1),
        ("course", site.course.id, site.course.name, 2),
        ("archive", second.id, f"{site.course.name} 2018 final", 1),
    ]
    assert sorted(records[1].details["archives"]) == ["2018 final", "2018 midterm"]

    today = datetime.now(operation_log.TAIPEI).date()
    async with session_maker() as session:
        assert await count_downloaded_files(session, today) == {user.id: 4}
        yesterday = today - timedelta(days=1)
        assert await count_downloaded_files(session, yesterday) == {}


async def test_a_download_works_when_the_log_cannot_be_written(
    visitor, session_maker, site, fake_files, monkeypatch, caplog
):
    class Broken:
        async def __aenter__(self):
            raise RuntimeError("no connection left")

        async def __aexit__(self, *_error):
            pass

    monkeypatch.setattr(operation_log.db_session, "AsyncSessionLocal", Broken)
    archive = site.archives[0]

    # The endpoint's own session comes from the original factory
    from app.db.session import get_session

    async def session():
        async with session_maker() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_session, session)
    response = await visitor.get(f"{site.path}/{archive.id}/download")

    assert response.status_code == 200
    assert response.json()["url"]
    assert "Could not write the operation log" in caplog.text
    assert await _records(session_maker) == []


async def test_a_change_is_not_saved_without_its_record(
    visitor, session_maker, site, monkeypatch
):
    monkeypatch.setattr(
        "app.api.services.courses.log_change", AsyncMock(side_effect=RuntimeError)
    )
    with pytest.raises(RuntimeError):
        await visitor.put(
            f"/courses/admin/courses/{site.course.id}", json={"name": "Renamed"}
        )
    async with session_maker() as session:
        assert (await session.get(Course, site.course.id)).name == site.course.name


async def test_an_upload_lists_every_file(visitor, session_maker, site, fake_files):
    new_course = f"{site.course.name} new"
    attachment = (await _attach(visitor, "sample.c")).json()
    response = await _upload(visitor, new_course, [attachment["id"]])
    assert response.status_code == 200

    created, uploaded = await _records(session_maker)
    assert (created.action, created.target_name) == ("create_course", new_course)
    assert uploaded.action == "upload_archive"
    assert uploaded.target_id == response.json()["archive"]["id"]
    assert uploaded.target_name == f"{new_course} 2024 final"
    assert uploaded.details == {
        "files": [
            {
                "name": "我的考卷.pdf",
                "size": len(SAMPLE_PDF),
                "attachment": False,
                "result": "passed",
            },
            {"name": "sample.c", "size": 4, "attachment": True, "result": "passed"},
        ]
    }


@pytest.mark.parametrize(
    ("change", "reason", "result"),
    [
        ({"check_pdf": "unreadable"}, "File is not a valid PDF", "failed"),
        ({"check_pdf": "unsafe"}, "PDF contains scripts or attachments", "failed"),
        ({"is_infected": True}, "File contains malware", "failed"),
        ({"get_storage_client": RuntimeError()}, "Failed to upload file", "passed"),
    ],
)
async def test_a_failed_upload_says_why(
    visitor, session_maker, site, fake_files, monkeypatch, change, reason, result
):
    attachment = (await _attach(visitor, "sample.c")).json()
    [(name, answer)] = change.items()
    if isinstance(answer, Exception):

        def fail():
            raise answer

        monkeypatch.setattr(f"{ARCHIVES}.{name}", fail)
    else:
        monkeypatch.setattr(f"{ARCHIVES}.{name}", AsyncMock(return_value=answer))

    response = await _upload(visitor, site.course.name, [attachment["id"]])
    assert response.status_code >= 400

    record = await _only_record(session_maker)
    assert (record.action, record.success) == ("upload_archive", False)
    assert record.user_name == site.admin.name
    assert (record.target_id, record.target_name) == (
        None,
        f"{site.course.name} 2024 final",
    )
    assert record.details["reason"] == reason
    assert [file["result"] for file in record.details["files"]] == [result, "passed"]
    assert "sample" not in record.details["reason"]


async def test_refused_attachments_of_one_upload_share_a_record(
    visitor, session_maker, site, fake_files, monkeypatch
):
    infected = AsyncMock(side_effect=lambda content: content == b"virus")
    monkeypatch.setattr(f"{ATTACHMENTS}.is_infected", infected)
    context = {"upload_key": uuid.uuid4().hex, "archive_name": "線性代數 2025 midterm"}

    for name, content in (("a.c", b"x"), ("b.txt", b"virus"), ("c.c", b"y")):
        await visitor.post(
            "/attachments", files={"file": (name, content)}, data=context
        )

    record = await _only_record(session_maker)
    assert (record.action, record.success) == ("upload_archive", False)
    assert (record.target_id, record.target_name) == (None, "線性代數 2025 midterm")
    assert record.details["reason"] == "File contains malware"
    assert [(f["name"], f["result"]) for f in record.details["files"]] == [
        ("a.c", "passed"),
        ("b.txt", "failed"),
        ("c.c", "passed"),
    ]
    assert "virus" not in json.dumps(record.details)


async def test_a_refused_attachment_while_editing_names_the_exam(
    visitor, session_maker, site, fake_files
):
    archive = site.archives[0]
    response = await _attach(visitor, "run.exe", archive_id=archive.id)
    assert response.status_code == 400

    record = await _only_record(session_maker)
    assert (record.action, record.target_id) == ("update_archive", archive.id)
    assert record.target_name == f"{site.course.name} 2018 midterm"
    assert record.details["reason"] == "Attachment type is not allowed"


async def test_an_upload_over_the_limit_is_recorded_once(
    visitor, session_maker, make_user, fake_files, monkeypatch
):
    monkeypatch.setattr(settings, "ATTACHMENT_LIMIT_PER_HOUR", 0)
    monkeypatch.setattr(settings, "UPLOAD_LIMIT_PER_HOUR", 0)
    _log_in(await make_user())
    for _ in range(2):
        assert (await _upload(visitor, "Course")).status_code == 429
        assert (await _attach(visitor, "a.c")).status_code == 429
    assert len(await _records(session_maker)) == 2


async def test_editing_and_deleting_an_exam(visitor, session_maker, site, fake_files):
    archive = site.archives[0]
    attachment = (await _attach(visitor, "data.csv")).json()
    changes = {
        "academic_year": 2017,
        "archive_type": "final",
        "has_answers": "true",
        "name": "midterm",
        "attachment_ids": json.dumps([attachment["id"]]),
        "target_course_name": f"{site.course.name} moved",
        "target_course_category": "junior",
    }
    response = await visitor.patch(f"{site.path}/{archive.id}", data=changes)
    assert response.status_code == 200
    moved_to = response.json()["course"]
    path = f"/courses/{moved_to['id']}/archives/{archive.id}"
    # Saving the same again changes nothing
    await visitor.patch(path, data={"academic_year": 2017})
    await visitor.delete(path)

    created, updated, deleted = await _records(session_maker)
    assert (created.action, created.target_id) == ("create_course", moved_to["id"])
    assert updated.action == "update_archive"
    assert updated.target_name == f"{moved_to['name']} 2017 midterm"
    assert updated.details["changes"] == [
        {"field": "course", "old": site.course.name, "new": moved_to["name"]},
        {"field": "category", "old": "senior", "new": "junior"},
        {"field": "academic_year", "old": 2018, "new": 2017},
        {"field": "archive_type", "old": "midterm", "new": "final"},
        {"field": "has_answers", "old": False, "new": True},
        {"field": "attachments", "old": "", "new": "data.csv"},
    ]
    assert (deleted.action, deleted.target_id) == ("delete_archive", archive.id)


async def test_course_changes(visitor, session_maker, site):
    name = f"{site.course.name} x"
    course_id = (
        await visitor.post(
            "/courses/admin/courses", json={"name": name, "category": "senior"}
        )
    ).json()["id"]
    path = f"/courses/admin/courses/{course_id}"
    await visitor.put(path, json={"name": name, "category": "junior"})
    await visitor.delete(path)
    await visitor.delete(f"/courses/admin/courses/{site.course.id}")

    created, updated, deleted, deleted_with_exams = await _records(session_maker)
    assert created.details == {"category": "senior"}
    assert updated.details == {
        "changes": [{"field": "category", "old": "senior", "new": "junior"}]
    }
    assert deleted.details == {"archives": []}
    assert sorted(deleted_with_exams.details["archives"]) == [
        "2018 final",
        "2018 midterm",
    ]


async def test_user_changes_never_hold_a_password(visitor, session_maker, site):
    name = f"new-{uuid.uuid4().hex[:8]}"
    data = {"name": name, "email": f"{name}@example.com", "password": "First-Secret1"}
    user_id = (await visitor.post("/users/admin/users", json=data)).json()["id"]
    path = f"/users/admin/users/{user_id}"
    await visitor.put(path, json={"is_admin": True, "password": "Second-Secret2"})
    await visitor.delete(path)
    await visitor.post(f"{path}/restore")

    records = await _records(session_maker)
    async with session_maker() as session:
        password_hash = (await session.get(User, user_id)).password_hash
        await session.execute(delete(User).where(User.id == user_id))
        await session.commit()
    assert [record.action for record in records] == [
        "create_user",
        "update_user",
        "suspend_user",
        "restore_user",
    ]
    assert {record.target_id for record in records} == {user_id}
    assert records[1].details["changes"] == [
        {"field": "is_admin", "old": False, "new": True},
        {"field": "password"},
    ]
    stored = json.dumps([record.model_dump(mode="json") for record in records])
    for secret in ("First-Secret1", "Second-Secret2", password_hash):
        assert secret not in stored


async def test_changing_the_own_nickname(visitor, session_maker, make_user):
    user = await make_user(nickname="old")
    _log_in(user)
    for _ in range(2):
        await visitor.patch("/users/me/nickname", json={"nickname": "new"})
    record = await _only_record(session_maker)
    assert (record.user_id, record.target_id) == (user.id, user.id)
    assert record.details["changes"] == [
        {"field": "nickname", "old": "old", "new": "new"}
    ]


async def test_announcement_changes(visitor, session_maker, site):
    path = "/notifications/admin/notifications"
    data = {"title": "期末考", "body": "請上傳", "starts_at": "2026-01-01T08:00:00+08:00"}
    created = (await visitor.post(path, json=data)).json()
    path = f"{path}/{created['id']}"
    # The same time written differently is no change
    same = {"starts_at": "2026-01-01T00:00:00Z", "title": "期末考"}
    await visitor.put(path, json=same)
    await visitor.put(path, json={**same, "body": "請踴躍上傳", "is_active": False})
    await visitor.delete(path)

    records = await _records(session_maker)
    async with session_maker() as session:
        await session.execute(
            delete(Notification).where(Notification.id == created["id"])
        )
        await session.commit()
    assert [record.action for record in records] == [
        "create_notification",
        "update_notification",
        "delete_notification",
    ]
    assert {record.target_name for record in records} == {"期末考"}
    assert records[1].details["changes"] == [
        {"field": "body", "old": "請上傳", "new": "請踴躍上傳"},
        {"field": "is_active", "old": True, "new": False},
    ]


# The list


async def _add(session_maker, **values) -> OperationLog:
    async with session_maker() as session:
        record = OperationLog(**{"action": "login", **values})
        session.add(record)
        await session.commit()
        return record


async def test_only_admins_can_read_the_log(client, make_user):
    assert (await client.get("/operation-logs")).status_code in (401, 403)
    _log_in(await make_user())
    assert (await client.get("/operation-logs")).status_code == 403


async def test_filters_and_pages(client, session_maker, site):
    now = datetime.now(UTC)
    exam, _ = site.archives
    about_exam = {"target_type": "archive", "target_id": exam.id}
    rows = [
        {"action": "download", "target_name": "作業系統 2024 final", "user_name": "ann"},
        {"action": "download", "target_name": "100%_done", "user_name": "bob"},
        {"action": "login", "success": False, "user_id": site.admin.id},
        {"action": "update_archive", "target_name": "x", **about_exam},
        {"action": "login", "created_at": now - timedelta(days=20)},
    ]
    ids = [
        (
            await _add(
                session_maker, **{"created_at": now - timedelta(seconds=index), **row}
            )
        ).id
        for index, row in enumerate(rows)
    ]

    async def listed(**params):
        page = (await client.get("/operation-logs", params=params)).json()
        return [item["id"] for item in page["items"]], page["total"]

    # Newest first, and only the last seven days unless asked for more
    assert await listed() == (ids[:4], 4)
    assert await listed(days=30) == (ids, 5)
    assert await listed(page=2, page_size=3) == (ids[3:4], 4)
    assert await listed(target="系統") == (ids[:1], 1)
    assert await listed(target="%_") == (ids[1:2], 1)
    assert await listed(user="ANN") == (ids[:1], 1)
    assert await listed(user_id=site.admin.id) == (ids[2:3], 1)
    assert await listed(**about_exam) == (ids[3:4], 1)
    assert await listed(action="download", user="bob") == (ids[1:2], 1)
    assert await listed(success="false") == (ids[2:3], 1)
    for wrong in ({"action": "nothing"}, {"page_size": 101}, {"start": "yesterday"}):
        response = await client.get("/operation-logs", params=wrong)
        assert response.status_code == 422


async def test_search_ignores_the_width_of_characters(client, session_maker, site):
    # Course names are stored half-width, announcement titles as they were typed
    rows = [
        {"target_name": "微積分(一) 2024 final", "user_name": "ann2"},
        {"target_name": "期中考公告（二）ＡＢＣ", "user_name": "王（助教）"},
    ]
    ids = [(await _add(session_maker, action="login", **row)).id for row in rows]

    async def listed(**params):
        page = (await client.get("/operation-logs", params=params)).json()
        return [item["id"] for item in page["items"]]

    for text in ("微積分（一）", "微積分(一)", "２０２４\u3000Ｆｉｎａｌ"):
        assert await listed(target=text) == ids[:1], text
    for text in ("公告（二）", "公告(二)abc"):
        assert await listed(target=text) == ids[1:], text
    assert await listed(user="ａｎｎ２") == ids[:1]
    assert await listed(user="王(助教)") == ids[1:]
    # Still a character to look for, not a wildcard
    assert await listed(target="％") == []


async def test_days_are_taiwan_days(client, session_maker, site):
    # 23:59 and 00:00 in Taiwan
    late = await _add(session_maker, created_at=datetime(2026, 3, 1, 15, 59, tzinfo=UTC))
    early = await _add(session_maker, created_at=datetime(2026, 3, 1, 16, tzinfo=UTC))

    async def listed(start, end):
        params = {"start": start, "end": end}
        page = (await client.get("/operation-logs", params=params)).json()
        return [item["id"] for item in page["items"]]

    assert await listed("2026-03-01", "2026-03-01") == [late.id]
    assert await listed("2026-03-02", "2026-03-02") == [early.id]
    assert await listed("2026-03-01", "2026-03-02") == [early.id, late.id]


async def test_the_list_tells_what_still_exists(client, session_maker, site):
    exam, deleted_exam = site.archives
    async with session_maker() as session:
        (await session.get(Archive, deleted_exam.id)).deleted_at = datetime.now(UTC)
        await session.commit()
    for target_type, target_id in (
        ("archive", exam.id),
        ("archive", deleted_exam.id),
        ("course", site.course.id),
        ("user", site.admin.id),
        ("notification", 0),
        ("archive", None),
    ):
        await _add(
            session_maker,
            target_type=target_type,
            target_id=target_id,
            target_name="old name",
            user_id=site.admin.id if target_type == "course" else -1,
            user_name="was here",
        )

    items = (await client.get("/operation-logs")).json()["items"][::-1]
    assert [item["target_now"] for item in items] == [
        {"name": "midterm", "course_id": site.course.id},
        None,
        {"name": site.course.name, "course_id": None},
        {"name": site.admin.name, "course_id": None},
        None,
        None,
    ]
    # The names of the time stay, also of users who are gone
    assert {item["user_name"] for item in items} == {"was here"}
    assert [item["user_now"] for item in items if item["user_now"]] == [site.admin.name]
    assert "user_agent" not in items[0]


async def test_only_old_logins_and_downloads_are_deleted(session_maker, monkeypatch):
    monkeypatch.setattr(operation_log, "_DELETE_BATCH", 2)
    old = datetime.now(UTC) - timedelta(days=181)
    recent = datetime.now(UTC) - timedelta(days=179)
    for action in LogAction:
        for created_at in (old, recent):
            await _add(session_maker, action=action.value, created_at=created_at)

    async with session_maker() as session:
        assert await delete_old_logs(session) == 3

    left = [r.action for r in await _records(session_maker) if r.created_at < recent]
    assert sorted(left) == sorted(
        {action.value for action in LogAction} - {"login", "logout", "download"}
    )


async def test_old_download_alerts_are_deleted_too(session_maker):
    title = f"alert {uuid.uuid4().hex[:8]}"
    async with session_maker() as session:
        for item_type, days in (("downloads", 181), ("downloads", 179), ("other", 181)):
            session.add(
                ReviewItem(
                    type=item_type,
                    title=title,
                    created_at=datetime.now(UTC) - timedelta(days=days),
                )
            )
        await session.commit()
        await delete_old_logs(session)
        mine = ReviewItem.title == title
        rows = await session.execute(select(ReviewItem.type).where(mine))
        assert sorted(rows.scalars()) == ["downloads", "other"]
        await session.execute(delete(ReviewItem).where(mine))
        await session.commit()


def test_day_bounds():
    start = operation_log.taipei_day_start(date(2026, 12, 24))
    assert start.astimezone(UTC) == datetime(2026, 12, 23, 16, tzinfo=UTC)
