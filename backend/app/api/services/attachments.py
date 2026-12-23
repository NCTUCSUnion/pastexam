"""Files that belong to an archive but cannot be part of its PDF, such as test data.

They are only ever handed out as downloads and never shown by the site.

Each file is uploaded and scanned on its own first and belongs to no archive yet. Saving
the archive names the files it should have, so either all of them are saved or nothing is.
The worker deletes files that no archive took.
"""

import asyncio
import io
import logging
import os
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, status
from pydantic import AfterValidator, TypeAdapter
from sqlalchemy import and_, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.models.models import (
    Archive,
    ArchiveAttachment,
    AttachmentRead,
    Course,
    LogAction,
    LogTarget,
    UserRoles,
)
from app.utils.auth import get_current_user
from app.utils.operation_log import Target, archive_target, write_log
from app.utils.rate_limit import hit
from app.utils.scan_results import FAILED, log_attachment, scan_result, scan_verdict
from app.utils.storage import get_storage_client, object_exists, presigned_get_url
from app.utils.virus_scan import VirusScanUnavailableError, is_infected

logger = logging.getLogger(__name__)

# A form field with a JSON list, since a form cannot tell an empty list from a missing one
AttachmentIds = Annotated[
    str | None, Form(), AfterValidator(TypeAdapter(list[int]).validate_json)
]

router = APIRouter()
# Files that wait for their archive have no course in their path
waiting_router = APIRouter()

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENTS = 20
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


async def set_attachments(
    db: AsyncSession, archive_id: int, attachment_ids: list[int], user: UserRoles
) -> list[ArchiveAttachment]:
    """Make these the attachments of an archive, without committing.

    They are ones it has already, or files the user uploaded that wait for an archive.
    Others that the archive has are deleted.
    """
    wanted = set(attachment_ids)
    rows = await db.execute(
        select(ArchiveAttachment)
        .where(
            ArchiveAttachment.deleted_at.is_(None),
            or_(
                ArchiveAttachment.archive_id == archive_id,
                and_(
                    ArchiveAttachment.id.in_(wanted),
                    ArchiveAttachment.archive_id.is_(None),
                    ArchiveAttachment.uploader_id == user.user_id,
                ),
            ),
        )
        .order_by(ArchiveAttachment.id)
        # Neither another archive nor the worker's cleanup may take them meanwhile
        .with_for_update()
    )
    kept = []
    for attachment in rows.scalars():
        if attachment.id in wanted:
            attachment.archive_id = archive_id
            kept.append(attachment)
        else:
            attachment.deleted_at = datetime.now(UTC)

    if len(kept) != len(wanted):
        raise _bad_request("Attachment not found")
    if len(kept) > MAX_ATTACHMENTS:
        raise _bad_request("Too many attachments")
    # Same names would overwrite each other in a downloaded folder
    if len({attachment.name.casefold() for attachment in kept}) != len(kept):
        raise _bad_request("An attachment with this name already exists")
    return kept


async def list_waiting_attachments(
    db: AsyncSession, attachment_ids: list[int], user: UserRoles
) -> list[ArchiveAttachment]:
    """Those of these files that the user uploaded and that wait for an archive."""
    if not attachment_ids:
        return []
    rows = await db.execute(
        select(ArchiveAttachment)
        .where(
            ArchiveAttachment.id.in_(attachment_ids),
            ArchiveAttachment.archive_id.is_(None),
            ArchiveAttachment.uploader_id == user.user_id,
        )
        .order_by(ArchiveAttachment.id)
    )
    return rows.scalars().all()


async def _describe_target(
    db: AsyncSession, user: UserRoles, archive_id: int | None, archive_name: str | None
) -> tuple[LogAction, Target | None]:
    """What a refused attachment was for: an exam that an admin edits, or a new one."""
    if archive_id is not None and user.is_admin:
        row = (
            await db.execute(
                select(Archive, Course.name)
                .join(Course, Course.id == Archive.course_id)
                .where(Archive.id == archive_id)
            )
        ).one_or_none()
        if row:
            archive, course_name = row
            return LogAction.UPDATE_ARCHIVE, archive_target(
                archive.id, course_name, archive.academic_year, archive.name
            )
    target = Target(LogTarget.ARCHIVE, None, archive_name) if archive_name else None
    return LogAction.UPLOAD_ARCHIVE, target


@waiting_router.post("", response_model=AttachmentRead)
async def upload_attachment(
    file: UploadFile,
    # Only for the operation log: the files sent for one upload have the same
    # `upload_key`, and are for the exam with this name or this id
    upload_key: Annotated[str | None, Form(max_length=64)] = None,
    archive_name: Annotated[str | None, Form()] = None,
    archive_id: Annotated[int | None, Form()] = None,
    request: Request = None,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Scan and store a file that an archive can then be saved with."""
    scan = scan_result(file.filename or "", file.size or 0, attachment=True)
    try:
        attachment = await _save_attachment(file, current_user, db, scan)
    except Exception as error:
        refused = isinstance(error, HTTPException)
        # Once an hour is enough for someone who is over the limit
        if (
            refused
            and error.status_code == status.HTTP_429_TOO_MANY_REQUESTS
            and await hit(f"attachment-log:{current_user.user_id}", 1, 60 * 60)
        ):
            raise
        scan["reason"] = error.detail if refused else "Failed to upload file"
        action, target = LogAction.UPLOAD_ARCHIVE, None
        try:
            await db.rollback()
            action, target = await _describe_target(
                db, current_user, archive_id, archive_name
            )
            await db.rollback()
        except Exception:
            # The page must still get the error that made the upload fail
            logger.exception("Could not tell what a refused attachment was for")
        await log_attachment(
            request, current_user.user_id, upload_key, scan, action, target
        )
        raise
    await log_attachment(request, current_user.user_id, upload_key, scan)
    return attachment


async def _save_attachment(
    file: UploadFile, current_user: UserRoles, db: AsyncSession, scan: dict
) -> AttachmentRead:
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

    # Give the connection back: slow scans holding one each would leave none for others
    await db.rollback()
    try:
        infected = await is_infected(content)
    except VirusScanUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Virus scan is unavailable, please try again later",
            headers={"Retry-After": "60"},
        )
    scan["result"] = FAILED if infected else scan_verdict()
    if infected:
        raise _bad_request("File contains malware")

    extension = os.path.splitext(name)[1].lower()
    object_name = f"attachments/{uuid.uuid4()}{extension}"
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

        attachment = ArchiveAttachment(
            uploader_id=current_user.user_id,
            name=name,
            size=len(content),
            object_name=object_name,
        )
        db.add(attachment)
        await db.commit()
        return AttachmentRead.model_validate(attachment)
    except Exception:
        logger.exception("Failed to store attachment %s", object_name)
        await db.rollback()
        if stored:
            await _remove_orphan(storage_client, object_name)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload file",
        )


@router.get("/{course_id}/archives/{archive_id}/attachments/{attachment_id}/download")
async def get_attachment_download_url(
    course_id: int,
    archive_id: int,
    attachment_id: int,
    request: Request = None,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Get a presigned URL that makes the browser save the file under its own name."""
    archive = await _get_archive_or_404(db, course_id, archive_id)
    attachment = await _get_attachment_or_404(db, archive_id, attachment_id)
    course = await db.get(Course, course_id)
    target = archive_target(
        archive_id, course.name, archive.academic_year, archive.name
    )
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
    await write_log(
        request,
        LogAction.DOWNLOAD,
        user_id=current_user.user_id,
        target=target,
        file_count=1,
        attachment=name,
    )
    return {
        "url": await asyncio.to_thread(
            presigned_get_url, object_name, download_name=name
        )
    }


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
