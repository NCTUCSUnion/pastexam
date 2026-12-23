"""Login sessions kept alive by a rotating refresh token.

A session (token family) starts at login and holds a chain of refresh tokens, of
which only the newest is usable. Redis stores SHA-256 hashes, never the tokens:

- `refresh_token:<hash>`: the session (`sid`) and user (`uid`) of a token, when it
  was `created` and, once rotated, `used_at`, `nonce` and `next` (its successor's
  hash). Kept until the session's end so that a reused token is recognised.
- `session:<sid>`: `uid`, `created` and the absolute end (`expires`). It expires when
  idle; no refresh token works without it.
- `user_sessions:<uid>`: the user's sessions, to end them all at once.
- `session_revoked:<sid>`: makes the access tokens of an ended session (their `sid`
  claim) stop working before they expire.
"""

import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Literal

from app.core.config import settings
from app.utils.redis import get_redis

DAY_MS = 24 * 60 * 60 * 1000


@dataclass(frozen=True)
class RefreshToken:
    token: str
    session_id: str
    # Seconds until it expires if it is not used
    ttl: int


@dataclass(frozen=True)
class RefreshResult:
    # ok: `refresh` is the token to use from now on
    # superseded: used a moment ago and so was its successor; the browser already has
    #     a newer one
    # invalid: unknown, expired, logged out, or reused (which ends the session)
    status: Literal["ok", "superseded", "invalid"]
    refresh: RefreshToken | None = None
    reused: bool = False


def _now_ms() -> int:
    return int(time.time() * 1000)


def _token_key(token_hash: str) -> str:
    return f"refresh_token:{token_hash}"


def _user_key(user_id: int) -> str:
    return f"user_sessions:{user_id}"


def session_revoked_key(session_id: str) -> str:
    return f"session_revoked:{session_id}"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _successor(token: str, nonce: str) -> str:
    """The token that replaces `token`.

    Derived from the old token and 32 random bytes, so the same successor can be
    handed out again during the grace period without storing it: Redis only knows the
    nonce and the holder of the old token does not.
    """
    digest = hmac.new(token.encode(), nonce.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _revocation_ttl() -> int:
    """Longer than any access token of the session can still be valid, including one
    issued by a refresh that was under way when the session ended."""
    return settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60 + 60


async def create_session(user_id: int) -> RefreshToken:
    now = _now_ms()
    lifetime = settings.REFRESH_TOKEN_MAX_DAYS * DAY_MS
    ttl = min(settings.REFRESH_TOKEN_IDLE_DAYS * DAY_MS, lifetime)
    session_id = secrets.token_urlsafe(16)
    token = secrets.token_urlsafe(32)
    session_key = f"session:{session_id}"
    token_key = _token_key(_hash(token))
    async with get_redis().pipeline(transaction=True) as pipe:
        pipe.hset(
            session_key,
            mapping={"uid": user_id, "created": now, "expires": now + lifetime},
        )
        pipe.pexpire(session_key, ttl)
        pipe.hset(
            token_key, mapping={"sid": session_id, "uid": user_id, "created": now}
        )
        pipe.pexpire(token_key, ttl)
        pipe.zremrangebyscore(_user_key(user_id), "-inf", now)
        pipe.zadd(_user_key(user_id), {session_id: now + lifetime})
        pipe.pexpire(_user_key(user_id), lifetime)
        await pipe.execute()
    return RefreshToken(token, session_id, ttl // 1000)


async def find_session(token: str) -> tuple[str, int] | None:
    """The session and user a refresh token was issued for, whether or not it still
    works; None if it is unknown."""
    session_id, user_id = await get_redis().hmget(
        _token_key(_hash(token)), "sid", "uid"
    )
    if session_id is None or user_id is None:
        return None
    return session_id, int(user_id)


# KEYS: the token, its candidate successor. ARGV: now, grace, idle (ms), nonce,
# successor hash, how long a revocation is kept (s). One script, so of two concurrent
# requests exactly one rotates the token and the other sees that it did.
_ROTATE = """
local token = redis.call('HMGET', KEYS[1], 'sid', 'used_at', 'nonce', 'next')
local sid, used_at, nonce, next_hash = token[1], token[2], token[3], token[4]
if not sid then return {'invalid'} end
local session = 'session:' .. sid
local info = redis.call('HMGET', session, 'expires', 'uid')
local now = tonumber(ARGV[1])
local expires = tonumber(info[1] or 0)
if expires <= now then return {'invalid'} end
local ttl = math.min(tonumber(ARGV[3]), expires - now)

if used_at then
  if now - tonumber(used_at) > tonumber(ARGV[2]) then
    redis.call('DEL', session)
    redis.call('SET', 'session_revoked:' .. sid, '1', 'EX', ARGV[6])
    return {'reused'}
  end
  local successor = 'refresh_token:' .. next_hash
  if redis.call('HEXISTS', successor, 'used_at') == 1 then
    return {'superseded'}
  end
  -- Not the successor's remaining time, which would tell when it was issued
  return {'repeated', sid, nonce, ttl}
end

redis.call('HSET', KEYS[1], 'used_at', now, 'nonce', ARGV[4], 'next', ARGV[5])
redis.call('PEXPIRE', KEYS[1], expires - now)
redis.call('HSET', KEYS[2], 'sid', sid, 'uid', info[2], 'created', now)
redis.call('PEXPIRE', KEYS[2], ttl)
redis.call('PEXPIRE', session, ttl)
return {'rotated', sid, ARGV[4], ttl}
"""


async def rotate_refresh_token(token: str) -> RefreshResult:
    """Trade a refresh token for its successor, once.

    For REFRESH_TOKEN_GRACE_SECONDS after that, the old token still gets the same
    successor, so two tabs or a lost response do not end the session. The period
    starts at the first use and is never renewed, yields no second chain, and is over
    once the successor has been used. Using the old token later ends the session for
    everyone holding a part of it.

    So a stolen token is noticed once the thief and the user refresh further apart
    than that. It is not noticed while one of them always follows the other within the
    period: then both hold the same chain, until the session's absolute end.
    """
    nonce = secrets.token_urlsafe(32)
    next_hash = _hash(_successor(token, nonce))
    status, *result = await get_redis().eval(
        _ROTATE,
        2,
        _token_key(_hash(token)),
        _token_key(next_hash),
        _now_ms(),
        settings.REFRESH_TOKEN_GRACE_SECONDS * 1000,
        settings.REFRESH_TOKEN_IDLE_DAYS * DAY_MS,
        nonce,
        next_hash,
        _revocation_ttl(),
    )
    if status == "superseded":
        return RefreshResult("superseded")
    if status not in ("rotated", "repeated"):
        return RefreshResult("invalid", reused=status == "reused")
    session_id, used_nonce, ttl = result
    return RefreshResult(
        "ok",
        RefreshToken(_successor(token, used_nonce), session_id, max(ttl // 1000, 1)),
    )


async def revoke_session(session_id: str) -> None:
    """End a session: its refresh tokens and its access tokens stop working."""
    async with get_redis().pipeline(transaction=True) as pipe:
        pipe.delete(f"session:{session_id}")
        pipe.set(session_revoked_key(session_id), "1", ex=_revocation_ttl())
        await pipe.execute()


async def revoke_user_sessions(user_id: int) -> None:
    """End every session of a user (suspended, or the password changed)."""
    session_ids = await get_redis().zrange(_user_key(user_id), 0, -1)
    for session_id in session_ids:
        await revoke_session(session_id)
    if session_ids:
        await get_redis().zrem(_user_key(user_id), *session_ids)
