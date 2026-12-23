"""Writes the operation log (操作紀錄).

- `log_change` adds the record to the transaction of the change itself, so that neither
  is saved without the other. Call it before the commit.
- `write_log` saves a record by itself and never raises, for things that change nothing
  (logins, downloads) and for failures, whose own transaction is rolled back.

Records must never hold passwords, tokens or the content of files.
"""

import asyncio
import logging
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, update
from sqlmodel import func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db import session as db_session
from app.models.models import (
    Course,
    LogAction,
    LogTarget,
    Notification,
    OperationLog,
    ReviewItem,
    ReviewItemType,
    User,
)
from app.utils.activity import TAIPEI
from app.utils.client_info import (
    MAX_USER_AGENT_LENGTH,
    describe_device,
    get_client_ip,
)

logger = logging.getLogger(__name__)

# A record that cannot be written in this time is given up, the action goes on
WRITE_TIMEOUT_SECONDS = 3
MAX_NAME_LENGTH = 300
MAX_VALUE_LENGTH = 1000

# Many and only of short-lived interest; everything else is kept
SHORT_LIVED_ACTIONS = (LogAction.LOGIN, LogAction.LOGOUT, LogAction.DOWNLOAD)
SHORT_LIVED_DAYS = 180
_DELETE_BATCH = 5000


class Target(NamedTuple):
    type: LogTarget
    # None for an exam that was not saved
    id: int | None
    name: str


def course_target(course: Course) -> Target:
    return Target(LogTarget.COURSE, course.id, course.name)


def user_target(user: User) -> Target:
    return Target(LogTarget.USER, user.id, user.name)


def notification_target(notification: Notification) -> Target:
    return Target(LogTarget.NOTIFICATION, notification.id, notification.title)


def archive_target(
    archive_id: int | None, course_name: str, academic_year: int, name: str
) -> Target:
    return Target(
        LogTarget.ARCHIVE, archive_id, f"{course_name} {academic_year} {name}"
    )


def clean_text(value: str) -> str:
    """Text from a client that is safe to store: no control characters, not endless."""
    return "".join(char for char in value if char.isprintable())[:MAX_NAME_LENGTH]


def _cut(value):
    return value[:MAX_VALUE_LENGTH] if isinstance(value, str) else value


def _plain(values: dict) -> dict:
    """As JSON, with every date in UTC so that equal dates also look equal."""
    return jsonable_encoder(
        {
            field: value.replace(tzinfo=value.tzinfo or UTC).astimezone(UTC)
            if isinstance(value, datetime)
            else value
            for field, value in values.items()
        }
    )


def list_changes(before: dict, after: dict) -> list[dict]:
    """The fields that differ, as [{field, old, new}]."""
    before, after = _plain(before), _plain(after)
    return [
        {"field": field, "old": _cut(before[field]), "new": _cut(after[field])}
        for field in before
        if before[field] != after[field]
    ]


def _record(
    request: Request | None,
    action: LogAction,
    *,
    user_id: int | None,
    user_name: str | None,
    target: Target | None,
    success: bool = True,
    file_count: int = 0,
    details: dict,
) -> OperationLog:
    user_agent = request.headers.get("user-agent", "") if request else ""
    return OperationLog(
        user_id=user_id,
        user_name=user_name,
        action=action.value,
        target_type=target.type.value if target else None,
        target_id=target.id if target else None,
        target_name=clean_text(target.name) if target else None,
        success=success,
        file_count=file_count,
        details=jsonable_encoder(details),
        ip=get_client_ip(request) if request else None,
        device=describe_device(user_agent),
        user_agent=clean_text(user_agent)[:MAX_USER_AGENT_LENGTH] or None,
    )


async def log_change(
    db: AsyncSession,
    request: Request | None,
    user_id: int,
    action: LogAction,
    target: Target,
    **details,
) -> None:
    """Record a change in the transaction that makes it."""
    # Usually in the session already, see get_active_user. If not, looking it up must
    # not send the change early.
    with db.no_autoflush:
        user = await db.get(User, user_id)
    db.add(
        _record(
            request,
            action,
            user_id=user_id,
            user_name=user.name if user else None,
            target=target,
            details=details,
        )
    )


async def write_log(
    request: Request | None,
    action: LogAction,
    *,
    user_id: int | None = None,
    target: Target | None = None,
    success: bool = True,
    file_count: int = 0,
    **details,
) -> int | None:
    """Save a record by itself; returns its id, or None when that did not work.

    Uses its own database connection, so give back the caller's (commit or rollback)
    first: requests that hold one while waiting for a second can block each other.
    """
    try:
        async with asyncio.timeout(WRITE_TIMEOUT_SECONDS):
            async with db_session.AsyncSessionLocal() as db:
                user_name = (
                    await db.scalar(select(User.name).where(User.id == user_id))
                    if user_id is not None
                    else None
                )
                record = _record(
                    request,
                    action,
                    user_id=user_id,
                    user_name=user_name,
                    target=target,
                    success=success,
                    file_count=file_count,
                    details=details,
                )
                db.add(record)
                await db.commit()
                return record.id
    except Exception:
        logger.exception("Could not write the operation log (%s)", action.value)
        return None


async def update_log_details(record_id: int, details: dict) -> None:
    """Replace the details of a record from `write_log`; never raises either."""
    try:
        async with asyncio.timeout(WRITE_TIMEOUT_SECONDS):
            async with db_session.AsyncSessionLocal() as db:
                await db.execute(
                    update(OperationLog)
                    .where(OperationLog.id == record_id)
                    .values(details=jsonable_encoder(details))
                )
                await db.commit()
    except Exception:
        logger.exception("Could not update the operation log")


def taipei_day_start(day: date) -> datetime:
    return datetime.combine(day, time(), TAIPEI)


async def count_downloaded_files(db: AsyncSession, day: date) -> dict[int, int]:
    """How many files each user downloaded on a Taiwan day."""
    rows = await db.execute(
        select(OperationLog.user_id, func.sum(OperationLog.file_count))
        .where(
            OperationLog.action == LogAction.DOWNLOAD.value,
            OperationLog.created_at >= taipei_day_start(day),
            OperationLog.created_at < taipei_day_start(day + timedelta(days=1)),
        )
        .group_by(OperationLog.user_id)
    )
    return dict(rows.all())


async def delete_old_logs(db: AsyncSession, now: datetime | None = None) -> int:
    """Delete the short-lived records that are too old, a batch at a time."""
    oldest = (now or datetime.now(UTC)) - timedelta(days=SHORT_LIVED_DAYS)
    expired = (
        select(OperationLog.id)
        .where(
            OperationLog.action.in_([action.value for action in SHORT_LIVED_ACTIONS]),
            OperationLog.created_at < oldest,
        )
        .limit(_DELETE_BATCH)
    )
    deleted = 0
    while True:
        result = await db.execute(
            delete(OperationLog)
            .where(OperationLog.id.in_(expired))
            .execution_options(synchronize_session=False)
        )
        await db.commit()
        deleted += result.rowcount
        if result.rowcount < _DELETE_BATCH:
            break
    # These name a user and how much that user downloaded, so they go as well
    await db.execute(
        delete(ReviewItem)
        .where(
            ReviewItem.type == ReviewItemType.DOWNLOADS.value,
            ReviewItem.created_at < oldest,
        )
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    return deleted
