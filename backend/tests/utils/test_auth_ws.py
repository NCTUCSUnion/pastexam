from datetime import UTC, datetime
from types import SimpleNamespace

import jwt
import pytest

from app.core.config import settings
from app.utils import auth_ws
from app.utils.auth import blacklist_token
from app.utils.redis import get_redis


def _token(uid: int = 7, *, exp_in: int = 3600) -> str:
    exp = int(datetime.now(UTC).timestamp()) + exp_in
    return jwt.encode({"uid": uid, "exp": exp}, settings.SECRET_KEY, settings.ALGORITHM)


def _socket(ticket: str | None):
    return SimpleNamespace(query_params={"ticket": ticket} if ticket else {})


@pytest.mark.asyncio
async def test_a_ticket_opens_one_socket_for_its_purpose():
    token = _token()
    ticket = await auth_ws.issue_ws_ticket(token, 7, "discussion:12")

    payload = await auth_ws.get_ws_ticket_payload(_socket(ticket), "discussion:12")
    assert payload["uid"] == 7
    # Kept so the socket can end once the token is logged out
    assert payload["token"] == token

    # Single use
    assert await auth_ws.get_ws_ticket_payload(_socket(ticket), "discussion:12") is None


@pytest.mark.asyncio
async def test_tickets_expire_within_a_minute():
    ticket = await auth_ws.issue_ws_ticket(_token(), 7, "task:abc123")

    ttl = await get_redis().ttl(f"ws_ticket:{ticket}")
    assert 0 < ttl <= 60


@pytest.mark.asyncio
async def test_a_ticket_only_opens_the_socket_it_was_issued_for():
    ticket = await auth_ws.issue_ws_ticket(_token(), 7, "discussion:12")

    assert await auth_ws.get_ws_ticket_payload(_socket(ticket), "discussion:13") is None
    # Spent by the failed attempt too
    assert await auth_ws.get_ws_ticket_payload(_socket(ticket), "discussion:12") is None


@pytest.mark.asyncio
async def test_a_ticket_dies_with_its_access_token():
    token = _token()
    ticket = await auth_ws.issue_ws_ticket(token, 7, "discussion:12")
    await blacklist_token(token)

    assert await auth_ws.get_ws_ticket_payload(_socket(ticket), "discussion:12") is None


@pytest.mark.asyncio
async def test_sockets_without_a_valid_ticket_are_refused():
    assert await auth_ws.get_ws_ticket_payload(_socket(None), "discussion:12") is None
    assert (
        await auth_ws.get_ws_ticket_payload(_socket("made-up"), "discussion:12") is None
    )
    # The access token itself is not accepted in the URL any more
    token_socket = SimpleNamespace(query_params={"token": _token()})
    assert await auth_ws.get_ws_ticket_payload(token_socket, "discussion:12") is None


def test_ticket_purposes_are_checked():
    assert auth_ws.is_ws_ticket_purpose("discussion:12")
    assert auth_ws.is_ws_ticket_purpose("task:0f3a9c")
    assert not auth_ws.is_ws_ticket_purpose("discussion:abc")
    assert not auth_ws.is_ws_ticket_purpose("admin")
    assert not auth_ws.is_ws_ticket_purpose("task:../x")
