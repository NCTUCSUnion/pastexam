import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, update

from app import worker
from app.core.config import settings
from app.main import app
from app.models.models import (
    Archive,
    ArchiveType,
    Course,
    CourseSubscription,
    Notification,
    PushSubscription,
    PushType,
    ReviewItem,
    User,
    UserRoles,
)
from app.utils.auth import get_current_user
from app.utils.vapid import b64url_encode


@pytest.fixture
def sent(session_maker, monkeypatch):
    """Collects (ids of the devices, message) instead of sending."""
    monkeypatch.setattr(worker, "engine", session_maker.kw["bind"])
    result = SimpleNamespace(pushes=[], gone=[])

    async def send_push(devices, message):
        result.pushes.append(({device.id for device in devices}, message))
        return result.gone

    monkeypatch.setattr(worker, "send_push", send_push)
    return result


@pytest.fixture
def add_device(session_maker):
    async def _add_device(user, *muted: PushType) -> int:
        async with session_maker() as session:
            device = PushSubscription(
                user_id=user.id,
                endpoint=f"https://fcm.googleapis.com/{uuid.uuid4().hex}",
                p256dh="key",
                auth="auth",
                muted_types=[kind.value for kind in muted],
            )
            session.add(device)
            await session.commit()
            return device.id

    return _add_device


@pytest.fixture
async def announce(session_maker):
    """Creates announcements; nothing else is waiting to be pushed."""
    async with session_maker() as session:
        await session.execute(
            update(Notification)
            .where(Notification.pushed_at.is_(None))
            .values(pushed_at=datetime.now(UTC))
        )
        await session.commit()
    ids = []

    async def _announce(**values) -> int:
        async with session_maker() as session:
            notification = Notification(title="停機公告", body="Body", **values)
            session.add(notification)
            await session.commit()
            ids.append(notification.id)
            return notification.id

    yield _announce
    async with session_maker() as session:
        await session.execute(delete(Notification).where(Notification.id.in_(ids)))
        await session.commit()


@pytest.fixture
async def exam(session_maker, make_user):
    """A new exam, its uploader and a subscriber of its course."""
    uploader, subscriber = await make_user(), await make_user()
    async with session_maker() as session:
        course = Course(name=f"Push {uuid.uuid4().hex[:8]}", category="general")
        session.add(course)
        await session.flush()
        archive = Archive(
            name="期末考",
            academic_year=2026,
            archive_type=ArchiveType.FINAL,
            professor="王教授",
            object_name="archives/none.pdf",
            course_id=course.id,
            uploader_id=uploader.id,
        )
        session.add(archive)
        session.add_all(
            CourseSubscription(user_id=user.id, course_id=course.id)
            for user in (uploader, subscriber)
        )
        await session.commit()
    yield SimpleNamespace(
        id=archive.id, course=course, uploader=uploader, subscriber=subscriber
    )
    async with session_maker() as session:
        await session.execute(delete(Archive).where(Archive.id == archive.id))
        await session.execute(delete(Course).where(Course.id == course.id))
        await session.commit()


async def test_an_announcement_goes_to_every_device_that_wants_it_once(
    sent, add_device, announce, make_user
):
    first, second = await make_user(), await make_user()
    suspended = await make_user(deleted_at=datetime.now(UTC))
    wanted = {
        await add_device(first),
        await add_device(first, PushType.COURSE_EXAM),
        await add_device(second),
    }
    unwanted = {
        await add_device(second, PushType.ANNOUNCEMENT),
        await add_device(suspended),
    }
    announcement = await announce()

    await worker.push_announcements_task({})
    await worker.push_announcements_task({})

    ((devices, message),) = sent.pushes
    assert wanted <= devices
    assert not unwanted & devices
    assert message.title == "系統公告"
    assert message.body == "停機公告"
    assert message.tag == f"announcement-{announcement}"


async def test_a_scheduled_announcement_is_pushed_when_it_starts(
    sent, announce, session_maker
):
    now = datetime.now(UTC)
    scheduled = await announce(starts_at=now + timedelta(hours=1))
    await announce(is_active=False)
    await announce(ends_at=now - timedelta(hours=1))
    await announce(deleted_at=now)

    await worker.push_announcements_task({})
    assert sent.pushes == []

    async with session_maker() as session:
        await session.execute(
            update(Notification)
            .where(Notification.id == scheduled)
            .values(starts_at=now - timedelta(seconds=1))
        )
        await session.commit()
    await worker.push_announcements_task({})
    await worker.push_announcements_task({})

    assert [message.tag for _, message in sent.pushes] == [f"announcement-{scheduled}"]


async def test_publishing_again_pushes_and_editing_does_not(
    sent, announce, client, make_user, monkeypatch
):
    admin = await make_user(is_admin=True)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: UserRoles(user_id=admin.id, is_admin=True),
    )
    announcement = await announce()

    async def edit(**values) -> int:
        """Number of pushes after the edit."""
        path = f"/notifications/admin/notifications/{announcement}"
        assert (await client.put(path, json=values)).status_code == 200
        await worker.push_announcements_task({})
        return len(sent.pushes)

    await worker.push_announcements_task({})
    assert await edit(title="改過的標題") == 1
    assert await edit(is_active=False) == 1
    assert await edit(is_active=True) == 2


async def test_a_new_exam_goes_to_the_subscribers_but_not_its_uploader(
    sent, add_device, exam, make_user
):
    wanted = {await add_device(exam.subscriber), await add_device(exam.subscriber)}
    await add_device(exam.subscriber, PushType.COURSE_EXAM)
    await add_device(exam.uploader)
    await add_device(await make_user())

    await worker.push_exam_task({}, exam.id)

    ((devices, message),) = sent.pushes
    assert devices == wanted
    assert message.title == exam.course.name
    assert message.body == "新考古題：2026 王教授 期末考"
    assert message.url == f"/archive?course={exam.course.id}&archive={exam.id}"
    assert message.tag == f"course-{exam.course.id}"


async def test_an_exam_without_uploader_goes_to_all_subscribers(
    sent, add_device, exam, session_maker
):
    wanted = {await add_device(exam.subscriber), await add_device(exam.uploader)}
    async with session_maker() as session:
        await session.execute(
            update(Archive).where(Archive.id == exam.id).values(uploader_id=None)
        )
        await session.commit()

    await worker.push_exam_task({}, exam.id)

    assert sent.pushes[0][0] == wanted


async def test_a_deleted_exam_is_not_pushed(sent, exam, session_maker):
    async with session_maker() as session:
        await session.execute(
            update(Archive)
            .where(Archive.id == exam.id)
            .values(deleted_at=datetime.now(UTC))
        )
        await session.commit()

    await worker.push_exam_task({}, exam.id)

    assert sent.pushes == []


async def test_a_handled_report_is_told_to_its_reporter_only(
    sent, add_device, make_user, session_maker
):
    reporter, other = await make_user(), await make_user()
    wanted = {await add_device(reporter)}
    await add_device(reporter, PushType.REPORT_RESULT)
    await add_device(other)
    async with session_maker() as session:
        item = ReviewItem(type="site_issue", title="無法放大", reporter_id=reporter.id)
        own = ReviewItem(type="site_issue", title="No reporter")
        session.add_all([item, own])
        await session.commit()

    await worker.push_report_result_task({}, own.id)
    assert sent.pushes == []
    await worker.push_report_result_task({}, item.id)

    ((devices, message),) = sent.pushes
    assert devices == wanted
    assert (message.title, message.body) == ("回報已處理", "無法放大")
    async with session_maker() as session:
        await session.execute(
            delete(ReviewItem).where(ReviewItem.id.in_([item.id, own.id]))
        )
        await session.commit()


async def test_devices_that_are_gone_are_deleted(sent, add_device, exam, session_maker):
    gone, kept = await add_device(exam.subscriber), await add_device(exam.subscriber)
    sent.gone = [gone]

    await worker.push_exam_task({}, exam.id)

    async with session_maker() as session:
        assert await session.get(PushSubscription, gone) is None
        assert await session.get(PushSubscription, kept) is not None
        assert await session.get(User, exam.subscriber.id) is not None


async def test_enabling_push_does_not_send_older_announcements(
    sent, announce, monkeypatch
):
    assert not settings.push_enabled
    await announce()
    await worker.push_announcements_task({})
    sent.pushes.clear()

    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", b64url_encode(b"\x07" * 32))
    await worker.push_announcements_task({})

    assert sent.pushes == []
