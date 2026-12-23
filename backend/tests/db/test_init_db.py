import asyncio
import subprocess
import sys
from contextlib import asynccontextmanager

import pytest

from app.core.config import settings
from app.db import init_db
from app.models.models import Course, CourseCategory, Meme, User


@asynccontextmanager
async def _no_lock():
    yield


class FakeScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value

    def scalar(self):
        return self._value


class FakeSession:
    def __init__(self, admin_exists=False, course_count=0, meme_count=0):
        self.admin = (
            User(
                name=settings.DEFAULT_ADMIN_NAME,
                email=settings.DEFAULT_ADMIN_EMAIL,
            )
            if admin_exists
            else None
        )
        self.course_count = course_count
        self.meme_count = meme_count
        self.added_courses: list[Course] = []
        self.added_memes: list[Meme] = []
        self.execute_step = 0
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def execute(self, _query):
        if self.execute_step == 0:
            self.execute_step += 1
            return FakeScalarResult(self.admin)
        if self.execute_step == 1:
            self.execute_step += 1
            return FakeScalarResult(self.course_count)
        if self.execute_step == 2:
            self.execute_step += 1
            return FakeScalarResult(self.meme_count)
        raise AssertionError("Unexpected execute call")

    def add(self, obj):
        if isinstance(obj, User):
            self.admin = obj

    def add_all(self, objs):
        for obj in objs:
            if isinstance(obj, Course):
                self.added_courses.append(obj)
            elif isinstance(obj, Meme):
                self.added_memes.append(obj)

    async def commit(self):
        self.commits += 1

    async def refresh(self, _obj):
        return None


@pytest.mark.asyncio
async def test_init_db_creates_admin_and_seeds(monkeypatch):
    original_loader = init_db.load_seed_data
    original_loader.cache_clear()

    seed_payload = {
        "courses": [
            {
                "name": "Seed Course A",
                "category": CourseCategory.GENERAL.name,
            },
            {
                "name": "Seed Course B",
                "category": CourseCategory.GRADUATE.name,
            },
        ],
        "memes": [
            {"content": "Study hard!", "language": "en"},
        ],
    }

    class Result:
        returncode = 0
        stdout = ""
        stderr = ""

    fake_session = FakeSession()

    @asynccontextmanager
    async def fake_session_factory():
        async with fake_session:
            yield fake_session

    monkeypatch.setattr(init_db, "_migration_lock", _no_lock)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: Result(),
    )
    monkeypatch.setattr(
        init_db,
        "load_seed_data",
        lambda: seed_payload,
        raising=False,
    )
    monkeypatch.setattr(
        init_db,
        "AsyncSessionLocal",
        lambda: fake_session_factory(),
        raising=False,
    )

    await init_db.init_db()

    assert fake_session.admin is not None
    assert fake_session.admin.email == settings.DEFAULT_ADMIN_EMAIL
    assert len(fake_session.added_courses) == 2
    assert {course.name for course in fake_session.added_courses} == {
        "Seed Course A",
        "Seed Course B",
    }
    assert len(fake_session.added_memes) == 1
    assert fake_session.added_memes[0].content == "Study hard!"

    original_loader.cache_clear()


def _patch_init_db(monkeypatch, *, returncode, stderr, fake_session):
    class Result:
        stdout = ""

    Result.returncode = returncode
    Result.stderr = stderr

    @asynccontextmanager
    async def fake_session_factory():
        async with fake_session:
            yield fake_session

    monkeypatch.setattr(init_db, "_migration_lock", _no_lock)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: Result())
    monkeypatch.setattr(
        init_db, "load_seed_data", lambda: {"courses": [], "memes": []}, raising=False
    )
    monkeypatch.setattr(
        init_db, "AsyncSessionLocal", lambda: fake_session_factory(), raising=False
    )


@pytest.mark.asyncio
async def test_init_db_refuses_to_start_when_migration_fails(monkeypatch):
    init_db.load_seed_data.cache_clear()
    fake_session = FakeSession(admin_exists=True, course_count=1, meme_count=1)
    _patch_init_db(
        monkeypatch, returncode=1, stderr="relation already exists", fake_session=fake_session
    )

    with pytest.raises(RuntimeError, match="relation already exists"):
        await init_db.init_db()


@pytest.mark.asyncio
async def test_init_db_starts_when_database_is_newer_than_the_code(monkeypatch):
    init_db.load_seed_data.cache_clear()
    fake_session = FakeSession(admin_exists=True, course_count=1, meme_count=1)
    _patch_init_db(
        monkeypatch,
        returncode=1,
        stderr="Can't locate revision identified by 'ffffffffffff'",
        fake_session=fake_session,
    )

    # A rollback to an older release must still boot
    await init_db.init_db()


@pytest.mark.asyncio
async def test_migration_lock_lets_one_worker_migrate_at_a_time(monkeypatch):
    from app.db import session as db_session

    # Use the per-test engine from conftest
    monkeypatch.setattr(init_db, "engine", db_session.engine)
    events: list[str] = []

    async def migrate(name: str):
        async with init_db._migration_lock():
            events.append(f"{name}-start")
            await asyncio.sleep(0.2)
            events.append(f"{name}-end")

    await asyncio.gather(migrate("a"), migrate("b"))

    # The second worker only starts after the first one released the lock
    assert events[0].endswith("-start") and events[1].endswith("-end")
    assert events[0][0] == events[1][0]
    assert events[2][0] == events[3][0] != events[0][0]


@pytest.mark.asyncio
async def test_init_db_seeds_while_holding_the_migration_lock(monkeypatch):
    events: list[str] = []

    @asynccontextmanager
    async def recording_lock():
        events.append("lock")
        yield
        events.append("unlock")

    async def migrate():
        events.append("migrate")

    async def seed():
        events.append("seed")

    monkeypatch.setattr(init_db, "_migration_lock", recording_lock)
    monkeypatch.setattr(init_db, "_run_migrations", migrate)
    monkeypatch.setattr(init_db, "_seed_initial_data", seed)

    await init_db.init_db()

    # Other workers wait at the lock until the data is seeded
    assert events == ["lock", "migrate", "seed", "unlock"]


@pytest.mark.asyncio
async def test_seed_leaves_renamed_or_suspended_default_admin_alone(
    monkeypatch, session_maker
):
    from datetime import UTC, datetime

    from sqlmodel import select

    monkeypatch.setattr(init_db, "AsyncSessionLocal", session_maker)
    monkeypatch.setattr(init_db, "load_seed_data", lambda: {"courses": [], "memes": []})

    async with session_maker() as session:
        admin = (
            await session.execute(
                select(User).where(User.email == settings.DEFAULT_ADMIN_EMAIL)
            )
        ).scalar_one_or_none()
        created_here = admin is None
        if created_here:
            admin = User(
                name=settings.DEFAULT_ADMIN_NAME,
                email=settings.DEFAULT_ADMIN_EMAIL,
                password_hash="original-hash",
                is_local=True,
                is_admin=True,
            )
            session.add(admin)
            await session.commit()
            await session.refresh(admin)
        original = (admin.name, admin.password_hash, admin.deleted_at)
        admin.name = f"{settings.DEFAULT_ADMIN_NAME}-renamed"
        admin.deleted_at = datetime.now(UTC)
        await session.commit()
        admin_id = admin.id

    try:
        await init_db._seed_initial_data()

        async with session_maker() as session:
            same_name = (
                await session.execute(
                    select(User).where(User.name == settings.DEFAULT_ADMIN_NAME)
                )
            ).scalar_one_or_none()
            assert same_name is None
            admin = await session.get(User, admin_id)
            assert admin.deleted_at is not None
            assert admin.password_hash == original[1]
    finally:
        async with session_maker() as session:
            admin = await session.get(User, admin_id)
            if created_here:
                await session.delete(admin)
            else:
                admin.name, admin.password_hash, admin.deleted_at = original
            await session.commit()


@pytest.mark.asyncio
async def test_migrations_run_without_uv(monkeypatch):
    calls = []

    class Result:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return Result()

    monkeypatch.setattr(subprocess, "run", fake_run)

    await init_db._run_migrations()

    # `uv run` would sync the dev group from PyPI inside the production image
    assert calls == [[sys.executable, "-m", "alembic", "upgrade", "head"]]


@pytest.mark.asyncio
async def test_init_db_skips_when_the_container_already_ran_it(monkeypatch):
    events: list[str] = []

    async def migrate_and_seed():
        events.append("migrate_and_seed")

    monkeypatch.setattr(init_db, "migrate_and_seed", migrate_and_seed)

    monkeypatch.setenv("SKIP_DB_INIT", "1")
    await init_db.init_db()
    assert events == []

    monkeypatch.delenv("SKIP_DB_INIT")
    await init_db.init_db()
    assert events == ["migrate_and_seed"]
