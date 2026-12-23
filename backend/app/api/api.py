from fastapi import APIRouter

from app.api.services import (
    archives,
    attachments,
    auth,
    courses,
    meme,
    my_archives,
    notifications,
    operation_logs,
    push,
    reports,
    statistics,
    system_status,
    users,
)

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(courses.router, prefix="/courses", tags=["courses"])
api_router.include_router(attachments.router, prefix="/courses", tags=["archives"])
api_router.include_router(
    attachments.waiting_router, prefix="/attachments", tags=["archives"]
)
api_router.include_router(archives.router, prefix="/archives", tags=["archives"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(my_archives.router, prefix="/users/me", tags=["archives"])
api_router.include_router(meme.router, tags=["meme"])
api_router.include_router(statistics.router, tags=["statistics"])
api_router.include_router(
    notifications.router, prefix="/notifications", tags=["notifications"]
)
api_router.include_router(reports.router, prefix="/reports", tags=["reports"])
api_router.include_router(push.router, prefix="/push", tags=["push"])
api_router.include_router(
    operation_logs.router, prefix="/operation-logs", tags=["operation-logs"]
)
api_router.include_router(
    system_status.router, prefix="/system-status", tags=["system-status"]
)
