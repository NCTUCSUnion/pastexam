from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from app.api.api import api_router
from app.core.config import settings
from app.db.init_db import init_db
from app.utils.cookies import session_cookie_options
from app.utils.discussion_hub import discussion_hub

app = FastAPI(title="Past Exam API", docs_url=None, redoc_url=None)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.SECRET_KEY,
    max_age=3600,
    **session_cookie_options(),
)

app.include_router(api_router)


@app.on_event("startup")
async def on_startup():
    await init_db()


@app.on_event("shutdown")
async def on_shutdown():
    await discussion_hub.close()
