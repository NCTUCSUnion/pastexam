from fastapi import APIRouter, Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.session import get_session
from app.models.models import SystemStatusRead, UserRoles
from app.utils.auth import require_admin
from app.utils.rate_limit import limit_requests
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
    await limit_requests(
        "system-check", CHECKS_PER_MINUTE, 60, "Too many checks, please try again later"
    )
    # Give the connection back while the checks wait for others
    await db.rollback()
    await check_system()
    return await read_status(db)
