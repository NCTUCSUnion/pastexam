import asyncio
import base64
import hashlib
import hmac
import re
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.models.models import User, UserRoles
from app.utils.activity import record_activity
from app.utils.redis import get_redis
from app.utils.sessions import session_revoked_key

# Hashes use passlib's bcrypt_sha256 v2 format so existing rows keep verifying:
# bcrypt(base64(hmac_sha256(key=salt, msg=password)), salt, rounds). The HMAC only
# fits any password into bcrypt's 72-byte input; bcrypt provides the work factor.
# Plain bcrypt hashes are still accepted on verify. passlib's older v1 format
# (unkeyed sha256) is not: no stored password uses it.
_BCRYPT_SHA256_ROUNDS = 12
_BCRYPT_SHA256_V2 = re.compile(
    r"^\$bcrypt-sha256\$v=2,t=(?P<ident>2b),r=(?P<rounds>\d{1,2})"
    r"\$(?P<salt>[^$]{22})\$(?P<digest>[^$]{31})$"
)
_BCRYPT_MAX_BYTES = 72

# Hash of a random password nobody knows, checked when there is no real hash
_DUMMY_PASSWORD_HASH = "$bcrypt-sha256$v=2,t=2b,r=12$p9XINvglM7LtaV.YRVIfQu$4QQwqf5.QEIp/Kk7meyXgXVPZ6IYSWy"

oauth2_scheme = HTTPBearer()


def _hmac_key(password: bytes, salt: str) -> bytes:
    return base64.b64encode(
        hmac.new(salt.encode("ascii"), password, hashlib.sha256).digest()
    )


def get_password_hash(password: str) -> str:
    config = bcrypt.gensalt(rounds=_BCRYPT_SHA256_ROUNDS, prefix=b"2b").decode("ascii")
    salt = config[-22:]
    hashed = bcrypt.hashpw(
        _hmac_key(password.encode("utf-8"), salt), config.encode("ascii")
    )
    digest = hashed.decode("ascii")[-31:]
    return f"$bcrypt-sha256$v=2,t=2b,r={_BCRYPT_SHA256_ROUNDS}${salt}${digest}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    secret = plain_password.encode("utf-8")
    try:
        if match := _BCRYPT_SHA256_V2.match(hashed_password):
            key = _hmac_key(secret, match["salt"])
        else:
            return bcrypt.checkpw(
                secret[:_BCRYPT_MAX_BYTES], hashed_password.encode("ascii")
            )
        rounds = int(match["rounds"])
        bcrypt_hash = f"${match['ident']}${rounds:02d}${match['salt']}{match['digest']}"
        return bcrypt.checkpw(key, bcrypt_hash.encode("ascii"))
    except ValueError:
        return False


def _unverified_claims(token: str) -> dict:
    try:
        return jwt.decode(token, options={"verify_signature": False})
    except PyJWTError:
        return {}


def _seconds_until_expiry(token: str) -> int:
    """Seconds left on a token, so a blacklist entry lives exactly as long as it."""
    exp = _unverified_claims(token).get("exp")
    if exp is None:
        return settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    return max(int(exp - datetime.now(UTC).timestamp()), 1)


async def blacklist_token(token: str, expire_seconds: int | None = None):
    if expire_seconds is None:
        expire_seconds = _seconds_until_expiry(token)
    await get_redis().setex(f"blacklist:{token}", expire_seconds, "1")


async def is_token_blacklisted(token: str) -> bool:
    """Whether the token, or the login session it belongs to, was logged out."""
    keys = [f"blacklist:{token}"]
    if session_id := _unverified_claims(token).get("sid"):
        keys.append(session_revoked_key(session_id))
    return await get_redis().exists(*keys) > 0


EXPIRED_LOGOUT_WINDOW = timedelta(hours=24)


def read_expired_access_token(token: str) -> dict | None:
    """Claims of a token this server signed, even if it expired within the last day.

    Only for logging out; decode_access_token is what grants access. Older tokens do
    not count, so one that leaked long ago cannot log its owner out.
    """
    try:
        return jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"require": ["exp"]},
            leeway=EXPIRED_LOGOUT_WINDOW,
        )
    except PyJWTError:
        return None


async def authenticate_user(name: str, password: str, db: AsyncSession) -> User | None:
    """
    Authenticate a local user with name and password.
    Returns None if authentication fails or if the user is not a local user.
    """
    result = await db.execute(
        select(User).where(User.name == name, User.deleted_at.is_(None))
    )
    user = result.scalar_one_or_none()

    if not user or not user.is_local or not user.password_hash:
        # Spend the same bcrypt time as a wrong password, so response times do not
        # reveal which local accounts exist
        await asyncio.to_thread(verify_password, password, _DUMMY_PASSWORD_HASH)
        return None

    # bcrypt takes a few hundred ms; keep it off the event loop
    if not await asyncio.to_thread(verify_password, password, user.password_hash):
        return None

    return user


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def decode_access_token(token: str) -> dict:
    """Payload of a valid, unexpired, not logged-out access token that names a user.

    Raises a 401 HTTPException otherwise.
    """
    if await is_token_blacklisted(token):
        raise _unauthorized("Token has been invalidated")
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
    except PyJWTError:
        raise _unauthorized("Cannot validate credentials")

    exp = payload.get("exp")
    if exp is None or exp < datetime.now(UTC).timestamp():
        raise _unauthorized("Token has expired")
    if payload.get("uid") is None:
        raise _unauthorized("Cannot validate credentials")
    return payload


async def get_active_user(db: AsyncSession, user_id: int) -> User | None:
    """The user's row unless deleted.

    Within a request this is the row get_current_user already loaded into the
    request's session, so it is read from the session without another query.
    """
    user = await db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        return None
    return user


async def get_current_user(
    token: HTTPAuthorizationCredentials = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_session),
) -> UserRoles:
    """
    Extract user_id from Bearer <token> in header and verify user's admin
    status from database.
    """
    payload = await decode_access_token(token.credentials)
    user_id: int = payload["uid"]

    user = await get_active_user(db, user_id)
    if not user:
        raise _unauthorized("Cannot validate credentials")
    # The session's identity map only holds rows weakly; keep this one for the
    # endpoint, which reads it with get_active_user instead of querying again
    db.info["current_user"] = user

    await record_activity(user_id)
    return UserRoles(user_id=user_id, is_admin=user.is_admin)


def get_current_token(
    credentials: HTTPAuthorizationCredentials = Depends(oauth2_scheme),
) -> str:
    """The request's access token; use together with get_current_user."""
    return credentials.credentials


async def require_admin(
    current_user: UserRoles = Depends(get_current_user),
) -> UserRoles:
    """The signed-in user, who must be an admin."""
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required"
        )
    return current_user
