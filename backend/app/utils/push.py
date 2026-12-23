"""Web Push: checking what browsers register, and sending to the push services.

Which devices get a message is decided in app/worker.py, which also does the sending.
"""

import asyncio
import json
import logging
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass

import http_ece
import httpx
from cryptography.hazmat.primitives.asymmetric import ec

from app.core.config import settings
from app.utils.vapid import (
    authorization,
    b64url_decode,
    encode_public_key,
    load_private_key,
)

logger = logging.getLogger(__name__)

# httpx logs every request with its URL, and an endpoint must not end up in a log
logging.getLogger("httpx").setLevel(logging.WARNING)

# The push services of Chrome and Edge, Firefox, Windows and Safari. The server sends
# requests to the endpoints users give it, so no other host may be among them.
_PUSH_HOST = re.compile(
    r"fcm\.googleapis\.com"
    r"|([a-z0-9-]+\.)+(push\.services\.mozilla\.com|notify\.windows\.com|push\.apple\.com)"
)

_CONCURRENCY = 10
_TIMEOUT_SECONDS = 10
# How long the push service keeps a message for a device that is offline
_TTL_SECONDS = 3 * 24 * 60 * 60
# Push services take 4096 bytes after encryption, and a character has up to four
_MAX_TITLE_LENGTH = 100
_MAX_BODY_LENGTH = 300


@dataclass(frozen=True)
class PushMessage:
    title: str
    body: str
    # Path of the page a click opens
    url: str
    # A message replaces an earlier one with the same tag, on the device and while it
    # waits at the push service. At most 32 characters of base64url.
    tag: str


@dataclass(frozen=True)
class PushDeviceAddress:
    id: int
    endpoint: str
    p256dh: str
    auth: str


def check_endpoint(endpoint: str) -> None:
    """Raise ValueError unless the endpoint belongs to a known push service."""
    try:
        # The parser that also sends the request, so both see the same host
        url = httpx.URL(endpoint)
    except httpx.InvalidURL as error:
        raise ValueError("Invalid push endpoint") from error
    if (
        url.scheme != "https"
        or url.port is not None
        or url.userinfo
        or not _PUSH_HOST.fullmatch(url.host)
    ):
        raise ValueError("Unknown push service")


def check_keys(p256dh: str, auth: str) -> None:
    """Raise ValueError unless a message can be encrypted with the keys."""
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64url_decode(p256dh))
    if len(b64url_decode(auth)) != 16:
        raise ValueError("Invalid auth secret")


def public_key() -> str | None:
    """The key browsers subscribe with; None while push notifications are disabled."""
    if not settings.push_enabled:
        return None
    return encode_public_key(load_private_key(settings.VAPID_PRIVATE_KEY))


async def queue_push(job: str, *args) -> None:
    """Let the worker send a push. The request that causes it must not fail over it."""
    if not settings.push_enabled:
        return
    from app.worker import get_redis_pool

    try:
        pool = await get_redis_pool()
        await pool.enqueue_job(job, *args)
    except Exception:
        logger.warning("Could not queue %s", job, exc_info=True)


def _encrypt(payload: bytes, device: PushDeviceAddress) -> bytes:
    return http_ece.encrypt(
        payload,
        private_key=ec.generate_private_key(ec.SECP256R1()),
        dh=b64url_decode(device.p256dh),
        auth_secret=b64url_decode(device.auth),
        version="aes128gcm",
    )


def _payload(message: PushMessage) -> bytes:
    fields = asdict(message)
    fields["title"] = message.title[:_MAX_TITLE_LENGTH]
    fields["body"] = message.body[:_MAX_BODY_LENGTH]
    return json.dumps(fields, ensure_ascii=False).encode()


async def send_push(
    devices: Sequence[PushDeviceAddress], message: PushMessage
) -> list[int]:
    """Send a message to devices. Returns the ids of those that no longer exist.

    A device that cannot be reached is skipped; it never raises for one.
    """
    if not devices or not settings.push_enabled:
        return []
    key = load_private_key(settings.VAPID_PRIVATE_KEY)
    payload = _payload(message)
    limit = asyncio.Semaphore(_CONCURRENCY)
    # One token per push service is enough for the whole run
    tokens: dict[str, str] = {}

    async def send(device: PushDeviceAddress) -> int:
        host = httpx.URL(device.endpoint).host
        async with limit:
            if host not in tokens:
                tokens[host] = authorization(
                    key, f"https://{host}", settings.vapid_subject
                )
            response = await client.post(
                device.endpoint,
                content=_encrypt(payload, device),
                headers={
                    "Authorization": tokens[host],
                    "Content-Encoding": "aes128gcm",
                    "Content-Type": "application/octet-stream",
                    "TTL": str(_TTL_SECONDS),
                    "Topic": message.tag,
                },
            )
        return response.status_code

    # No redirects (httpx's default), which could lead to any host
    async with httpx.AsyncClient(
        timeout=_TIMEOUT_SECONDS, follow_redirects=False
    ) as client:
        results = await asyncio.gather(
            *(send(device) for device in devices), return_exceptions=True
        )

    gone: list[int] = []
    failures: Counter[str] = Counter()
    for device, result in zip(devices, results, strict=True):
        if result in (404, 410):
            gone.append(device.id)
        elif isinstance(result, BaseException) or result >= 300:
            # Only the kind of error: its text could contain the endpoint
            reason = (
                type(result).__name__ if isinstance(result, BaseException) else result
            )
            failures[f"{httpx.URL(device.endpoint).host}: {reason}"] += 1
    if failures:
        logger.warning("Pushes that failed: %s", dict(failures))
    return gone
