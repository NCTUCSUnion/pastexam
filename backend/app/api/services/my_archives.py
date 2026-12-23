from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.session import get_session
from app.models.models import (
    Archive,
    ArchiveFavorite,
    ArchiveSearchItem,
    ArchiveView,
    Course,
    FavoriteArchives,
    MyArchives,
    User,
    UserRoles,
)
from app.utils.auth import get_current_user

router = APIRouter()

MAX_FAVORITES = 500
MAX_RECENT = 5
# How many favorites the course menu shows
MENU_FAVORITES = 5


def _select_archives():
    """Archives that still exist, with the course they are in now"""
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


async def _list_favorites(db: AsyncSession, user_id: int) -> list[ArchiveSearchItem]:
    rows = await db.execute(
        _select_archives()
        .join(ArchiveFavorite, ArchiveFavorite.archive_id == Archive.id)
        .where(ArchiveFavorite.user_id == user_id)
        .order_by(ArchiveFavorite.created_at.desc(), Archive.id.desc())
    )
    return [ArchiveSearchItem.model_validate(row) for row in rows]


async def _list_recent(db: AsyncSession, user_id: int) -> list[ArchiveSearchItem]:
    rows = await db.execute(
        _select_archives()
        .join(ArchiveView, ArchiveView.archive_id == Archive.id)
        .where(ArchiveView.user_id == user_id)
        .order_by(ArchiveView.viewed_at.desc(), Archive.id.desc())
        .limit(MAX_RECENT)
    )
    return [ArchiveSearchItem.model_validate(row) for row in rows]


def _summarize(favorites: list[ArchiveSearchItem]) -> FavoriteArchives:
    return FavoriteArchives(
        items=favorites[:MENU_FAVORITES], ids=[archive.id for archive in favorites]
    )


async def _require_archive(db: AsyncSession, archive_id: int) -> None:
    found = await db.execute(_select_archives().where(Archive.id == archive_id))
    if not found.first():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Archive not found"
        )


async def _lock_user(db: AsyncSession, user_id: int) -> None:
    """Let one request at a time change the user's lists, so their limits hold"""
    await db.execute(
        select(User.id).where(User.id == user_id).with_for_update(key_share=True)
    )


@router.get("/archives", response_model=MyArchives)
async def get_my_archives(
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Get the user's newest favorites and the archives they previewed last.
    """
    return MyArchives(
        favorites=_summarize(await _list_favorites(db, current_user.user_id)),
        recent=await _list_recent(db, current_user.user_id),
    )


@router.get("/favorites", response_model=list[ArchiveSearchItem])
async def get_my_favorites(
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Get all favorites of the user, newest first.
    """
    return await _list_favorites(db, current_user.user_id)


@router.put("/favorites/{archive_id}", response_model=FavoriteArchives)
async def add_favorite(
    archive_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Add an archive to the user's favorites. Adding one again changes nothing.
    """
    user_id = current_user.user_id
    await _require_archive(db, archive_id)
    await _lock_user(db, user_id)

    favorites = await _list_favorites(db, user_id)
    if any(archive.id == archive_id for archive in favorites):
        return _summarize(favorites)
    if len(favorites) >= MAX_FAVORITES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"最多只能收藏 {MAX_FAVORITES} 份考古題",
        )

    db.add(
        ArchiveFavorite(
            user_id=user_id, archive_id=archive_id, created_at=datetime.now(UTC)
        )
    )
    await db.commit()
    return _summarize(await _list_favorites(db, user_id))


@router.delete("/favorites/{archive_id}", response_model=FavoriteArchives)
async def remove_favorite(
    archive_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Remove an archive from the user's favorites, if it is one.
    """
    await db.execute(
        delete(ArchiveFavorite).where(
            ArchiveFavorite.user_id == current_user.user_id,
            ArchiveFavorite.archive_id == archive_id,
        )
    )
    await db.commit()
    return _summarize(await _list_favorites(db, current_user.user_id))


@router.put("/recent/{archive_id}", response_model=list[ArchiveSearchItem])
async def record_view(
    archive_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Remember that the user previewed an archive, and forget all but the last few.
    """
    user_id = current_user.user_id
    await _require_archive(db, archive_id)
    await _lock_user(db, user_id)

    view = insert(ArchiveView).values(
        user_id=user_id, archive_id=archive_id, viewed_at=datetime.now(UTC)
    )
    await db.execute(
        view.on_conflict_do_update(
            index_elements=["user_id", "archive_id"],
            set_={"viewed_at": view.excluded.viewed_at},
        )
    )
    recent = await _list_recent(db, user_id)
    await db.execute(
        delete(ArchiveView).where(
            ArchiveView.user_id == user_id,
            ArchiveView.archive_id.not_in([archive.id for archive in recent]),
        )
    )
    await db.commit()
    return recent
