import asyncio
import os
import subprocess
import sys
import unicodedata
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

import yaml
from sqlalchemy import or_, text
from sqlmodel import func, select

from app.core.config import settings
from app.db.session import AsyncSessionLocal, engine
from app.models.models import Course, CourseCategory, Meme, User
from app.utils.auth import get_password_hash

SEED_DATA_PATH = Path(__file__).with_name("seed_data.yaml")
# Arbitrary id for the Postgres advisory lock guarding startup migrations
MIGRATION_LOCK_ID = 7_319_2026
# Set by the production image after it migrated and seeded before starting uvicorn,
# so the uvicorn workers skip it
SKIP_INIT_ENV = "SKIP_DB_INIT"


@asynccontextmanager
async def _migration_lock():
    """Let one uvicorn worker migrate at a time; the others wait and then find
    the database already at head."""
    async with engine.connect() as conn:
        await conn.execute(
            text("SELECT pg_advisory_lock(:id)"), {"id": MIGRATION_LOCK_ID}
        )
        try:
            yield
        finally:
            await conn.execute(
                text("SELECT pg_advisory_unlock(:id)"), {"id": MIGRATION_LOCK_ID}
            )


@lru_cache(maxsize=1)
def load_seed_data():
    with SEED_DATA_PATH.open(encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


async def _run_migrations():
    # Run Alembic migrations instead of create_all. Use this interpreter directly:
    # `uv run` would first sync the environment, which installs the dev group from
    # PyPI in the production image (and fails when PyPI is unreachable)
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        # Flush so the result shows up in the container log right away
        print("Database migrations applied successfully", flush=True)
        return

    if "Can't locate revision" in result.stderr:
        # The database was migrated by a newer release, e.g. after rolling back
        print(
            "Database is at a newer revision than this release; "
            "skipping migrations:\n" + result.stderr,
            flush=True,
        )
        return

    # Refuse to start on a schema that does not match the code
    raise RuntimeError(f"Alembic migration failed:\n{result.stderr}")


async def init_db():
    """Called on app startup."""
    if os.environ.get(SKIP_INIT_ENV) == "1":
        # Already done once for the container (python -m app.db.init_db)
        return
    await migrate_and_seed()


async def migrate_and_seed():
    # The lock keeps concurrent starters (several uvicorn workers, or the old and new
    # container during a deploy) from migrating or seeding at the same time
    async with _migration_lock():
        await _run_migrations()
        await _seed_initial_data()


async def _seed_initial_data():
    async with AsyncSessionLocal() as session:
        # Only create the default admin once. An existing account (even renamed,
        # or suspended by an admin) is left alone so restarts never reset its
        # password or lift a suspension.
        result = await session.execute(
            select(User.id)
            .where(
                or_(
                    User.name == settings.DEFAULT_ADMIN_NAME,
                    User.email == settings.DEFAULT_ADMIN_EMAIL,
                )
            )
            .limit(1)
        )
        if result.scalar_one_or_none() is None:
            admin_user = User(
                name=settings.DEFAULT_ADMIN_NAME,
                email=settings.DEFAULT_ADMIN_EMAIL,
                password_hash=get_password_hash(settings.DEFAULT_ADMIN_PASSWORD),
                is_local=True,
                is_admin=True,
            )
            session.add(admin_user)
            await session.commit()
            await session.refresh(admin_user)

        result = await session.execute(select(func.count()).select_from(Course))
        count = result.scalar()
        if count == 0:
            seed_data = load_seed_data()
            initial_courses = [
                Course(
                    name=unicodedata.normalize("NFKC", course["name"]),
                    category=CourseCategory[course["category"]],
                )
                for course in seed_data.get("courses", [])
            ]
            session.add_all(initial_courses)
            await session.commit()

        result = await session.execute(select(func.count()).select_from(Meme))
        count = result.scalar()
        if count == 0:
            seed_data = load_seed_data()
            initial_memes = [
                Meme(
                    content=meme["content"],
                    language=meme["language"],
                )
                for meme in seed_data.get("memes", [])
            ]
            session.add_all(initial_memes)
            await session.commit()


async def get_session():
    """
    Database dependency for FastAPI endpoints.
    """
    async with AsyncSessionLocal() as session:
        yield session


async def _main():
    try:
        await migrate_and_seed()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    # Run once before uvicorn starts (see the backend Dockerfile)
    asyncio.run(_main())
