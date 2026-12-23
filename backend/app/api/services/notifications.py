from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import and_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.session import get_session
from app.models.models import (
    LogAction,
    Notification,
    NotificationCreate,
    NotificationRead,
    NotificationUpdate,
    UserRoles,
)
from app.utils.auth import require_admin
from app.utils.operation_log import list_changes, log_change, notification_target
from app.utils.push import queue_push

router = APIRouter()


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _check_time_window(starts_at: datetime | None, ends_at: datetime | None) -> None:
    if starts_at and ends_at and _as_utc(ends_at) < _as_utc(starts_at):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="ends_at must not be before starts_at",
        )


def shown_now():
    """The condition for a notification users see right now."""
    now = datetime.now(UTC)
    return and_(
        Notification.deleted_at.is_(None),
        Notification.is_active.is_(True),
        Notification.starts_at.is_(None) | (Notification.starts_at <= now),
        Notification.ends_at.is_(None) | (Notification.ends_at >= now),
    )


# Both paths serve the same list of notifications shown right now
@router.get("/active", response_model=list[NotificationRead])
@router.get("", response_model=list[NotificationRead])
async def list_public_notifications(
    db: AsyncSession = Depends(get_session),
):
    query = (
        select(Notification).where(shown_now()).order_by(Notification.updated_at.desc())
    )
    result = await db.execute(query)
    notifications = result.scalars().all()
    return [
        NotificationRead.model_validate(notification) for notification in notifications
    ]


@router.get("/admin/notifications", response_model=list[NotificationRead])
async def list_admin_notifications(
    db: AsyncSession = Depends(get_session),
    current_user: UserRoles = Depends(require_admin),
):
    query = (
        select(Notification)
        .where(Notification.deleted_at.is_(None))
        .order_by(Notification.updated_at.desc())
    )
    result = await db.execute(query)
    notifications = result.scalars().all()
    return [
        NotificationRead.model_validate(notification) for notification in notifications
    ]


@router.post(
    "/admin/notifications",
    response_model=NotificationRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_notification(
    notification_data: NotificationCreate,
    request: Request = None,
    db: AsyncSession = Depends(get_session),
    current_user: UserRoles = Depends(require_admin),
):
    _check_time_window(notification_data.starts_at, notification_data.ends_at)
    notification = Notification(**notification_data.model_dump())
    now = datetime.now(UTC)
    notification.created_at = now
    notification.updated_at = now

    db.add(notification)
    await db.flush()
    await log_change(
        db,
        request,
        current_user.user_id,
        LogAction.CREATE_NOTIFICATION,
        notification_target(notification),
    )
    await db.commit()
    await db.refresh(notification)
    await queue_push("push_announcements_task")
    return NotificationRead.model_validate(notification)


@router.put("/admin/notifications/{notification_id}", response_model=NotificationRead)
async def update_notification(
    notification_id: int,
    notification_data: NotificationUpdate,
    request: Request = None,
    db: AsyncSession = Depends(get_session),
    current_user: UserRoles = Depends(require_admin),
):
    result = await db.execute(
        select(Notification, shown_now()).where(
            Notification.id == notification_id, Notification.deleted_at.is_(None)
        )
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found"
        )
    notification, was_shown = row

    update_data = notification_data.model_dump(exclude_unset=True)
    _check_time_window(
        update_data.get("starts_at", notification.starts_at),
        update_data.get("ends_at", notification.ends_at),
    )
    before = {field: getattr(notification, field) for field in update_data}
    for field, value in update_data.items():
        setattr(notification, field, value)

    notification.updated_at = datetime.now(UTC)
    if not was_shown:
        # Publishing it again is news; editing it while users see it is not
        notification.pushed_at = None
    if changes := list_changes(before, update_data):
        await log_change(
            db,
            request,
            current_user.user_id,
            LogAction.UPDATE_NOTIFICATION,
            notification_target(notification),
            changes=changes,
        )

    db.add(notification)
    await db.commit()
    await db.refresh(notification)
    await queue_push("push_announcements_task")
    return NotificationRead.model_validate(notification)


@router.delete(
    "/admin/notifications/{notification_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_notification(
    notification_id: int,
    request: Request = None,
    db: AsyncSession = Depends(get_session),
    current_user: UserRoles = Depends(require_admin),
):
    result = await db.execute(
        select(Notification).where(
            Notification.id == notification_id, Notification.deleted_at.is_(None)
        )
    )
    notification = result.scalar_one_or_none()
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found"
        )

    now = datetime.now(UTC)
    notification.deleted_at = now
    notification.updated_at = now
    await log_change(
        db,
        request,
        current_user.user_id,
        LogAction.DELETE_NOTIFICATION,
        notification_target(notification),
    )
    await db.commit()
