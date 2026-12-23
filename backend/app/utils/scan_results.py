"""What the operation log says about each file of an upload."""

import json
import logging

from fastapi import Request

from app.core.config import settings
from app.models.models import ArchiveAttachment, LogAction
from app.utils.operation_log import (
    Target,
    clean_text,
    update_log_details,
    write_log,
)
from app.utils.redis import get_redis

logger = logging.getLogger(__name__)

PASSED = "passed"
FAILED = "failed"
# Refused before the scan, or there is no virus scanner
UNSCANNED = "unscanned"

# The page sends the files of one upload one after the other
_UPLOAD_LIFETIME_SECONDS = 60 * 60


def scan_result(name: str, size: int, *, attachment: bool = False) -> dict:
    return {
        "name": clean_text(name),
        "size": size,
        "attachment": attachment,
        "result": UNSCANNED,
    }


def scan_verdict() -> str:
    """The result for a file in which nothing was found."""
    return PASSED if settings.CLAMAV_HOST else UNSCANNED


def scanned_attachments(attachments: list[ArchiveAttachment]) -> list[dict]:
    """Attachments are only stored once they passed."""
    return [
        scan_result(item.name, item.size, attachment=True) | {"result": scan_verdict()}
        for item in attachments
    ]


async def log_attachment(
    request: Request | None,
    user_id: int,
    upload_key: str | None,
    scan: dict,
    action: LogAction | None = None,
    target: Target | None = None,
) -> None:
    """Record a refused attachment (one with an `action`); never raises.

    Attachments are sent before the exam, one request each. Those with the same
    `upload_key` share one record, which also lists the files that passed.
    """
    if upload_key is None:
        files, record_id = [scan], None
    else:
        key = f"upload-files:{user_id}:{upload_key}"
        try:
            saved = await get_redis().get(key)
        except Exception:
            logger.warning("Failed to read the files of an upload", exc_info=True)
            saved = None
        files, record_id = json.loads(saved) if saved else ([], None)
        files.append(scan)

    reason = next((file["reason"] for file in files if "reason" in file), None)
    if record_id is not None:
        await update_log_details(record_id, {"reason": reason, "files": files})
    elif action is not None:
        record_id = await write_log(
            request,
            action,
            user_id=user_id,
            target=target,
            success=False,
            reason=reason,
            files=files,
        )

    if upload_key is not None:
        try:
            await get_redis().set(
                key, json.dumps([files, record_id]), ex=_UPLOAD_LIFETIME_SECONDS
            )
        except Exception:
            logger.warning("Failed to keep the files of an upload", exc_info=True)
