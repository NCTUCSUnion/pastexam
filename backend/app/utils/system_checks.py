"""Checks the parts of the site for the system status page (系統狀態).

The worker checks every hour and an admin can ask for a check. Details are shown to
admins as they are, so they never hold error texts, which can name hosts or logins.
"""

import asyncio
import hashlib
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from minio.credentials import Credentials
from minio.signer import sign_v4_s3
from sqlalchemy import delete, text
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.db import session as db_session
from app.models.models import (
    Archive,
    SystemCheck,
    SystemCheckDay,
    SystemCheckStatus,
    SystemIncident,
    SystemIncidentRead,
    SystemItemRead,
    SystemStatusRead,
)
from app.services.auth import GOOGLE_AUTHORIZE_URL
from app.utils.activity import TAIPEI
from app.utils.operation_log import taipei_day_start
from app.utils.redis import get_redis

logger = logging.getLogger(__name__)

OK = SystemCheckStatus.OK
UNREACHABLE = SystemCheckStatus.UNREACHABLE
ERROR = SystemCheckStatus.ERROR
DISABLED = SystemCheckStatus.DISABLED

TIMEOUT_SECONDS = 8
HISTORY_DAYS = 30
MAX_INCIDENTS = 20

# The worker writes the time here again and again while it runs
WORKER_SEEN_KEY = "worker:last_seen"
WORKER_SEEN_EVERY_SECONDS = 30
# Longer than a deploy leaves the site without a worker
WORKER_SILENCE = timedelta(minutes=3)

# Written by backup.sh when it is done: Unix time at which the backup started
BACKUP_KEY = "backup:last_success"
BACKUP_MAX_AGE = timedelta(days=8)
# ClamAV gets new signatures every day
SIGNATURES_MAX_AGE = timedelta(days=7)
MIN_FREE_STORAGE = 0.05

# When the database cannot be reached its trouble cannot be saved there
DATABASE_DOWN_KEY = "system:database_down_since"
# Arbitrary id: one save at a time, so that an incident is not opened twice
_SAVE_LOCK_ID = 7_319_2027


@dataclass(frozen=True)
class CheckResult:
    status: SystemCheckStatus
    detail: str
    # When the trouble began, if that is known better than by this check
    since: datetime | None = None


def _response_time(started: float) -> str:
    seconds = time.perf_counter() - started
    if seconds < 0.1:
        return f"回應時間 {max(round(seconds * 1000), 1)} 毫秒"
    return f"回應時間 {seconds:.1f} 秒"


def _format_day(value: datetime) -> str:
    return f"{value.astimezone(TAIPEI):%Y/%m/%d}"


async def _check_page(url: str) -> CheckResult:
    started = time.perf_counter()
    # The answer itself does not matter, nor where it redirects to
    async with (
        httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client,
        client.stream("GET", url) as response,
    ):
        if response.status_code >= 500:
            return CheckResult(ERROR, f"伺服器回應錯誤（HTTP {response.status_code}）")
    return CheckResult(OK, _response_time(started))


async def check_nycu_login() -> CheckResult:
    return await _check_page(settings.OAUTH_AUTHORIZE_URL)


async def check_google_login() -> CheckResult:
    if not settings.google_login_enabled:
        return CheckResult(DISABLED, "未設定")
    return await _check_page(GOOGLE_AUTHORIZE_URL)


async def check_database() -> CheckResult:
    async with db_session.AsyncSessionLocal() as db:
        started = time.perf_counter()
        await db.execute(text("SELECT 1"))
        return CheckResult(OK, _response_time(started))


def _sign_storage_request(method: str, url: str) -> dict:
    now = datetime.now(UTC)
    body_hash = hashlib.sha256(b"").hexdigest()
    return sign_v4_s3(
        method=method,
        url=urlsplit(url),
        region=settings.RUSTFS_REGION,
        headers={
            "Host": settings.RUSTFS_ENDPOINT,
            "x-amz-content-sha256": body_hash,
            "x-amz-date": f"{now:%Y%m%dT%H%M%SZ}",
        },
        credentials=Credentials(settings.RUSTFS_ACCESS_KEY, settings.RUSTFS_SECRET_KEY),
        content_sha256=body_hash,
        date=now,
    )


def _format_gigabytes(size: int) -> str:
    return f"{size / 1024**3:.0f} GB"


async def check_storage() -> CheckResult:
    base = f"http://{settings.RUSTFS_ENDPOINT}"
    bucket = f"{base}/{settings.RUSTFS_BUCKET_NAME}"
    # RustFS's own API: the space on the disks it stores files on
    info = f"{base}/rustfs/admin/v3/storageinfo"
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        started = time.perf_counter()
        response = await client.head(
            bucket, headers=_sign_storage_request("HEAD", bucket)
        )
        if response.status_code != 200:
            return CheckResult(ERROR, f"無法讀取檔案（HTTP {response.status_code}）")
        answered = _response_time(started)
        try:
            response = await client.get(info, headers=_sign_storage_request("GET", info))
            disks = response.raise_for_status().json()["info"]["disks"]
            used = sum(disk["usedspace"] for disk in disks)
            free = sum(disk["availspace"] for disk in disks)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            logger.warning("Storage does not tell how much space is left")
            return CheckResult(OK, answered)
    enough = free >= (used + free) * MIN_FREE_STORAGE
    return CheckResult(
        OK if enough else ERROR,
        f"已使用 {_format_gigabytes(used)}，剩餘 {_format_gigabytes(free)}",
    )


async def check_upload_processing() -> CheckResult:
    seen = await get_redis().get(WORKER_SEEN_KEY)
    seen_at = datetime.fromtimestamp(float(seen), UTC) if seen else None
    if seen_at is None or datetime.now(UTC) - seen_at > WORKER_SILENCE:
        return CheckResult(UNREACHABLE, "處理程式沒有回應", since=seen_at)
    async with db_session.AsyncSessionLocal() as db:
        waiting = await db.scalar(
            select(func.count())
            .select_from(Archive)
            .where(Archive.processed_at.is_(None), Archive.deleted_at.is_(None))
        )
    return CheckResult(OK, f"待處理 {waiting} 份")


async def check_virus_scan() -> CheckResult:
    if not settings.CLAMAV_HOST:
        return CheckResult(DISABLED, "未設定")
    reader, writer = await asyncio.open_connection(
        settings.CLAMAV_HOST, settings.CLAMAV_PORT
    )
    try:
        writer.write(b"zVERSION\0")
        await writer.drain()
        answer = (await reader.read(1024)).rstrip(b"\0").decode(errors="replace")
    finally:
        writer.close()
    # ClamAV 1.5.5/27866/Wed Dec 23 08:24:41 2026
    match = re.fullmatch(r"ClamAV [^/]+/\d+/(.+)", answer.strip())
    if not match:
        return CheckResult(ERROR, "沒有病毒碼")
    updated = datetime.strptime(match[1], "%a %b %d %H:%M:%S %Y").replace(tzinfo=UTC)
    current = datetime.now(UTC) - updated <= SIGNATURES_MAX_AGE
    return CheckResult(OK if current else ERROR, f"病毒碼更新於 {_format_day(updated)}")


async def check_backup() -> CheckResult:
    saved = await get_redis().get(BACKUP_KEY)
    if not saved:
        return CheckResult(DISABLED, "尚無備份紀錄")
    made_at = datetime.fromtimestamp(int(saved), UTC)
    current = datetime.now(UTC) - made_at <= BACKUP_MAX_AGE
    return CheckResult(
        OK if current else ERROR,
        f"上次備份於 {made_at.astimezone(TAIPEI):%Y/%m/%d %H:%M}",
    )


DATABASE = "database"
UPLOAD_PROCESSING = "upload_processing"
# In the order the page shows them
CHECKS: dict[str, Callable[[], Awaitable[CheckResult]]] = {
    "nycu_login": check_nycu_login,
    "google_login": check_google_login,
    DATABASE: check_database,
    "storage": check_storage,
    UPLOAD_PROCESSING: check_upload_processing,
    "virus_scan": check_virus_scan,
    "backup": check_backup,
}


async def run_check(item: str) -> CheckResult:
    try:
        return await asyncio.wait_for(CHECKS[item](), TIMEOUT_SECONDS)
    except (TimeoutError, httpx.TimeoutException):
        return CheckResult(UNREACHABLE, "逾時未回應")
    except Exception:
        logger.warning("System check %s failed", item, exc_info=True)
        return CheckResult(UNREACHABLE, "連線失敗")


async def run_checks() -> dict[str, CheckResult]:
    results = await asyncio.gather(*(run_check(item) for item in CHECKS))
    return dict(zip(CHECKS, results, strict=True))


async def save_results(
    db: AsyncSession, results: dict[str, CheckResult], now: datetime | None = None
) -> None:
    """Keep the results, and open or close the incidents they show."""
    now = now or datetime.now(UTC)
    today = now.astimezone(TAIPEI).date()
    await db.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _SAVE_LOCK_ID})
    for item, result in results.items():
        latest = {
            "status": result.status.value,
            "detail": result.detail,
            "checked_at": now,
        }
        await db.execute(
            insert(SystemCheck)
            .values(item=item, **latest)
            .on_conflict_do_update(index_elements=["item"], set_=latest)
        )
        if result.status != DISABLED:
            await db.execute(
                insert(SystemCheckDay)
                .values(item=item, day=today)
                .on_conflict_do_nothing()
            )
        incident = (
            await db.execute(
                select(SystemIncident).where(
                    SystemIncident.item == item, SystemIncident.ended_at.is_(None)
                )
            )
        ).scalar_one_or_none()
        in_trouble = result.status in (UNREACHABLE, ERROR)
        if in_trouble and incident is None:
            db.add(
                SystemIncident(
                    item=item,
                    status=result.status.value,
                    started_at=result.since or now,
                )
            )
        elif incident is not None and not in_trouble:
            incident.ended_at = now

    first_day = today - timedelta(days=HISTORY_DAYS - 1)
    await db.execute(delete(SystemCheckDay).where(SystemCheckDay.day < first_day))
    await db.execute(
        delete(SystemIncident).where(
            SystemIncident.ended_at < taipei_day_start(first_day)
        )
    )
    await db.commit()


async def check_system() -> None:
    """Run every check and keep the results."""
    results = await run_checks()
    redis = get_redis()
    if results[DATABASE].status != OK:
        # Nothing can be saved now; the next check that works adds the incident
        await redis.set(DATABASE_DOWN_KEY, time.time(), nx=True)
        return
    if down_since := await redis.getdel(DATABASE_DOWN_KEY):
        await _add_past_incident(DATABASE, float(down_since))
    async with db_session.AsyncSessionLocal() as db:
        await save_results(db, results)


async def _add_past_incident(item: str, started_at: float) -> None:
    """Record trouble that nobody could save while it went on and that is over now."""
    async with db_session.AsyncSessionLocal() as db:
        db.add(
            SystemIncident(
                item=item,
                status=UNREACHABLE.value,
                started_at=datetime.fromtimestamp(started_at, UTC),
                ended_at=datetime.now(UTC),
            )
        )
        await db.commit()


async def report_worker_alive() -> None:
    await get_redis().set(WORKER_SEEN_KEY, time.time())


async def report_worker_start() -> None:
    """Like report_worker_alive, and records the time without a worker before this."""
    now = time.time()
    seen = await get_redis().set(WORKER_SEEN_KEY, now, get=True)
    if not seen or now - float(seen) <= WORKER_SILENCE.total_seconds():
        return
    async with db_session.AsyncSessionLocal() as db:
        # Someone who looked at the page meanwhile had it recorded already
        known = await db.scalar(
            select(SystemIncident.id).where(
                SystemIncident.item == UPLOAD_PROCESSING,
                SystemIncident.ended_at.is_(None),
            )
        )
    if known is None:
        await _add_past_incident(UPLOAD_PROCESSING, float(seen))


async def read_status(db: AsyncSession, now: datetime | None = None) -> SystemStatusRead:
    now = now or datetime.now(UTC)
    # A dead worker checks nothing any more, itself included, so ask on every visit
    worker = await run_check(UPLOAD_PROCESSING)
    saved = await db.get(SystemCheck, UPLOAD_PROCESSING)
    if saved is None or saved.status != worker.status.value:
        await save_results(db, {UPLOAD_PROCESSING: worker}, now)

    checks = {
        check.item: check
        for check in (
            await db.execute(
                select(SystemCheck).execution_options(populate_existing=True)
            )
        ).scalars()
    }
    checked_days = {
        (row.item, row.day)
        for row in (await db.execute(select(SystemCheckDay))).scalars()
    }
    incidents = (
        (
            await db.execute(
                select(SystemIncident).order_by(SystemIncident.started_at.desc())
            )
        )
        .scalars()
        .all()
    )

    today = now.astimezone(TAIPEI).date()
    days = [today - timedelta(days=ago) for ago in reversed(range(HISTORY_DAYS))]

    def day_state(item: str, day) -> bool | None:
        start, end = taipei_day_start(day), taipei_day_start(day + timedelta(days=1))
        for incident in incidents:
            if (
                incident.item == item
                and incident.started_at < end
                and (incident.ended_at or now) >= start
            ):
                return False
        return True if (item, day) in checked_days else None

    def read_item(item: str) -> SystemItemRead:
        check = checks.get(item)
        live = item == UPLOAD_PROCESSING
        return SystemItemRead(
            item=item,
            status=worker.status if live else check and check.status,
            detail=worker.detail if live else check and check.detail,
            checked_at=now if live else check and check.checked_at,
            since=next(
                (
                    incident.started_at
                    for incident in incidents
                    if incident.item == item and incident.ended_at is None
                ),
                None,
            ),
            days=[day_state(item, day) for day in days],
        )

    return SystemStatusRead(
        items=[read_item(item) for item in CHECKS],
        incidents=[
            SystemIncidentRead.model_validate(incident)
            for incident in incidents[:MAX_INCIDENTS]
        ],
    )
