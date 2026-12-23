"""What users report and what the site itself notices, for admins to look at"""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import aliased
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.models.models import (
    ARCHIVE_TYPE_LABELS,
    Archive,
    Course,
    MissingArchiveReport,
    PageTurns,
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
from app.utils.archive_processing import forget_attempts, start_job
from app.utils.auth import get_current_user, require_admin
from app.utils.push import queue_push
from app.utils.rate_limit import hit
from app.utils.review_items import archive_title

router = APIRouter()

# Handled reports older than this are no longer shown to their reporter
SHOWN_AFTER_HANDLING = timedelta(days=180)
MAX_USER_AGENT_LENGTH = 300
ARCHIVE_ITEM_TYPES = (
    ReviewItemType.ORIENTATION.value,
    ReviewItemType.PROCESSING_FAILED.value,
)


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
            title=archive_title(course_name, archive),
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


# What the site noticed about an archive is moot once the archive is deleted. A report
# still wants an answer.
def _still_matters():
    archive_exists = (
        select(Archive.id)
        .join(Course, Course.id == Archive.course_id)
        .where(
            Archive.id == ReviewItem.archive_id,
            Archive.deleted_at.is_(None),
            Course.deleted_at.is_(None),
        )
        .exists()
    )
    return or_(ReviewItem.type.not_in(ARCHIVE_ITEM_TYPES), archive_exists)


def _waits():
    return and_(ReviewItem.handled_at.is_(None), _still_matters())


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
    conditions = [ReviewItem.handled_at.is_not(None) if handled else _waits()]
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
            read.title = archive_title(course.name, archive)
        items.append(read)
    return ReviewItemPage(items=items, total=total)


@router.get("/admin/pending-count")
async def count_pending_items(
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    count = await db.scalar(
        select(func.count()).select_from(ReviewItem).where(_waits())
    )
    return {"count": count}


async def _take_item(
    db: AsyncSession, item_id: int, item_type: ReviewItemType | None = None
) -> ReviewItem:
    """An item that waits, locked so that of two admins only the first handles it"""
    item = await db.get(ReviewItem, item_id, with_for_update=True)
    if item is None or (item_type and item.type != item_type.value):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )
    if item.handled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Item already handled"
        )
    return item


async def _finish_item(
    db: AsyncSession, item: ReviewItem, admin: UserRoles, result: str
) -> ReviewItem:
    item.handled_at = datetime.now(UTC)
    item.handled_by_id = admin.user_id
    item.result = result
    await db.commit()
    await db.refresh(item)
    return item


@router.post("/admin/items/{item_id}/handle", response_model=ReportRead)
async def handle_review_item(
    item_id: int,
    body: ReviewItemResult,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    item = await _finish_item(
        db, await _take_item(db, item_id), current_user, body.result
    )
    await queue_push("push_report_result_task", item.id)
    return item


@router.post("/admin/items/{item_id}/turn", response_model=ReportRead)
async def turn_pages(
    item_id: int,
    body: PageTurns,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Turn the pages the site was unsure about. The worker changes the file.
    """
    item = await _take_item(db, item_id, ReviewItemType.ORIENTATION)
    if set(body.turns) != set(item.details["pages"]):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Every unsure page needs an answer",
        )
    turns = {str(page): count for page, count in body.turns.items() if count}
    if not turns:
        return await _finish_item(db, item, current_user, "確認無誤")
    item.details = {**item.details, "turns": turns}
    item = await _finish_item(db, item, current_user, "已校正方向")
    await start_job("turn_pages_task")
    return item


@router.post("/admin/items/{item_id}/reprocess", response_model=ReportRead)
async def process_again(
    item_id: int,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Let the worker try once more. If that fails too, a new item tells so.
    """
    item = await _take_item(db, item_id, ReviewItemType.PROCESSING_FAILED)
    archive = await db.get(Archive, item.archive_id) if item.archive_id else None
    if archive is None or archive.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Archive not found"
        )
    archive.processed_at = None
    await forget_attempts(archive.id)
    item = await _finish_item(db, item, current_user, "已重新處理")
    await start_job("process_archive_task")
    return item
