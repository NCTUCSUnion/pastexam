import asyncio
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_
from sqlmodel import func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.session import get_session
from app.models.models import (
    LogAction,
    User,
    UserCreate,
    UserNicknameUpdate,
    UserPage,
    UserRead,
    UserRoles,
    UserUpdate,
)
from app.utils.auth import (
    get_active_user,
    get_current_user,
    get_password_hash,
    require_admin,
)
from app.utils.operation_log import list_changes, log_change, user_target
from app.utils.sessions import revoke_user_sessions

router = APIRouter()

NICKNAME_MAX_LENGTH = 15

# Columns the admin user list can be sorted by
USER_SORT_FIELDS = {
    "name": User.name,
    "email": User.email,
    "is_admin": User.is_admin,
    "is_local": User.is_local,
    "last_login": User.last_login,
}


def _user_order_by(sort: str):
    """Parse "-is_admin,name" into ORDER BY clauses ("-" means descending)."""
    clauses = []
    for part in filter(None, (p.strip() for p in sort.split(","))):
        descending = part.startswith("-")
        column = USER_SORT_FIELDS.get(part.lstrip("-"))
        if column is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot sort by {part.lstrip('-')}",
            )
        clauses.append(
            column.desc().nulls_last() if descending else column.asc().nulls_last()
        )
    # A unique tie-breaker keeps the order stable across pages
    clauses.append(User.id.asc())
    return clauses


@router.get("/admin/users", response_model=UserPage)
async def get_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: str | None = Query(None, max_length=100),
    is_admin: bool | None = None,
    account_type: Literal["local", "nycu", "google"] | None = None,
    status_filter: Annotated[
        Literal["active", "suspended", "all"], Query(alias="status")
    ] = "active",
    sort: str = Query("-is_admin,name", max_length=200),
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    List users one page at a time, with search, filtering and sorting (admin only)
    """
    filters = []
    if status_filter == "active":
        filters.append(User.deleted_at.is_(None))
    elif status_filter == "suspended":
        filters.append(User.deleted_at.is_not(None))
    if search and search.strip():
        text = search.strip()
        filters.append(
            or_(
                User.name.icontains(text, autoescape=True),
                User.email.icontains(text, autoescape=True),
            )
        )
    if is_admin is not None:
        filters.append(User.is_admin == is_admin)
    # Same grouping as the account type shown in the admin list
    if account_type == "local":
        filters.append(User.is_local.is_(True))
    elif account_type == "google":
        filters += [User.is_local.is_(False), User.oauth_provider == "google"]
    elif account_type == "nycu":
        filters += [
            User.is_local.is_(False),
            or_(User.oauth_provider.is_(None), User.oauth_provider != "google"),
        ]

    order_by = _user_order_by(sort)
    total = await db.scalar(select(func.count()).select_from(User).where(*filters))
    result = await db.execute(
        select(User)
        .where(*filters)
        .order_by(*order_by)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return UserPage(items=result.scalars().all(), total=total)


@router.post("/admin/users", response_model=UserRead)
async def create_user(
    user_data: UserCreate,
    request: Request = None,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Create a new user (admin only)
    """
    result = await db.execute(select(User).where(User.email == user_data.email))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User with this email already exists",
        )

    result = await db.execute(select(User).where(User.name == user_data.name))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User with this name already exists",
        )
    # bcrypt takes a few hundred ms; keep it off the event loop
    hashed_password = await asyncio.to_thread(get_password_hash, user_data.password)
    user = User(
        name=user_data.name,
        nickname=user_data.name,
        email=user_data.email,
        password_hash=hashed_password,
        is_admin=user_data.is_admin,
        is_local=True,
    )

    db.add(user)
    await db.flush()
    await log_change(
        db,
        request,
        current_user.user_id,
        LogAction.CREATE_USER,
        user_target(user),
        is_admin=user.is_admin,
    )
    await db.commit()
    await db.refresh(user)

    return user


@router.get("/me", response_model=UserRead)
async def get_me(
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    user = await get_active_user(db, current_user.user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if not user.nickname:
        user.nickname = user.name
        await db.commit()
        await db.refresh(user)
    return user


@router.patch("/me/nickname", response_model=UserRead)
async def update_my_nickname(
    payload: UserNicknameUpdate,
    request: Request = None,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    user = await get_active_user(db, current_user.user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    nickname = (payload.nickname or "").strip()
    if not nickname:
        nickname = user.name
    # Account names can be longer; they and the nickname kept as it is are allowed
    if len(nickname) > NICKNAME_MAX_LENGTH and nickname not in (
        user.name,
        user.nickname,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"暱稱超出 {NICKNAME_MAX_LENGTH} 字",
        )

    before = {"nickname": user.nickname}
    user.nickname = nickname
    if changes := list_changes(before, {"nickname": nickname}):
        await log_change(
            db,
            request,
            user.id,
            LogAction.UPDATE_USER,
            user_target(user),
            changes=changes,
        )
    await db.commit()
    await db.refresh(user)
    return user


def _user_fields(user: User) -> dict:
    """What the operation log compares before and after an edit."""
    return {"name": user.name, "email": user.email, "is_admin": user.is_admin}


@router.put("/admin/users/{user_id}", response_model=UserRead)
async def update_user(
    user_id: int,
    user_data: UserUpdate,
    request: Request = None,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Update a user (admin only)
    """
    result = await db.execute(
        select(User).where(User.id == user_id, User.deleted_at.is_(None))
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    if (
        current_user.user_id == user_id
        and user_data.is_admin is not None
        and user_data.is_admin != user.is_admin
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot change your own admin rights",
        )

    before = _user_fields(user)
    if user_data.name is not None:
        result = await db.execute(
            select(User).where(User.name == user_data.name, User.id != user_id)
        )
        if result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User with this name already exists",
            )
        user.name = user_data.name

    if user_data.email is not None:
        result = await db.execute(
            select(User).where(User.email == user_data.email, User.id != user_id)
        )
        if result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User with this email already exists",
            )
        user.email = user_data.email

    if user_data.password is not None:
        user.password_hash = await asyncio.to_thread(
            get_password_hash, user_data.password
        )

    if user_data.is_admin is not None:
        user.is_admin = user_data.is_admin

    changes = list_changes(before, _user_fields(user))
    if user_data.password is not None:
        # That it was changed, never a value
        changes.append({"field": "password"})
    if changes:
        await log_change(
            db,
            request,
            current_user.user_id,
            LogAction.UPDATE_USER,
            user_target(user),
            changes=changes,
        )
    await db.commit()
    await db.refresh(user)
    if user_data.password is not None:
        # Whoever knew the old password must sign in again
        await revoke_user_sessions(user_id)

    return user


@router.delete("/admin/users/{user_id}")
async def delete_user(
    user_id: int,
    request: Request = None,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Suspend a user (admin only). The account is kept so it can be restored,
    but it cannot log in (local or OAuth) and its existing tokens stop working.
    """
    if current_user.user_id == user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot suspend yourself"
        )
    result = await db.execute(
        select(User).where(User.id == user_id, User.deleted_at.is_(None))
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    user.deleted_at = datetime.now(UTC)
    # Restoring brings the account back as a regular user
    user.is_admin = False
    await log_change(
        db,
        request,
        current_user.user_id,
        LogAction.SUSPEND_USER,
        user_target(user),
    )
    await db.commit()
    # Restoring the account later must not bring old logins back
    await revoke_user_sessions(user_id)

    return {"detail": "User suspended successfully"}


@router.post("/admin/users/{user_id}/restore", response_model=UserRead)
async def restore_user(
    user_id: int,
    request: Request = None,
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Lift a suspension (admin only). The user comes back without admin rights.
    """
    result = await db.execute(
        select(User).where(User.id == user_id, User.deleted_at.is_not(None))
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Suspended user not found"
        )

    # Again, in case it failed when the account was suspended
    await revoke_user_sessions(user_id)
    user.deleted_at = None
    # Users deleted before suspensions existed may still carry is_admin
    user.is_admin = False
    await log_change(
        db,
        request,
        current_user.user_id,
        LogAction.RESTORE_USER,
        user_target(user),
    )
    await db.commit()
    await db.refresh(user)

    return user
