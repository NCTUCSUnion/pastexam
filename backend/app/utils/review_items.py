"""Things the site notices by itself and leaves to an admin."""

from datetime import date

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.models.models import (
    ARCHIVE_TYPE_LABELS,
    Archive,
    Course,
    ReviewItem,
    ReviewItemType,
    User,
)
from app.utils.operation_log import count_downloaded_files

# Files per user and day. Nobody is blocked, an admin only gets to see it.
MAX_DAILY_DOWNLOADS = 100


def archive_title(course_name: str, archive: Archive) -> str:
    label = ARCHIVE_TYPE_LABELS[archive.archive_type]
    return f"{course_name} {archive.academic_year} {label}"[:200]


async def add_archive_item(
    db: AsyncSession, item_type: ReviewItemType, archive_id: int, details: dict
) -> None:
    """Ask an admin to look at an archive. One that waits already is updated."""
    waiting = (
        await db.execute(
            select(ReviewItem)
            .where(
                ReviewItem.type == item_type.value,
                ReviewItem.archive_id == archive_id,
                ReviewItem.handled_at.is_(None),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if waiting:
        waiting.details = details
        return
    if item_type == ReviewItemType.ORIENTATION:
        # An admin answered already and the worker has yet to turn the pages. Asking
        # again could turn them twice.
        corrected = await db.execute(
            select(ReviewItem.id)
            .where(
                ReviewItem.type == item_type.value,
                ReviewItem.archive_id == archive_id,
                ReviewItem.details.has_key("turns"),
            )
            .limit(1)
        )
        if corrected.first():
            return
    row = (
        await db.execute(
            select(Archive, Course.name)
            .join(Course, Course.id == Archive.course_id)
            .where(Archive.id == archive_id)
        )
    ).first()
    if row is None:
        return
    archive, course_name = row
    db.add(
        ReviewItem(
            type=item_type.value,
            title=archive_title(course_name, archive),
            details=details,
            archive_id=archive_id,
        )
    )


async def flag_many_downloads(db: AsyncSession, day: date) -> None:
    """List the users who downloaded very many files on a Taiwan day, once per day."""
    counts = {
        user_id: count
        for user_id, count in (await count_downloaded_files(db, day)).items()
        if user_id is not None and count > MAX_DAILY_DOWNLOADS
    }
    if not counts:
        return
    listed = {
        item.details["user_id"]: item
        for item in (
            await db.execute(
                select(ReviewItem).where(
                    ReviewItem.type == ReviewItemType.DOWNLOADS.value,
                    ReviewItem.details["day"].astext == day.isoformat(),
                )
            )
        ).scalars()
    }
    users = await db.execute(select(User.id, User.name).where(User.id.in_(counts)))
    for user_id, name in users:
        details = {
            "user_id": user_id,
            "day": day.isoformat(),
            "count": counts[user_id],
        }
        item = listed.get(user_id)
        if item is None:
            db.add(
                ReviewItem(
                    type=ReviewItemType.DOWNLOADS.value,
                    title=name[:200],
                    details=details,
                )
            )
        elif item.handled_at is None:
            item.details = details
