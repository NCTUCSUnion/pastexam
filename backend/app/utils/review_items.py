"""Things the site notices by itself and leaves to an admin."""

from sqlalchemy.orm.attributes import flag_modified
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.models.models import (
    ARCHIVE_TYPE_LABELS,
    Archive,
    Course,
    ReviewItem,
    ReviewItemType,
)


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
        flag_modified(waiting, "details")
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
