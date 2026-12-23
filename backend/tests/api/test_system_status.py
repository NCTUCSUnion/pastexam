import asyncio
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import delete, select

from app import worker
from app.core.config import settings
from app.main import app
from app.models.models import (
    SystemCheck,
    SystemCheckDay,
    SystemIncident,
    UserRoles,
)
from app.utils import system_checks
from app.utils.auth import get_current_user
from app.utils.rate_limit import KEY_PREFIX
from app.utils.redis import get_redis
from app.utils.system_checks import (
    BACKUP_KEY,
    CHECKS,
    DATABASE_DOWN_KEY,
    DISABLED,
    ERROR,
    OK,
    UNREACHABLE,
    WORKER_SEEN_KEY,
    CheckResult,
    check_system,
    run_check,
    save_results,
)

FINE = CheckResult(OK, "回應時間 3 毫秒")
SILENT = CheckResult(UNREACHABLE, "逾時未回應")
# 14:20 in Taiwan
NOW = datetime(2026, 12, 23, 6, 20, tzinfo=UTC)


@pytest.fixture(autouse=True)
async def nothing_checked(session_maker):
    keys = (
        BACKUP_KEY,
        DATABASE_DOWN_KEY,
        WORKER_SEEN_KEY,
        f"{KEY_PREFIX}system-check",
    )

    async def clean():
        await get_redis().delete(*keys)
        async with session_maker() as session:
            for table in (SystemCheck, SystemCheckDay, SystemIncident):
                await session.execute(delete(table))
            await session.commit()

    await clean()
    yield
    app.dependency_overrides.pop(get_current_user, None)
    await clean()


@pytest.fixture
def results(monkeypatch):
    """The fake checks and what they answer; everything is fine at first."""
    answers = dict.fromkeys(CHECKS, FINE)

    def fake(item):
        async def check():
            if isinstance(answers[item], Exception):
                raise answers[item]
            return answers[item]

        return check

    for item in CHECKS:
        monkeypatch.setitem(CHECKS, item, fake(item))
    return answers


@pytest.fixture
async def admin(make_user):
    user = await make_user(is_admin=True)
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=user.id, is_admin=True
    )
    return user


async def _incidents(session_maker) -> list[SystemIncident]:
    async with session_maker() as session:
        rows = await session.execute(
            select(SystemIncident).order_by(SystemIncident.started_at)
        )
        return rows.scalars().all()


async def test_only_admins(client, make_user):
    user = await make_user()
    assert (await client.get("/system-status")).status_code in (401, 403)
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=user.id, is_admin=False
    )
    assert (await client.get("/system-status")).status_code == 403
    assert (await client.post("/system-status/check")).status_code == 403


async def test_checking_now(client, admin, results, monkeypatch):
    results["nycu_login"] = SILENT
    results["google_login"] = CheckResult(DISABLED, "未設定")
    results["storage"] = RuntimeError("http://admin:hunter2@rustfs:9000 refused")

    before = (await client.get("/system-status")).json()
    # Only what is judged on every visit is known already
    assert [item["item"] for item in before["items"] if item["status"]] == [
        "upload_processing"
    ]
    response = await client.post("/system-status/check")

    status = response.json()
    items = {item["item"]: item for item in status["items"]}
    assert list(items) == list(CHECKS)
    assert items["nycu_login"]["status"] == "unreachable"
    assert items["nycu_login"]["since"] == items["nycu_login"]["checked_at"]
    assert items["nycu_login"]["days"] == [None] * 29 + [False]
    assert items["google_login"]["days"] == [None] * 30
    assert items["database"]["days"] == [None] * 29 + [True]
    assert items["database"]["detail"] == "回應時間 3 毫秒"
    # Not a word of the error
    assert items["storage"]["detail"] == "連線失敗"
    assert "hunter2" not in response.text
    assert {i["item"]: i["ended_at"] for i in status["incidents"]} == {
        "nycu_login": None,
        "storage": None,
    }

    monkeypatch.setattr("app.api.services.system_status.CHECKS_PER_MINUTE", 1)
    response = await client.post("/system-status/check")
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


async def test_checks_run_together_and_give_up(results, monkeypatch):
    monkeypatch.setattr(system_checks, "TIMEOUT_SECONDS", 0.2)

    async def hang():
        await asyncio.sleep(60)

    for item in CHECKS:
        monkeypatch.setitem(CHECKS, item, hang)
    started = time.perf_counter()
    answers = await system_checks.run_checks()
    assert time.perf_counter() - started < 1
    assert set(answers.values()) == {SILENT}


async def test_an_incident_lasts_until_the_next_good_check(session_maker):
    async with session_maker() as session:
        for minutes, result in ((0, SILENT), (5, SILENT), (18, FINE), (20, FINE)):
            now = NOW + timedelta(minutes=minutes)
            await save_results(session, {"nycu_login": result}, now)
        later = NOW + timedelta(hours=1)
        await save_results(session, {"nycu_login": CheckResult(ERROR, "x")}, later)

    first, second = await _incidents(session_maker)
    assert first.started_at == NOW
    assert first.ended_at - first.started_at == timedelta(minutes=18)
    assert (first.status, second.status) == ("unreachable", "error")
    assert (second.started_at, second.ended_at) == (later, None)


async def test_two_checks_at_once_open_one_incident(session_maker):
    async def save():
        async with session_maker() as session:
            await save_results(session, {"nycu_login": SILENT})

    await asyncio.gather(*(save() for _ in range(4)))
    assert len(await _incidents(session_maker)) == 1


async def test_a_day_is_red_when_anything_was_wrong(session_maker, results):
    async with session_maker() as session:
        for days_ago, result in ((3, FINE), (2, SILENT), (2, FINE), (0, FINE)):
            now = NOW - timedelta(days=days_ago)
            await save_results(session, {"nycu_login": result}, now)
        status = await system_checks.read_status(session, NOW)
    [nycu] = [item for item in status.items if item.item == "nycu_login"]
    assert nycu.days[-4:] == [True, False, None, True]
    assert nycu.since is None


async def test_old_results_are_deleted(session_maker):
    long_ago = NOW - timedelta(days=30)
    async with session_maker() as session:
        await save_results(session, {"backup": SILENT, "storage": SILENT}, long_ago)
        end = long_ago + timedelta(minutes=5)
        await save_results(session, {"backup": FINE}, end)
        await save_results(session, {"backup": FINE}, NOW)
        days = (await session.execute(select(SystemCheckDay))).scalars().all()
    assert [day.day.isoformat() for day in days] == ["2026-12-23"]
    # Trouble that is not over yet stays, however old it is
    assert [incident.item for incident in await _incidents(session_maker)] == [
        "storage"
    ]


async def test_a_dead_worker_is_noticed_when_the_page_is_read(
    client, admin, session_maker, make_user
):
    seen_at = datetime.now(UTC) - timedelta(minutes=10)
    await get_redis().set(WORKER_SEEN_KEY, seen_at.timestamp())

    async def read():
        status = (await client.get("/system-status")).json()
        [item] = [i for i in status["items"] if i["item"] == "upload_processing"]
        return item

    item = await read()
    assert (item["status"], item["detail"]) == ("unreachable", "處理程式沒有回應")
    since = datetime.fromisoformat(item["since"])
    assert abs(since - seen_at) < timedelta(seconds=1)
    await read()
    assert len(await _incidents(session_maker)) == 1

    await system_checks.report_worker_start()
    item = await read()
    assert item["status"] == "ok"
    assert item["detail"].startswith("待處理 ")
    [incident] = await _incidents(session_maker)
    assert incident.ended_at is not None


async def test_the_worker_reports_that_it_runs(session_maker, monkeypatch):
    monkeypatch.setattr(worker, "WORKER_SEEN_EVERY_SECONDS", 0.01)
    # Nobody looked at the page while there was no worker
    down_since = datetime.now(UTC) - timedelta(hours=5)
    await get_redis().set(WORKER_SEEN_KEY, down_since.timestamp())
    ctx = {}
    await worker.start_reporting(ctx)
    try:
        first = await get_redis().get(WORKER_SEEN_KEY)
        await asyncio.sleep(0.1)
        assert float(await get_redis().get(WORKER_SEEN_KEY)) > float(first)
    finally:
        await worker.stop_reporting(ctx)
    [incident] = await _incidents(session_maker)
    assert incident.item == "upload_processing"
    assert incident.ended_at - incident.started_at > timedelta(hours=4)


async def test_database_trouble_is_recorded_once_it_is_over(session_maker, results):
    results["database"] = SILENT
    await check_system()
    await check_system()
    assert await _incidents(session_maker) == []
    results["database"] = FINE
    await check_system()
    [incident] = await _incidents(session_maker)
    assert incident.item == "database"
    assert incident.ended_at is not None
    assert await get_redis().get(DATABASE_DOWN_KEY) is None


# The checks themselves


def _answer(monkeypatch, handler):
    client = httpx.AsyncClient
    monkeypatch.setattr(
        system_checks.httpx,
        "AsyncClient",
        lambda **options: client(transport=httpx.MockTransport(handler), **options),
    )


@pytest.mark.parametrize(
    ("answer", "status", "detail"),
    [
        (302, "ok", "回應時間"),
        (400, "ok", "回應時間"),
        (503, "error", "HTTP 503"),
        (httpx.ConnectTimeout("id.nycu.edu.tw"), "unreachable", "逾時未回應"),
        (httpx.ConnectError("id.nycu.edu.tw"), "unreachable", "連線失敗"),
    ],
)
async def test_login_servers(monkeypatch, answer, status, detail):
    asked = []

    def handler(request):
        asked.append(str(request.url))
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, headers={"location": "https://elsewhere.test"})

    _answer(monkeypatch, handler)
    result = await run_check("nycu_login")
    assert result.status == status
    assert detail in result.detail
    assert "id.nycu.edu.tw" not in result.detail
    assert asked == [settings.OAUTH_AUTHORIZE_URL]

    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    assert (await run_check("google_login")).status == "disabled"
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "secret")
    assert (await run_check("google_login")).status == status


async def test_storage(monkeypatch):
    gigabyte = 1024**3
    space = {"usedspace": 26 * gigabyte, "availspace": 24 * gigabyte}
    answers = {"HEAD": 200, "GET": 200}

    def handler(request):
        assert request.headers["authorization"].startswith("AWS4-HMAC-SHA256")
        return httpx.Response(
            answers[request.method], json={"info": {"disks": [space]}}
        )

    _answer(monkeypatch, handler)
    result = await run_check("storage")
    assert result == CheckResult(OK, "已使用 26 GB，剩餘 24 GB")
    space["availspace"] = gigabyte
    assert (await run_check("storage")).status == ERROR
    answers["GET"] = 403
    result = await run_check("storage")
    assert result.status == OK
    assert result.detail.startswith("回應時間")
    answers["HEAD"] = 404
    assert (await run_check("storage")).status == ERROR


async def test_database():
    result = await run_check("database")
    assert result.status == OK
    assert result.detail.startswith("回應時間")


async def test_virus_scan(monkeypatch):
    monkeypatch.setattr(settings, "CLAMAV_HOST", "")
    assert (await run_check("virus_scan")).status == DISABLED

    answer = {}

    async def clamav(reader, writer):
        assert await reader.readuntil(b"\0") == b"zVERSION\0"
        writer.write(answer["text"].encode() + b"\0")
        writer.close()

    server = await asyncio.start_server(clamav, "127.0.0.1", 0)
    monkeypatch.setattr(settings, "CLAMAV_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "CLAMAV_PORT", server.sockets[0].getsockname()[1])
    async with server:
        updated = datetime.now(UTC) - timedelta(days=1)
        answer["text"] = f"ClamAV 1.5.5/27866/{updated:%a %b %d %H:%M:%S %Y}"
        result = await run_check("virus_scan")
        assert result.status == OK
        day = updated.astimezone(system_checks.TAIPEI)
        assert result.detail == f"病毒碼更新於 {day:%Y/%m/%d}"

        answer["text"] = "ClamAV 1.5.5/20000/Wed Dec 23 08:24:41 2020"
        assert (await run_check("virus_scan")).status == ERROR
        answer["text"] = "ClamAV 1.5.5"
        assert (await run_check("virus_scan")).detail == "沒有病毒碼"
    assert (await run_check("virus_scan")).status == UNREACHABLE


async def test_backup():
    assert (await run_check("backup")).status == DISABLED
    made_at = datetime.now(UTC) - timedelta(hours=9)
    await get_redis().set(BACKUP_KEY, int(made_at.timestamp()))
    result = await run_check("backup")
    assert result.status == OK
    local = made_at.astimezone(system_checks.TAIPEI)
    assert result.detail == f"上次備份於 {local:%Y/%m/%d %H:%M}"
    await get_redis().set(BACKUP_KEY, int(time.time()) - 9 * 24 * 60 * 60)
    assert (await run_check("backup")).status == ERROR
