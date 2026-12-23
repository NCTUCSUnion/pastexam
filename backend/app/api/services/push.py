from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.models.models import (
    Course,
    CourseInfo,
    CourseSubscription,
    PushDevice,
    PushDeviceSave,
    PushState,
    PushStateRequest,
    PushSubscription,
    PushType,
    UserRoles,
)
from app.utils.auth import get_current_user
from app.utils.push import check_endpoint, check_keys, public_key
from app.utils.rate_limit import hit

router = APIRouter()

MAX_DEVICES_PER_USER = 20


# Endpoints are sent in request bodies, since access logs contain URLs
@router.post("/state", response_model=PushState)
async def get_push_state(
    body: PushStateRequest,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    What the user is notified of, on the browser that asks and by course
    """
    preferences = None
    if body.endpoint:
        muted = await db.scalar(
            select(PushSubscription.muted_types).where(
                PushSubscription.endpoint == body.endpoint,
                PushSubscription.user_id == current_user.user_id,
            )
        )
        if muted is not None:
            preferences = {kind: kind.value not in muted for kind in PushType}
    courses = await db.execute(
        select(Course.id, Course.name)
        .join(CourseSubscription, CourseSubscription.course_id == Course.id)
        .where(
            CourseSubscription.user_id == current_user.user_id,
            Course.deleted_at.is_(None),
        )
        .order_by(Course.name)
    )
    return PushState(
        public_key=public_key(),
        preferences=preferences,
        courses=[CourseInfo.model_validate(course) for course in courses],
    )


@router.put("/device", status_code=status.HTTP_204_NO_CONTENT)
async def save_push_device(
    body: PushDeviceSave,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Notify the user on a browser, or change what of. A browser that notified another
    user until now only notifies this one from then on.
    """
    if not settings.push_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Push notifications are disabled",
        )
    retry_after = await hit(
        f"push-device:{current_user.user_id}",
        settings.PUSH_DEVICE_LIMIT_PER_HOUR,
        60 * 60,
    )
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many changes, please try again later",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        check_endpoint(body.endpoint)
        check_keys(body.keys.p256dh, body.keys.auth)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unsupported push subscription",
        )

    user_id = current_user.user_id
    await db.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint,
            PushSubscription.user_id != user_id,
        )
    )
    values = {
        "user_id": user_id,
        "p256dh": body.keys.p256dh,
        "auth": body.keys.auth,
        "muted_types": [kind.value for kind, on in body.preferences.items() if not on],
    }
    await db.execute(
        insert(PushSubscription)
        .values(endpoint=body.endpoint, **values)
        .on_conflict_do_update(index_elements=["endpoint"], set_=values)
    )
    # Beyond the limit the oldest go: they are the likeliest to be out of use
    newest = (
        select(PushSubscription.id)
        .where(PushSubscription.user_id == user_id)
        .order_by(PushSubscription.id.desc())
        .limit(MAX_DEVICES_PER_USER)
    )
    await db.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user_id, PushSubscription.id.not_in(newest)
        )
    )
    await db.commit()


@router.post("/device/remove", status_code=status.HTTP_204_NO_CONTENT)
async def remove_push_device(
    body: PushDevice,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Stop notifying the user on a browser
    """
    await db.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint,
            PushSubscription.user_id == current_user.user_id,
        )
    )
    await db.commit()


@router.put("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
async def subscribe_to_course(
    course_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Notify the user of new archives in a course
    """
    course = await db.get(Course, course_id)
    if course is None or course.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Course not found"
        )
    await db.execute(
        insert(CourseSubscription)
        .values(user_id=current_user.user_id, course_id=course_id)
        .on_conflict_do_nothing()
    )
    await db.commit()


@router.delete("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unsubscribe_from_course(
    course_id: int,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    Stop notifying the user of new archives in a course
    """
    await db.execute(
        delete(CourseSubscription).where(
            CourseSubscription.course_id == course_id,
            CourseSubscription.user_id == current_user.user_id,
        )
    )
    await db.commit()
