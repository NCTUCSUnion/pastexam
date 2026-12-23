"""Files that belong to an archive but cannot be part of its PDF, such as test data.

They are only ever handed out as downloads and never shown by the site.
"""

import asyncio
import io
import logging
import os
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.models.models import Archive, ArchiveAttachment, AttachmentRead, UserRoles
from app.utils.auth import get_current_user
from app.utils.rate_limit import hit
from app.utils.storage import get_storage_client, object_exists, presigned_get_url
from app.utils.virus_scan import VirusScanUnavailableError, is_infected

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENTS = 10
MAX_NAME_LENGTH = 120
# Keep in step with frontend/src/constants/attachment.js
ALLOWED_EXTENSIONS = frozenset(
    [
        ".pka",
        ".pkt",
        ".c",
        ".cc",
        ".cpp",
        ".h",
        ".hpp",
        ".java",
        ".py",
        ".ipynb",
        ".js",
        ".sh",
        ".sql",
        ".m",
        ".r",
        ".s",
        ".asm",
        ".v",
        ".sv",
        ".vhd",
        ".txt",
        ".md",
        ".csv",
        ".json",
        ".in",
        ".out",
    ]
)


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _clean_name(file_name: str | None) -> str:
    # Browsers send a bare name, other clients may send a path
    name = os.path.basename((file_name or "").replace("\\", "/"))
    name = "".join(char for char in name if char.isprintable()).strip()
    stem, extension = os.path.splitext(name)
    if not stem or len(name) > MAX_NAME_LENGTH:
        raise _bad_request("Invalid attachment name")
    if extension.lower() not in ALLOWED_EXTENSIONS:
        raise _bad_request("Attachment type is not allowed")
    return name


async def _get_archive_or_404(
    db: AsyncSession, course_id: int, archive_id: int, *, lock: bool = False
) -> Archive:
    query = select(Archive).where(
        Archive.id == archive_id,
        Archive.course_id == course_id,
        Archive.deleted_at.is_(None),
    )
    if lock:
        query = query.with_for_update()
    archive = (await db.execute(query)).scalar_one_or_none()
    if not archive:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Archive not found"
        )
    return archive


async def _get_attachment_or_404(
    db: AsyncSession, archive_id: int, attachment_id: int
) -> ArchiveAttachment:
    attachment = (
        await db.execute(
            select(ArchiveAttachment).where(
                ArchiveAttachment.id == attachment_id,
                ArchiveAttachment.archive_id == archive_id,
                ArchiveAttachment.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not attachment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found"
        )
    return attachment


def _require_owner(archive: Archive, user: UserRoles) -> None:
    if not user.is_admin and archive.uploader_id != user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have permission to change this archive",
        )


async def list_attachments(
    db: AsyncSession, archive_ids: list[int]
) -> dict[int, list[ArchiveAttachment]]:
    """The attachments of several archives, in the order they were added."""
    found: dict[int, list[ArchiveAttachment]] = {}
    if not archive_ids:
        return found
    rows = await db.execute(
        select(ArchiveAttachment)
        .where(
            ArchiveAttachment.archive_id.in_(archive_ids),
            ArchiveAttachment.deleted_at.is_(None),
        )
        .order_by(ArchiveAttachment.id)
    )
    for attachment in rows.scalars():
        found.setdefault(attachment.archive_id, []).append(attachment)
    return found


async def _require_room(db: AsyncSession, archive_id: int, name: str) -> None:
    existing = (await list_attachments(db, [archive_id])).get(archive_id, [])
    if len(existing) >= MAX_ATTACHMENTS:
        raise _bad_request("Too many attachments")
    # Same names would overwrite each other in a downloaded folder
    if name.casefold() in {item.name.casefold() for item in existing}:
        raise _bad_request("An attachment with this name already exists")


@router.post(
    "/{course_id}/archives/{archive_id}/attachments", response_model=AttachmentRead
)
async def add_attachment(
    course_id: int,
    archive_id: int,
    file: UploadFile,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Add a file to an archive. Only its uploader and admins can."""
    archive = await _get_archive_or_404(db, course_id, archive_id)
    _require_owner(archive, current_user)

    # Like uploads: every attempt counts, and admins work in bulk
    if not current_user.is_admin:
        retry_after = await hit(
            f"attachment:{current_user.user_id}",
            settings.ATTACHMENT_LIMIT_PER_HOUR,
            60 * 60,
        )
        if retry_after is not None:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Upload limit reached, please try again later",
                headers={"Retry-After": str(retry_after)},
            )

    name = _clean_name(file.filename)
    content = await file.read(MAX_ATTACHMENT_BYTES + 1)
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise _bad_request("File size exceeds 10MB limit")
    if not content:
        raise _bad_request("File is empty")
    await _require_room(db, archive_id, name)

    # Give the connection back while the file is scanned and stored
    await db.rollback()
    try:
        infected = await is_infected(content)
    except VirusScanUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Virus scan is unavailable, please try again later",
            headers={"Retry-After": "60"},
        )
    if infected:
        raise _bad_request("File contains malware")

    extension = os.path.splitext(name)[1].lower()
    object_name = f"attachments/{archive_id}/{uuid.uuid4()}{extension}"
    stored = False
    try:
        storage_client = await asyncio.to_thread(get_storage_client)
        await asyncio.to_thread(
            storage_client.put_object,
            bucket_name=settings.RUSTFS_BUCKET_NAME,
            object_name=object_name,
            data=io.BytesIO(content),
            length=len(content),
            # Never a type a browser would open
            content_type="application/octet-stream",
        )
        stored = True

        # Again, now holding the archive: others may have added or deleted meanwhile
        await _get_archive_or_404(db, course_id, archive_id, lock=True)
        await _require_room(db, archive_id, name)
        attachment = ArchiveAttachment(
            archive_id=archive_id,
            name=name,
            size=len(content),
            object_name=object_name,
        )
        db.add(attachment)
        await db.commit()
        return AttachmentRead.model_validate(attachment)
    except Exception as error:
        await db.rollback()
        if stored:
            await _remove_orphan(storage_client, object_name)
        if isinstance(error, HTTPException):
            raise
        logger.exception("Failed to store attachment %s", object_name)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload file",
        )


@router.get("/{course_id}/archives/{archive_id}/attachments/{attachment_id}/download")
async def get_attachment_download_url(
    course_id: int,
    archive_id: int,
    attachment_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Get a presigned URL that makes the browser save the file under its own name."""
    await _get_archive_or_404(db, course_id, archive_id)
    attachment = await _get_attachment_or_404(db, archive_id, attachment_id)
    object_name, name = attachment.object_name, attachment.name

    # Like archives: a link that fails would replace the site with storage's error
    await db.rollback()
    try:
        found = await asyncio.to_thread(object_exists, object_name)
    except Exception:
        logger.exception("Could not reach storage for %s", object_name)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="File storage is unavailable",
        )
    if not found:
        logger.error("Attachment %s has no file %s", attachment_id, object_name)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Attachment file not found"
        )
    return {
        "url": await asyncio.to_thread(
            presigned_get_url, object_name, download_name=name
        )
    }


@router.delete("/{course_id}/archives/{archive_id}/attachments/{attachment_id}")
async def delete_attachment(
    course_id: int,
    archive_id: int,
    attachment_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Soft delete an attachment, like archives. Only the uploader and admins can."""
    archive = await _get_archive_or_404(db, course_id, archive_id)
    _require_owner(archive, current_user)
    attachment = await _get_attachment_or_404(db, archive_id, attachment_id)
    attachment.deleted_at = datetime.now(UTC)
    await db.commit()
    return {"success": True}


async def _remove_orphan(storage_client, object_name: str) -> None:
    """Delete a stored file whose database row could not be written."""
    try:
        await asyncio.to_thread(
            storage_client.remove_object,
            bucket_name=settings.RUSTFS_BUCKET_NAME,
            object_name=object_name,
        )
    except Exception:
        logger.warning(
            "Could not remove orphaned attachment %s", object_name, exc_info=True
        )
