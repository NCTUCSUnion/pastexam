"""What several endpoints need to do with archives and their files."""

import asyncio
import logging

from fastapi import HTTPException, status
from minio import Minio
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.models.models import Archive, Course

logger = logging.getLogger(__name__)


def select_archive_items():
    """Archives that still exist, with the course they are in, as ArchiveSearchItem"""
    return (
        select(
            Archive.id,
            Archive.name,
            Archive.academic_year,
            Archive.archive_type,
            Archive.professor,
            Archive.course_id,
            Course.name.label("course_name"),
        )
        .join(Course, Course.id == Archive.course_id)
        .where(Archive.deleted_at.is_(None), Course.deleted_at.is_(None))
    )


async def get_archive_or_404(
    db: AsyncSession, course_id: int, archive_id: int
) -> Archive:
    query = select(Archive).where(
        Archive.id == archive_id,
        Archive.course_id == course_id,
        Archive.deleted_at.is_(None),
    )
    archive = (await db.execute(query)).scalar_one_or_none()
    if not archive:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Archive not found"
        )
    return archive


async def remove_orphan(storage_client: Minio, object_name: str) -> None:
    """Delete a stored file whose database row could not be written."""
    try:
        await asyncio.to_thread(
            storage_client.remove_object,
            bucket_name=settings.RUSTFS_BUCKET_NAME,
            object_name=object_name,
        )
    except Exception:
        logger.warning("Could not remove orphaned file %s", object_name, exc_info=True)
