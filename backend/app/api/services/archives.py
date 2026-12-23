import asyncio
import io
import logging
import os
import uuid

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.models.models import (
    Archive,
    ArchiveRead,
    ArchiveType,
    Course,
    CourseCategory,
    CourseSummary,
    UserRoles,
)
from app.utils.auth import get_active_user, get_current_user
from app.utils.names import find_course, require_name
from app.utils.pdf_safety import UNREADABLE, UNSAFE, PdfCheckBusyError, check_pdf
from app.utils.rate_limit import hit
from app.utils.storage import get_storage_client

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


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
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Upload a new archive and create course if not exists
    """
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
    # The PDF header may follow some junk bytes, but must be near the start
    if b"%PDF-" not in file_content[:1024]:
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
    if verdict == UNREADABLE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="File is not a valid PDF"
        )
    if verdict == UNSAFE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PDF contains scripts or attachments",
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
            academic_year=academic_year,
            uploader_id=current_user.user_id,
        )

        db.add(archive)
        await db.commit()
        await db.refresh(archive)

        # Everything the page needs to show the new archive (and course) without
        # reloading the lists
        return {
            "success": True,
            "message": "File uploaded successfully",
            "archive": {
                **ArchiveRead.model_validate(archive).model_dump(),
                "is_mine": True,
                "file_size": file_size,
            },
            "course": course_summary,
            "course_created": course_created,
        }

    except HTTPException:
        raise
    # Storage and database failures both end up here
    except Exception:
        logger.exception("Failed to upload archive %s", object_name)
        await db.rollback()
        if stored:
            await _remove_orphan(storage_client, object_name)
        # Details stay in the log: database errors include SQL and parameters
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload file",
        )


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
