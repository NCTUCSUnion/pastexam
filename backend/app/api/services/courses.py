import asyncio
import json
import logging
import unicodedata
from datetime import UTC, datetime
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Form,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.encoders import jsonable_encoder
from sqlalchemy import String, cast, func, literal_column, or_, update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.services.attachments import (
    AttachmentIds,
    list_attachments,
    set_attachments,
)
from app.core.config import settings
from app.db import session as db_session
from app.db.session import get_session
from app.models.models import (
    ARCHIVE_TYPE_LABELS,
    Archive,
    ArchiveBatchDownload,
    ArchiveDiscussionMessage,
    ArchiveDiscussionMessageRead,
    ArchiveDownloadLink,
    ArchiveEditResult,
    ArchiveListItem,
    ArchiveRead,
    ArchiveSearchItem,
    ArchiveSearchResults,
    ArchiveType,
    AttachmentLink,
    AttachmentRead,
    Course,
    CourseCategory,
    CourseCreate,
    CourseInfo,
    CourseRead,
    CoursesByCategory,
    CourseSummary,
    CourseUpdate,
    LogAction,
    User,
    UserRoles,
)
from app.utils.auth import (
    get_active_user,
    get_current_token,
    get_current_user,
    require_admin,
)
from app.utils.auth_ws import (
    get_ws_ticket_payload,
    is_ws_login_over,
    issue_ws_ticket,
    seconds_to_next_ws_check,
)
from app.utils.discussion_hub import discussion_hub
from app.utils.names import find_course, require_name
from app.utils.operation_log import (
    archive_target,
    course_target,
    list_changes,
    log_change,
    write_log,
)
from app.utils.rate_limit import hit
from app.utils.storage import object_exists, presigned_get_url

logger = logging.getLogger(__name__)

router = APIRouter()

DISCUSSION_MESSAGE_MAX_LENGTH = 200
DISCUSSION_LOGIN_CHECK_SECONDS = 30
MAX_SEARCH_RESULTS = 50
MAX_SEARCH_WORDS = 8


def _discussion_public_display_name(*, nickname: str | None, name: str | None) -> str:
    nickname_norm = (nickname or "").strip()
    if nickname_norm:
        return nickname_norm
    return (name or "").strip()


def _read_attachments(attachments) -> list[AttachmentRead]:
    return [AttachmentRead.model_validate(item) for item in attachments]


async def _get_course_or_404(
    db: AsyncSession, course_id: int, detail: str = "Course not found"
) -> Course:
    course = (
        await db.execute(
            select(Course).where(Course.id == course_id, Course.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return course


async def _get_archive_or_404(
    db: AsyncSession, course_id: int, archive_id: int
) -> Archive:
    archive = (
        await db.execute(
            select(Archive).where(
                Archive.course_id == course_id,
                Archive.id == archive_id,
                Archive.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not archive:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Archive not found"
        )
    return archive


@router.get("", response_model=CoursesByCategory)
async def get_categorized_courses(
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Get all courses grouped by category.
    Returns courses with their IDs grouped by category.
    """
    query = select(Course).where(Course.deleted_at.is_(None))
    result = await db.execute(query)
    courses = result.scalars().all()

    categorized_courses = CoursesByCategory()
    for course in courses:
        course_info = CourseInfo(id=course.id, name=course.name)
        getattr(categorized_courses, course.category).append(course_info)

    return categorized_courses


def _matches_word(word: str):
    """Whether an archive's course, professor, name, year or type contains the word"""
    # Full-width letters and digits count as the normal ones, as in the course search
    texts = (Course.name, Archive.professor, Archive.name)
    return or_(
        *(
            func.normalize(text, literal_column("NFKC")).icontains(word, autoescape=True)
            for text in texts
        ),
        cast(Archive.academic_year, String).startswith(word, autoescape=True),
        Archive.archive_type.in_(
            [name for name, label in ARCHIVE_TYPE_LABELS.items() if word in label]
        ),
    )


@router.get("/archives/search", response_model=ArchiveSearchResults)
async def search_archives(
    q: str = Query(max_length=100),
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Find archives of any course. Every word has to match, each in any of the fields.
    """
    words = unicodedata.normalize("NFKC", q).replace("\0", "").split()
    if not words:
        return ArchiveSearchResults(items=[])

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
            Archive.deleted_at.is_(None),
            Course.deleted_at.is_(None),
            *(_matches_word(word) for word in words[:MAX_SEARCH_WORDS]),
        )
        .order_by(Archive.academic_year.desc(), Course.name, Archive.id.desc())
        .limit(MAX_SEARCH_RESULTS + 1)
    )
    rows = (await db.execute(query)).all()
    return ArchiveSearchResults(
        items=[ArchiveSearchItem.model_validate(row) for row in rows[:MAX_SEARCH_RESULTS]],
        has_more=len(rows) > MAX_SEARCH_RESULTS,
    )


@router.get("/{course_id}/archives", response_model=list[ArchiveListItem])
async def get_course_archives(
    course_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Get all archives for a specific course.
    """
    await _get_course_or_404(db, course_id)

    query = (
        select(Archive)
        .where(Archive.course_id == course_id, Archive.deleted_at.is_(None))
        .order_by(Archive.created_at.desc())
    )
    result = await db.execute(query)
    archives = result.scalars().all()
    attachments = await list_attachments(db, [archive.id for archive in archives])

    # Signing needs no request to storage; one thread for the whole list
    preview_urls = await asyncio.to_thread(
        lambda: [presigned_get_url(archive.object_name) for archive in archives]
    )
    return [
        ArchiveListItem.model_validate(archive).model_copy(
            update={
                "is_mine": archive.uploader_id == current_user.user_id,
                "preview_url": preview_url,
                "attachments": _read_attachments(attachments.get(archive.id, [])),
            }
        )
        for archive, preview_url in zip(archives, preview_urls, strict=True)
    ]


@router.get("/{course_id}/archives/{archive_id}/preview")
async def get_archive_preview_url(
    course_id: int,
    archive_id: int,
    current_user: UserRoles = Depends(get_current_user),
    token: str = Depends(get_current_token),
    db: AsyncSession = Depends(get_session),
):
    """
    Get a presigned URL for previewing an archive, and a ticket for the preview's
    discussion socket
    """
    archive = await _get_archive_or_404(db, course_id, archive_id)

    url = await asyncio.to_thread(presigned_get_url, archive.object_name)
    ws_ticket = await issue_ws_ticket(
        token, current_user.user_id, f"discussion:{archive.id}"
    )
    return {"url": url, "ws_ticket": ws_ticket}


@router.get("/{course_id}/archives/{archive_id}/download")
async def get_archive_download_url(
    course_id: int,
    archive_id: int,
    request: Request = None,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Get a presigned URL that makes the browser save the archive, and count the
    download. The preview downloads the PDF it already loaded and calls this only
    to count it.
    """
    row = (
        await db.execute(
            select(Archive, Course.name)
            .join(Course, Course.id == Archive.course_id)
            .where(
                Archive.course_id == course_id,
                Archive.id == archive_id,
                Archive.deleted_at.is_(None),
            )
        )
    ).one_or_none()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Archive not found"
        )
    archive, course_name = row
    object_name = archive.object_name
    # The name the site gave the file when it saved it itself
    download_name = (
        f"{archive.academic_year}_{course_name}_{archive.professor}_{archive.name}.pdf"
    )
    target = archive_target(
        archive_id, course_name, archive.academic_year, archive.name
    )

    # The browser opens the link as a page, so a link that fails would replace the site
    # with storage's error. Ask first, without holding a database connection.
    await db.commit()
    try:
        found = await asyncio.to_thread(object_exists, object_name)
    except Exception:
        logger.exception("Could not reach storage for %s", object_name)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="File storage is unavailable",
        )
    if not found:
        logger.error("Archive %s has no file %s", archive_id, object_name)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Archive file not found"
        )

    # Increment in SQL so concurrent downloads are not lost
    await db.execute(
        update(Archive)
        .where(Archive.id == archive.id)
        .values(download_count=Archive.download_count + 1)
    )
    await db.commit()
    await write_log(
        request,
        LogAction.DOWNLOAD,
        user_id=current_user.user_id,
        target=target,
        file_count=1,
    )

    url = await asyncio.to_thread(
        presigned_get_url, object_name, download_name=download_name
    )
    return {"url": url}


@router.post(
    "/{course_id}/archives/download-links", response_model=list[ArchiveDownloadLink]
)
async def get_archive_download_links(
    course_id: int,
    body: ArchiveBatchDownload,
    request: Request = None,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Get links to several archives of a course, and count their downloads. The page
    fetches the files and packs them into one ZIP itself, which costs the server no
    more than separate downloads. Archives that are gone are left out.
    """
    # One statement: it counts exactly the archives it returns
    rows = (
        await db.execute(
            update(Archive)
            .where(
                Archive.course_id == course_id,
                Archive.id.in_(body.archive_ids),
                Archive.deleted_at.is_(None),
            )
            .values(download_count=Archive.download_count + 1)
            .returning(
                Archive.id, Archive.object_name, Archive.academic_year, Archive.name
            )
            .execution_options(synchronize_session=False)
        )
    ).all()
    attachments = await list_attachments(db, [row.id for row in rows])
    course = await db.get(Course, course_id)
    await db.commit()
    if rows:
        # An exam downloaded together with its attachments comes here alone
        target = (
            archive_target(rows[0].id, course.name, rows[0].academic_year, rows[0].name)
            if len(rows) == 1
            else course_target(course)
        )
        await write_log(
            request,
            LogAction.DOWNLOAD,
            user_id=current_user.user_id,
            target=target,
            file_count=len(rows),
            archives=[f"{row.academic_year} {row.name}" for row in rows],
        )

    # The same link as the preview, so the browser reuses a file it already loaded
    return await asyncio.to_thread(
        lambda: [
            ArchiveDownloadLink(
                id=row.id,
                url=presigned_get_url(row.object_name),
                attachments=[
                    AttachmentLink(
                        name=item.name, url=presigned_get_url(item.object_name)
                    )
                    for item in attachments.get(row.id, [])
                ],
            )
            for row in rows
        ]
    )


async def _fetch_archive_discussion_messages(
    archive_id: int,
    db: AsyncSession,
    *,
    limit: int = 50,
    before_id: int | None = None,
) -> list[ArchiveDiscussionMessageRead]:
    safe_limit = max(1, min(int(limit or 50), 100))

    stmt = (
        select(ArchiveDiscussionMessage, User.nickname, User.name)
        .join(User, User.id == ArchiveDiscussionMessage.user_id)
        .where(
            ArchiveDiscussionMessage.archive_id == archive_id,
            ArchiveDiscussionMessage.deleted_at.is_(None),
        )
        .order_by(ArchiveDiscussionMessage.id.desc())
        .limit(safe_limit)
    )
    if before_id is not None:
        stmt = stmt.where(ArchiveDiscussionMessage.id < before_id)

    rows = (await db.execute(stmt)).all()
    rows = list(reversed(rows))

    return [
        ArchiveDiscussionMessageRead(
            id=msg.id,
            archive_id=msg.archive_id,
            user_id=msg.user_id,
            user_name=_discussion_public_display_name(
                nickname=nickname, name=user_name
            ),
            content=msg.content,
            created_at=msg.created_at,
        )
        for (msg, nickname, user_name) in rows
    ]


@router.get(
    "/{course_id}/archives/{archive_id}/discussion/messages",
    response_model=list[ArchiveDiscussionMessageRead],
)
async def list_archive_discussion_messages(
    course_id: int,
    archive_id: int,
    limit: int = 50,
    before_id: int | None = None,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    await _get_archive_or_404(db, course_id, archive_id)
    return await _fetch_archive_discussion_messages(
        archive_id,
        db,
        limit=limit,
        before_id=before_id,
    )


@router.websocket("/{course_id}/archives/{archive_id}/discussion/ws")
async def archive_discussion_ws(
    websocket: WebSocket,
    course_id: int,
    archive_id: int,
):
    # A discussion socket stays open as long as the preview is, so it must not hold
    # a pooled DB connection: every query below opens and closes its own session.
    await websocket.accept()

    login = await get_ws_ticket_payload(websocket, f"discussion:{archive_id}")
    if not login:
        await websocket.close(code=4401)
        return

    user_id = login["uid"]
    receiving: asyncio.Task | None = None

    try:
        # One session for the checks and the history
        async with db_session.AsyncSessionLocal() as db:
            user = await get_active_user(db, user_id)
            if not user:
                await websocket.close(code=4401)
                return
            try:
                await _get_archive_or_404(db, course_id, archive_id)
            except HTTPException:
                await websocket.close(code=1008)
                return

            # Join before reading the history: a message posted in between is then
            # broadcast to this socket, read with the history, or both (the panel
            # drops the double by id), but never lost
            await discussion_hub.connect(archive_id, websocket)
            history = await _fetch_archive_discussion_messages(
                archive_id, db, limit=50, before_id=None
            )
            # The panel shows the user's own name from this, not from /users/me
            me = {
                "nickname": _discussion_public_display_name(
                    nickname=user.nickname, name=user.name
                ),
                "name": (user.name or "").strip(),
            }

        await websocket.send_json(
            jsonable_encoder({"type": "history", "messages": history, "me": me})
        )

        while True:
            # Expiry, logging out and being suspended must end the socket even if
            # the user only reads, so check now and then while nothing arrives. The
            # receive goes on meanwhile; cancelling it could lose a message.
            if receiving is None:
                receiving = asyncio.create_task(websocket.receive_text())
            await asyncio.wait(
                {receiving},
                timeout=seconds_to_next_ws_check(login, DISCUSSION_LOGIN_CHECK_SECONDS),
            )
            # Raises once the client has left
            raw = receiving.result() if receiving.done() else None
            if await is_ws_login_over(login):
                await websocket.close(code=4401)
                return
            if raw is None:
                continue
            receiving = None
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue

            if not isinstance(data, dict):
                continue

            msg_type = str(data.get("type") or "").strip().lower()
            if msg_type != "send":
                continue

            raw_content = str(data.get("content") or "")
            content = raw_content.strip()
            if not content:
                continue
            if len(content) > DISCUSSION_MESSAGE_MAX_LENGTH:
                await websocket.send_json(
                    jsonable_encoder(
                        {
                            "type": "error",
                            "code": "message_too_long",
                            "detail": f"訊息超出 {DISCUSSION_MESSAGE_MAX_LENGTH} 字",
                        }
                    )
                )
                continue

            retry_after = await hit(
                f"discussion:{user_id}",
                settings.DISCUSSION_MESSAGE_LIMIT_PER_MINUTE,
                60,
            )
            if retry_after is not None:
                await websocket.send_json(
                    jsonable_encoder(
                        {
                            "type": "error",
                            "code": "rate_limited",
                            "detail": f"訊息傳送太頻繁，請 {retry_after} 秒後再試",
                        }
                    )
                )
                continue

            async with db_session.AsyncSessionLocal() as db:
                user = await get_active_user(db, user_id)
                if not user:
                    await websocket.close(code=4401)
                    return

                message = ArchiveDiscussionMessage(
                    archive_id=archive_id,
                    user_id=user.id,
                    content=content,
                    created_at=datetime.now(UTC),
                )
                db.add(message)
                await db.commit()

            payload = jsonable_encoder(
                {
                    "type": "message",
                    "message": ArchiveDiscussionMessageRead(
                        id=message.id,
                        archive_id=message.archive_id,
                        user_id=message.user_id,
                        user_name=_discussion_public_display_name(
                            nickname=user.nickname, name=user.name
                        ),
                        content=message.content,
                        created_at=message.created_at,
                    ),
                }
            )
            await discussion_hub.publish(archive_id, payload)
    except WebSocketDisconnect:
        return
    finally:
        # Also after a failed history query; a no-op for a socket that never joined
        discussion_hub.disconnect(archive_id, websocket)
        if receiving is not None:
            receiving.cancel()
            await asyncio.gather(receiving, return_exceptions=True)


@router.delete("/{course_id}/archives/{archive_id}/discussion/{message_id}")
async def delete_archive_discussion_message(
    course_id: int,
    archive_id: int,
    message_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    await _get_archive_or_404(db, course_id, archive_id)

    message = (
        await db.execute(
            select(ArchiveDiscussionMessage).where(
                ArchiveDiscussionMessage.id == message_id,
                ArchiveDiscussionMessage.archive_id == archive_id,
                ArchiveDiscussionMessage.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not message:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Message not found"
        )

    if not current_user.is_admin and message.user_id != current_user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed")

    message.deleted_at = datetime.now(UTC)
    db.add(message)
    await db.commit()

    await discussion_hub.publish(
        archive_id, jsonable_encoder({"type": "delete", "message_id": message_id})
    )
    return {"success": True}


async def _resolve_target_course(
    db: AsyncSession,
    current_course_id: int,
    target_course_id: int | None,
    target_course_name: str | None,
    target_course_category: CourseCategory | None,
) -> tuple[Course, bool]:
    """The course to move an archive to, created when named but missing.

    Returns the course and whether it was created (flushed, not yet committed).
    """
    same_course = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Cannot transfer archive to the same course",
    )
    if target_course_id:
        if target_course_id == current_course_id:
            raise same_course
        course = await _get_course_or_404(
            db, target_course_id, detail="Target course not found"
        )
        return course, False

    if not (target_course_name and target_course_category):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Either target_course_id or both target_course_name and "
                "target_course_category must be provided"
            ),
        )
    course_name = require_name(target_course_name, "Course name")
    course = await find_course(db, course_name, target_course_category)
    if course:
        if course.id == current_course_id:
            raise same_course
        return course, False

    # Flush only to get an id; the course is committed together with the edit
    course = Course(name=course_name, category=target_course_category)
    db.add(course)
    await db.flush()
    return course, True


def _archive_fields(
    archive: Archive, course: Course, attachment_names: list[str]
) -> dict:
    """What the operation log compares before and after an edit."""
    return {
        "course": course.name,
        "category": course.category,
        "name": archive.name,
        "professor": archive.professor,
        "academic_year": archive.academic_year,
        "archive_type": archive.archive_type,
        "has_answers": archive.has_answers,
        "attachments": "、".join(attachment_names),
    }


@router.patch("/{course_id}/archives/{archive_id}", response_model=ArchiveEditResult)
async def update_archive(
    course_id: int,
    archive_id: int,
    request: Request = None,
    name: Annotated[str | None, Form()] = None,
    professor: Annotated[str | None, Form()] = None,
    archive_type: Annotated[ArchiveType | None, Form()] = None,
    has_answers: Annotated[bool | None, Form()] = None,
    academic_year: Annotated[int | None, Form()] = None,
    target_course_id: Annotated[int | None, Form()] = None,
    target_course_name: Annotated[str | None, Form()] = None,
    target_course_category: Annotated[CourseCategory | None, Form()] = None,
    attachment_ids: AttachmentIds = None,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Update an archive's details and optionally move it to another course (by id,
    or by name and category, created if missing), all in one transaction.
    `attachment_ids`, if given, are the attachments it has afterwards.
    Only admins can update archives.
    """
    archive = await _get_archive_or_404(db, course_id, archive_id)
    old_course = await db.get(Course, course_id)
    old_names = []
    if attachment_ids is not None:
        attached = await list_attachments(db, [archive_id])
        old_names = [item.name for item in attached.get(archive_id, [])]
    before = _archive_fields(archive, old_course, old_names)

    if name is not None:
        archive.name = require_name(name, "Archive name")
    if professor is not None:
        archive.professor = require_name(professor, "Professor")
    if archive_type is not None:
        archive.archive_type = archive_type
    if has_answers is not None:
        archive.has_answers = has_answers
    if academic_year is not None:
        archive.academic_year = academic_year

    course_created = False
    if target_course_id or target_course_name or target_course_category:
        course, course_created = await _resolve_target_course(
            db, course_id, target_course_id, target_course_name, target_course_category
        )
        archive.course_id = course.id
    else:
        course = await _get_course_or_404(db, course_id)
    course_summary = CourseSummary.model_validate(course)

    new_names = []
    if attachment_ids is not None:
        rows = await set_attachments(db, archive.id, attachment_ids, current_user)
        new_names = [item.name for item in rows]

    archive.updated_at = datetime.now(UTC)
    if course_created:
        await log_change(
            db,
            request,
            current_user.user_id,
            LogAction.CREATE_COURSE,
            course_target(course),
            category=course.category,
        )
    if changes := list_changes(before, _archive_fields(archive, course, new_names)):
        await log_change(
            db,
            request,
            current_user.user_id,
            LogAction.UPDATE_ARCHIVE,
            archive_target(archive.id, course.name, archive.academic_year, archive.name),
            changes=changes,
        )

    await db.commit()
    await db.refresh(archive)
    attachments = (await list_attachments(db, [archive.id])).get(archive.id, [])

    # Like the archive list: the uploader is only told whether it is them
    return ArchiveEditResult(
        **ArchiveRead.model_validate(archive).model_dump(exclude={"is_mine"}),
        is_mine=archive.uploader_id == current_user.user_id,
        course=course_summary,
        course_created=course_created,
        attachments=_read_attachments(attachments),
    )


@router.delete("/{course_id}/archives/{archive_id}")
async def delete_archive(
    course_id: int,
    archive_id: int,
    request: Request = None,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Soft delete an archive. Users can only delete their own uploads.
    Admins can delete any archive.
    """
    archive = await _get_archive_or_404(db, course_id, archive_id)

    if not current_user.is_admin and archive.uploader_id != current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have permission to delete this archive",
        )

    archive.deleted_at = datetime.now(UTC)
    course = await db.get(Course, course_id)
    await log_change(
        db,
        request,
        current_user.user_id,
        LogAction.DELETE_ARCHIVE,
        archive_target(archive.id, course.name, archive.academic_year, archive.name),
    )
    await db.commit()

    return {"message": "Archive deleted successfully"}


@router.post("/admin/courses", response_model=CourseRead)
async def create_course(
    course_data: CourseCreate,
    request: Request = None,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Create a new course. Only admins can create courses.
    """
    name = require_name(course_data.name, "Course name")
    if await find_course(db, name, course_data.category):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Course with this name and category already exists",
        )

    course = Course(name=name, category=course_data.category)

    db.add(course)
    await db.flush()
    await log_change(
        db,
        request,
        current_user.user_id,
        LogAction.CREATE_COURSE,
        course_target(course),
        category=course.category,
    )
    await db.commit()
    await db.refresh(course)

    return course


@router.put("/admin/courses/{course_id}", response_model=CourseRead)
async def update_course(
    course_id: int,
    course_data: CourseUpdate,
    request: Request = None,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Update a course. Only admins can update courses.
    """
    course = await _get_course_or_404(db, course_id)

    if course_data.name is not None:
        course_data.name = require_name(course_data.name, "Course name")
    if course_data.name is not None or course_data.category is not None:
        new_name = course_data.name if course_data.name is not None else course.name
        new_category = (
            course_data.category
            if course_data.category is not None
            else course.category
        )

        changed = new_name != course.name or new_category != course.category
        if changed and await find_course(
            db, new_name, new_category, exclude_id=course_id
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Course with this name and category already exists",
            )

    before = {"name": course.name, "category": course.category}
    if course_data.name is not None:
        course.name = course_data.name
    if course_data.category is not None:
        course.category = course_data.category

    after = {"name": course.name, "category": course.category}
    if changes := list_changes(before, after):
        await log_change(
            db,
            request,
            current_user.user_id,
            LogAction.UPDATE_COURSE,
            course_target(course),
            changes=changes,
        )
    await db.commit()
    await db.refresh(course)

    return course


@router.delete("/admin/courses/{course_id}")
async def delete_course(
    course_id: int,
    request: Request = None,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Delete a course. Only admins can delete courses.
    This will also soft delete all associated archives.
    """
    course = await _get_course_or_404(db, course_id)

    # Soft delete all associated archives and the course
    current_time = datetime.now(UTC)
    result = await db.execute(
        update(Archive)
        .where(Archive.course_id == course_id, Archive.deleted_at.is_(None))
        .values(deleted_at=current_time)
        .returning(Archive.academic_year, Archive.name)
        .execution_options(synchronize_session=False)
    )
    archives = [f"{year} {name}" for year, name in result]
    deleted_archives = len(archives)
    course.deleted_at = current_time
    await log_change(
        db,
        request,
        current_user.user_id,
        LogAction.DELETE_COURSE,
        course_target(course),
        archives=archives,
    )

    await db.commit()

    return {
        "message": (
            f"Course '{course.name}' and {deleted_archives} associated "
            f"archives deleted successfully"
        ),
        "deleted_archives": deleted_archives,
    }


@router.get("/admin/courses", response_model=list[CourseRead])
async def list_all_courses(
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Get all courses with full details. Only admins can access this.
    """
    query = (
        select(Course)
        .where(Course.deleted_at.is_(None))
        .order_by(Course.category, Course.name)
    )
    result = await db.execute(query)
    courses = result.scalars().all()

    return courses
