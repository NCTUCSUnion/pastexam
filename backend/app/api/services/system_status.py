from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.session import get_session
from app.models.models import SystemStatusRead, UserRoles
from app.utils.auth import require_admin
from app.utils.rate_limit import hit
from app.utils.system_checks import check_system, read_status

router = APIRouter()

CHECKS_PER_MINUTE = 5


@router.get("", response_model=SystemStatusRead)
async def get_system_status(
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    The latest check of every part of the site and its last 30 days (admin only)
    """
    return await read_status(db)


@router.post("/check", response_model=SystemStatusRead)
async def check_system_now(
    current_user: UserRoles = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """
    Check every part of the site now (admin only)
    """
    # One count for all admins: each check asks the login servers
    retry_after = await hit("system-check", CHECKS_PER_MINUTE, 60)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many checks, please try again later",
            headers={"Retry-After": str(retry_after)},
        )
    # Give the connection back while the checks wait for others
    await db.rollback()
    await check_system()
    return await read_status(db)
