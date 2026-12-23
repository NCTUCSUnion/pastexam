import asyncio
import hashlib
import io
import logging
import os
import uuid
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.services.attachments import (
    AttachmentIds,
    list_waiting_attachments,
    set_attachments,
)
from app.core.config import settings
from app.db.session import get_session
from app.models.models import (
    Archive,
    ArchiveRead,
    ArchiveSearchItem,
    ArchiveType,
    AttachmentRead,
    Course,
    CourseCategory,
    CourseSummary,
    LogAction,
    LogTarget,
    UserRoles,
)
from app.utils.archive_processing import DONE, WAITING, get_step, start_processing
from app.utils.auth import get_active_user, get_current_user
from app.utils.names import find_course, require_name
from app.utils.operation_log import (
    Target,
    archive_target,
    course_target,
    log_change,
    write_log,
)
from app.utils.pdf_safety import UNREADABLE, UNSAFE, PdfCheckBusyError, check_pdf
from app.utils.push import queue_push
from app.utils.rate_limit import hit
from app.utils.scan_results import (
    FAILED,
    scan_result,
    scan_verdict,
    scanned_attachments,
)
from app.utils.storage import get_object_size, get_storage_client
from app.utils.virus_scan import VirusScanUnavailableError, is_infected

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
SHA256_PATTERN = "^[0-9a-f]{64}$"


@router.get("/same-file", response_model=ArchiveSearchItem | None)
async def find_same_file(
    sha256: Annotated[str, Query(pattern=SHA256_PATTERN)],
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    The archive made from this very file, or whose download is this file, if any
    """
    query = (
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
        .where(
            or_(Archive.original_sha256 == sha256, Archive.file_sha256 == sha256),
            Archive.deleted_at.is_(None),
            Course.deleted_at.is_(None),
        )
        .order_by(Archive.id)
        .limit(1)
    )
    return (await db.execute(query)).first()


@router.post("/upload")
async def upload_archive(
    file: UploadFile,
    subject: str = Form(...),
    category: CourseCategory = Form(...),
    professor: str = Form(...),
    archive_type: ArchiveType = Form(...),
    has_answers: bool = Form(False),
    filename: str = Form(...),
    academic_year: int = Form(...),
    attachment_ids: AttachmentIds = None,
    # The browser cleans the file first, so only it knows what was picked
    original_sha256: Annotated[str | None, Form(pattern=SHA256_PATTERN)] = None,
    request: Request = None,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Upload a new archive and create course if not exists. Its attachments were uploaded
    before; without all of them nothing is saved.
    """
    # Filled in on the way, so that a failure is recorded with what is known by then
    pdf = scan_result(file.filename or "", file.size or 0)
    try:
        return await _save_archive(
            file,
            subject,
            category,
            professor,
            archive_type,
            has_answers,
            filename,
            academic_year,
            attachment_ids,
            original_sha256,
            request,
            current_user,
            db,
            pdf,
        )
    except Exception as error:
        await _log_failed_upload(
            request,
            db,
            current_user,
            error,
            f"{subject} {academic_year} {filename}",
            pdf,
            attachment_ids or [],
        )
        raise


async def _log_failed_upload(
    request, db, user, error, archive_name, pdf, attachment_ids
) -> None:
    refused = isinstance(error, HTTPException)
    # Once an hour is enough for someone who is over the limit
    if (
        refused
        and error.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        and await hit(f"upload-log:{user.user_id}", 1, 60 * 60)
    ):
        return
    files = [pdf]
    try:
        await db.rollback()
        attachments = await list_waiting_attachments(db, attachment_ids, user)
        files += scanned_attachments(attachments)
        await db.rollback()
    except Exception:
        # The page must still get the error that made the upload fail
        logger.exception("Could not list the attachments of a failed upload")
    await write_log(
        request,
        LogAction.UPLOAD_ARCHIVE,
        user_id=user.user_id,
        target=Target(LogTarget.ARCHIVE, None, archive_name),
        success=False,
        reason=error.detail if refused else "Failed to upload file",
        files=files,
    )


async def _save_archive(
    file: UploadFile,
    subject: str,
    category: CourseCategory,
    professor: str,
    archive_type: ArchiveType,
    has_answers: bool,
    filename: str,
    academic_year: int,
    attachment_ids: list[int] | None,
    original_sha256: str | None,
    request: Request | None,
    current_user: UserRoles,
    db: AsyncSession,
    pdf: dict,
) -> dict:
    if not await get_active_user(db, current_user.user_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    # Admins upload in bulk, so only regular users are limited. Every attempt
    # counts, so failing uploads cannot be repeated without limit either.
    if not current_user.is_admin:
        retry_after = await hit(
            f"upload:{current_user.user_id}", settings.UPLOAD_LIMIT_PER_HOUR, 60 * 60
        )
        if retry_after is not None:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Upload limit reached, please try again later",
                headers={"Retry-After": str(retry_after)},
            )

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only PDF files are allowed"
        )

    subject = require_name(subject, "Course name")
    professor = require_name(professor, "Professor")
    filename = require_name(filename, "Archive name")

    too_large = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="File size exceeds 10MB limit",
    )
    # Reject before loading the file into memory, and never read past the limit
    if file.size is not None and file.size > MAX_UPLOAD_BYTES:
        raise too_large
    file_content = await file.read(MAX_UPLOAD_BYTES + 1)
    file_size = len(file_content)

    if file_size > MAX_UPLOAD_BYTES:
        raise too_large
    pdf["size"] = file_size
    # The PDF header may follow some junk bytes, but must be near the start
    if b"%PDF-" not in file_content[:1024]:
        pdf["result"] = FAILED
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="File is not a valid PDF"
        )
    # Give the connection back: slow checks holding one each would leave none for others
    await db.rollback()
    try:
        verdict = await check_pdf(file_content)
    except PdfCheckBusyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Too many uploads are being checked, please try again later",
            headers={"Retry-After": "30"},
        )
    if verdict in (UNREADABLE, UNSAFE):
        pdf["result"] = FAILED
    if verdict == UNREADABLE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="File is not a valid PDF"
        )
    if verdict == UNSAFE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PDF contains scripts or attachments",
        )
    try:
        infected = await is_infected(file_content)
    except VirusScanUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Virus scan is unavailable, please try again later",
            headers={"Retry-After": "60"},
        )
    pdf["result"] = FAILED if infected else scan_verdict()
    if infected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="File contains malware"
        )

    course = await find_course(db, subject, category)
    course_created = course is None
    if course_created:
        # Flush only to get an id; the course is committed together with the archive
        course = Course(name=subject, category=category)
        db.add(course)
        await db.flush()
    course_summary = CourseSummary.model_validate(course)

    _, file_extension = os.path.splitext(file.filename)
    unique_filename = f"{uuid.uuid4()}{file_extension}"
    object_name = f"archives/{course.id}/{unique_filename}"

    stored = False
    try:
        storage_client = await asyncio.to_thread(get_storage_client)
        file_data = io.BytesIO(file_content)

        await asyncio.to_thread(
            storage_client.put_object,
            bucket_name=settings.RUSTFS_BUCKET_NAME,
            object_name=object_name,
            data=file_data,
            length=file_size,
            content_type="application/pdf",
        )
        stored = True

        archive = Archive(
            course_id=course.id,
            name=filename,
            professor=professor,
            archive_type=archive_type,
            has_answers=has_answers,
            object_name=object_name,
            original_sha256=original_sha256,
            file_sha256=hashlib.sha256(file_content).hexdigest(),
            academic_year=academic_year,
            uploader_id=current_user.user_id,
        )

        db.add(archive)
        await db.flush()
        rows = await set_attachments(
            db, archive.id, attachment_ids or [], current_user
        )
        attachments = [AttachmentRead.model_validate(row) for row in rows]
        if course_created:
            await log_change(
                db,
                request,
                current_user.user_id,
                LogAction.CREATE_COURSE,
                course_target(course),
                category=category,
            )
        await log_change(
            db,
            request,
            current_user.user_id,
            LogAction.UPLOAD_ARCHIVE,
            archive_target(archive.id, course.name, academic_year, filename),
            files=[pdf, *scanned_attachments(rows)],
        )
        # Cancelled in the meantime, so it must not show up on the site
        if request and await request.is_disconnected():
            raise HTTPException(status_code=499, detail="Upload cancelled")
        await db.commit()
        await db.refresh(archive)
        await start_processing()
        await queue_push("push_exam_task", archive.id)

        # Everything the page needs to show the new archive (and course) without
        # reloading the lists
        return {
            "success": True,
            "message": "File uploaded successfully",
            "archive": {
                **ArchiveRead.model_validate(archive).model_dump(),
                "is_mine": True,
                "file_size": file_size,
                "attachments": attachments,
            },
            "course": course_summary,
            "course_created": course_created,
        }

    # Storage and database failures both end up here
    except Exception as error:
        await db.rollback()
        if stored:
            await _remove_orphan(storage_client, object_name)
        if isinstance(error, HTTPException):
            raise
        logger.exception("Failed to upload archive %s", object_name)
        # Details stay in the log: database errors include SQL and parameters
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload file",
        )


@router.get("/{archive_id}/processing")
async def get_processing_status(
    archive_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """How far the worker is with an uploaded file."""
    archive = await db.get(Archive, archive_id)
    if archive is None or archive.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Archive not found"
        )
    if archive.processed_at is None:
        return {"step": await get_step(archive_id) or WAITING, "file_size": None}
    object_name = archive.object_name
    # Give the connection back before waiting for the storage
    await db.rollback()
    file_size = await asyncio.to_thread(get_object_size, object_name)
    return {"step": DONE, "file_size": file_size}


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
            "Could not remove orphaned upload %s", object_name, exc_info=True
        )
