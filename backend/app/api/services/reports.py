"""What users report and what the site itself notices, for admins to look at"""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import aliased
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.services.courses import ARCHIVE_TYPE_LABELS
from app.core.config import settings
from app.db.session import get_session
from app.models.models import (
    Archive,
    Course,
    MissingArchiveReport,
    ReportCreate,
    ReportRead,
    ReviewItem,
    ReviewItemPage,
    ReviewItemRead,
    ReviewItemResult,
    ReviewItemType,
    User,
    UserRoles,
    WrongArchiveReport,
)
from app.utils.auth import get_current_user, require_admin
from app.utils.push import queue_push
from app.utils.rate_limit import hit

router = APIRouter()

# Handled reports older than this are no longer shown to their reporter
SHOWN_AFTER_HANDLING = timedelta(days=180)
MAX_USER_AGENT_LENGTH = 300


def _archive_title(course_name: str, archive: Archive) -> str:
    label = ARCHIVE_TYPE_LABELS[archive.archive_type]
    return f"{course_name} {archive.academic_year} {label}"[:200]


async def _build_item(
    db: AsyncSession, report: ReportCreate, user_agent: str
) -> ReviewItem:
    if isinstance(report, WrongArchiveReport):
        row = (
            await db.execute(
                select(Archive, Course.name)
                .join(Course, Course.id == Archive.course_id)
                .where(
                    Archive.id == report.archive_id,
                    Archive.deleted_at.is_(None),
                    Course.deleted_at.is_(None),
                )
            )
        ).first()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Archive not found"
            )
        archive, course_name = row
        return ReviewItem(
            type=report.type.value,
            reason=report.reason.value,
            title=_archive_title(course_name, archive),
            description=report.description,
            archive_id=archive.id,
        )
    if isinstance(report, MissingArchiveReport):
        label = ARCHIVE_TYPE_LABELS.get(report.archive_type)
        parts = [report.course, report.professor, report.year, label]
        return ReviewItem(
            type=report.type.value,
            title=" ".join(part for part in parts if part),
            description=report.description,
        )
    return ReviewItem(
        type=report.type.value,
        reason=report.reason.value,
        title=report.title,
        description=report.description,
        details={"page": report.page, "user_agent": user_agent},
    )


@router.post("", response_model=ReportRead, status_code=status.HTTP_201_CREATED)
async def create_report(
    report: ReportCreate,
    request: Request,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    retry_after = await hit(
        f"report:{current_user.user_id}", settings.REPORT_LIMIT_PER_HOUR, 60 * 60
    )
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many reports, please try again later",
            headers={"Retry-After": str(retry_after)},
        )
    user_agent = request.headers.get("user-agent", "")[:MAX_USER_AGENT_LENGTH]
    item = await _build_item(db, report, user_agent)
    item.reporter_id = current_user.user_id
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


@router.get("/mine", response_model=list[ReportRead])
async def list_my_reports(
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    The user's reports, newest first: all that wait, and those handled recently
    """
    query = (
        select(ReviewItem)
        .where(
            ReviewItem.reporter_id == current_user.user_id,
            or_(
                ReviewItem.handled_at.is_(None),
                ReviewItem.handled_at > datetime.now(UTC) - SHOWN_AFTER_HANDLING,
            ),
        )
        .order_by(ReviewItem.created_at.desc(), ReviewItem.id.desc())
    )
    return (await db.execute(query)).scalars().all()


@router.get("/admin/items", response_model=ReviewItemPage)
async def list_review_items(
    state: Literal["pending", "handled"] = "pending",
    type: ReviewItemType | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    handled = state == "handled"
    conditions = [
        ReviewItem.handled_at.is_not(None)
        if handled
        else ReviewItem.handled_at.is_(None)
    ]
    if type is not None:
        conditions.append(ReviewItem.type == type.value)
    total = await db.scalar(
        select(func.count()).select_from(ReviewItem).where(*conditions)
    )

    reporter, handler = aliased(User), aliased(User)
    order = ReviewItem.handled_at if handled else ReviewItem.created_at
    rows = await db.execute(
        select(ReviewItem, reporter.name, handler.name, Archive, Course)
        .outerjoin(reporter, reporter.id == ReviewItem.reporter_id)
        .outerjoin(handler, handler.id == ReviewItem.handled_by_id)
        .outerjoin(
            Archive,
            and_(Archive.id == ReviewItem.archive_id, Archive.deleted_at.is_(None)),
        )
        .outerjoin(
            Course, and_(Course.id == Archive.course_id, Course.deleted_at.is_(None))
        )
        .where(*conditions)
        .order_by(order.desc(), ReviewItem.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    items = []
    for item, reporter_name, handler_name, archive, course in rows:
        read = ReviewItemRead.model_validate(item)
        read.reporter_name = reporter_name
        read.handled_by_name = handler_name
        # The archive as it is now: it may have been corrected or moved since
        read.archive_id = archive.id if course else None
        read.course_id = course.id if course else None
        if course:
            read.title = _archive_title(course.name, archive)
        items.append(read)
    return ReviewItemPage(items=items, total=total)


@router.get("/admin/pending-count")
async def count_pending_items(
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    count = await db.scalar(
        select(func.count())
        .select_from(ReviewItem)
        .where(ReviewItem.handled_at.is_(None))
    )
    return {"count": count}


@router.post("/admin/items/{item_id}/handle", response_model=ReportRead)
async def handle_review_item(
    item_id: int,
    body: ReviewItemResult,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    # Locked, so that of two admins only the first one's result is kept
    item = await db.get(ReviewItem, item_id, with_for_update=True)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )
    if item.handled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Item already handled"
        )
    item.handled_at = datetime.now(UTC)
    item.handled_by_id = current_user.user_id
    item.result = body.result
    await db.commit()
    await db.refresh(item)
    await queue_push("push_report_result_task", item.id)
    return item
