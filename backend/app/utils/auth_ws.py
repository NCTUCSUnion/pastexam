import json
import re
import secrets

from fastapi import HTTPException, WebSocket

from app.utils.auth import decode_access_token
from app.utils.redis import get_redis

# Browsers cannot send headers with a WebSocket, so sockets authenticate with a
# ticket in the URL instead of the access token: it opens one socket, for one
# purpose, within a minute, so a URL that ends up in a log is worthless.
WS_TICKET_TTL_SECONDS = 60
_TICKET_PURPOSE = re.compile(r"^(discussion:\d+|task:[A-Za-z0-9_-]{1,64})$")


def is_ws_ticket_purpose(purpose: str) -> bool:
    return bool(_TICKET_PURPOSE.fullmatch(purpose))


def _ticket_key(ticket: str) -> str:
    return f"ws_ticket:{ticket}"


async def issue_ws_ticket(token: str, user_id: int, purpose: str) -> str:
    """A ticket that lets this user open the socket named by `purpose` once.

    `purpose` is `discussion:<archive_id>` or `task:<task_id>`. The ticket keeps the
    access token it was issued for, so the socket still ends when that token
    expires or is logged out.
    """
    if not is_ws_ticket_purpose(purpose):
        raise ValueError(f"Invalid WebSocket ticket purpose: {purpose!r}")
    ticket = secrets.token_urlsafe(32)
    await get_redis().set(
        _ticket_key(ticket),
        json.dumps({"uid": user_id, "purpose": purpose, "token": token}),
        ex=WS_TICKET_TTL_SECONDS,
    )
    return ticket


async def get_ws_ticket_payload(websocket: WebSocket, purpose: str) -> dict | None:
    """The access token payload behind the socket's `?ticket=`, plus the token.

    None unless the ticket exists, is used for the first time, was issued for this
    purpose and its access token is still valid.
    """
    ticket = websocket.query_params.get("ticket")
    if not ticket:
        return None
    # Read and delete at once: a ticket opens one socket only
    stored = await get_redis().getdel(_ticket_key(ticket))
    if not stored:
        return None
    data = json.loads(stored)
    if data.get("purpose") != purpose:
        return None
    try:
        payload = await decode_access_token(data["token"])
    except HTTPException:
        return None
    if payload.get("uid") != data.get("uid"):
        return None
    return {**payload, "token": data["token"]}
