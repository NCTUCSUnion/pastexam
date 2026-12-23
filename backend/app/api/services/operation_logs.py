from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlmodel import func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.session import get_session
from app.models.models import (
    Archive,
    Course,
    LogAction,
    LogTarget,
    LogTargetNow,
    Notification,
    OperationLog,
    OperationLogPage,
    OperationLogRead,
    User,
    UserRoles,
)
from app.utils.activity import TAIPEI
from app.utils.auth import require_admin
from app.utils.operation_log import taipei_day_start

router = APIRouter()

DEFAULT_DAYS = 7


def _contains(column, value: str):
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(f"%{escaped}%", escape="\\")


async def _find_targets(
    db: AsyncSession, records: list[OperationLog]
) -> dict[tuple[str, int], LogTargetNow]:
    """The things these records are about that still exist."""
    ids: dict[str, set[int]] = {}
    for record in records:
        if record.target_type and record.target_id is not None:
            ids.setdefault(record.target_type, set()).add(record.target_id)

    queries = {
        LogTarget.ARCHIVE: select(Archive.id, Archive.name, Archive.course_id).where(
            Archive.deleted_at.is_(None)
        ),
        LogTarget.COURSE: select(Course.id, Course.name).where(
            Course.deleted_at.is_(None)
        ),
        # Suspended users can still be found in the user list
        LogTarget.USER: select(User.id, User.name),
        LogTarget.NOTIFICATION: select(Notification.id, Notification.title).where(
            Notification.deleted_at.is_(None)
        ),
    }
    found = {}
    for kind, query in queries.items():
        if kind.value not in ids:
            continue
        id_column = query.selected_columns[0]
        rows = await db.execute(query.where(id_column.in_(ids[kind.value])))
        for target_id, name, *course_id in rows:
            found[kind.value, target_id] = LogTargetNow(
                name=name, course_id=course_id[0] if course_id else None
            )
    return found


@router.get("", response_model=OperationLogPage)
async def list_operation_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    target: str | None = Query(None, max_length=300),
    user: str | None = Query(None, max_length=100),
    target_type: LogTarget | None = None,
    target_id: int | None = None,
    user_id: int | None = None,
    action: LogAction | None = None,
    success: bool | None = None,
    days: int = Query(DEFAULT_DAYS, ge=1, le=366),
    start: date | None = None,
    end: date | None = None,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    List the operation log, newest first (admin only). The last `days` Taiwan days
    including today, or those from `start` to `end`. `target` and `user` search the
    names; `target_type` with `target_id`, and `user_id`, ask for exactly one.
    """
    filters = []
    if start is None and end is None:
        start = datetime.now(UTC).astimezone(TAIPEI).date() - timedelta(days=days - 1)
    if start is not None:
        filters.append(OperationLog.created_at >= taipei_day_start(start))
    if end is not None:
        filters.append(
            OperationLog.created_at < taipei_day_start(end) + timedelta(days=1)
        )
    if target and target.strip():
        filters.append(_contains(OperationLog.target_name, target.strip()))
    if user and user.strip():
        filters.append(_contains(OperationLog.user_name, user.strip()))
    if target_type is not None and target_id is not None:
        filters += [
            OperationLog.target_type == target_type.value,
            OperationLog.target_id == target_id,
        ]
    if user_id is not None:
        filters.append(OperationLog.user_id == user_id)
    if action is not None:
        filters.append(OperationLog.action == action.value)
    if success is not None:
        filters.append(OperationLog.success == success)

    total = await db.scalar(
        select(func.count()).select_from(OperationLog).where(*filters)
    )
    records = (
        (
            await db.execute(
                select(OperationLog)
                .where(*filters)
                .order_by(OperationLog.created_at.desc(), OperationLog.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )

    targets = await _find_targets(db, records)
    user_ids = {record.user_id for record in records if record.user_id is not None}
    users = dict(
        (
            await db.execute(select(User.id, User.name).where(User.id.in_(user_ids)))
        ).all()
    )
    return OperationLogPage(
        items=[
            OperationLogRead.model_validate(record).model_copy(
                update={
                    "user_now": users.get(record.user_id),
                    "target_now": targets.get((record.target_type, record.target_id)),
                }
            )
            for record in records
        ],
        total=total,
        page=page,
        page_size=page_size,
    )
