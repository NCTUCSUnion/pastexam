import hmac
import logging
import secrets
from datetime import UTC, datetime
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlmodel import func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.models.models import (
    LogAction,
    LogoutRequest,
    PushSubscription,
    User,
    UserRoles,
    WsTicketRequest,
)
from app.services.auth import GOOGLE_AUTHORIZE_URL, google_callback, oauth_callback
from app.utils.auth import (
    authenticate_user,
    blacklist_token,
    get_active_user,
    get_current_token,
    get_current_user,
    read_expired_access_token,
)
from app.utils.auth_ws import is_ws_ticket_purpose, issue_ws_ticket
from app.utils.client_info import get_client_ip
from app.utils.cookies import (
    delete_refresh_cookie,
    read_refresh_cookie,
    set_refresh_cookie,
)
from app.utils.jwt import jwt
from app.utils.operation_log import write_log
from app.utils.rate_limit import hit, reset
from app.utils.redis import get_redis
from app.utils.sessions import (
    RefreshToken,
    create_session,
    find_session,
    revoke_session,
    revoke_user_sessions,
    rotate_refresh_token,
)

logger = logging.getLogger(__name__)

router = APIRouter()

# The OAuth callback hands the frontend a one-time code instead of the JWT itself,
# so tokens never appear in URLs and a login link only works in the browser that
# started the login (prevents login CSRF with someone else's token).
OAUTH_CODE_TTL_SECONDS = 60
OAUTH_CODE_KEY_PREFIX = "oauth_code:"

# Anyone can fail to log in, so this bounds how fast one address can fill the log
FAILED_LOGIN_LOGS_PER_HOUR = 60


class OAuthCodeExchange(BaseModel):
    code: str


def _issue_access_token(user: User, session_id: str) -> str:
    payload = {
        # Ends the token together with its login session
        "sid": session_id,
        "uid": user.id,
        "email": user.email,
        "name": user.name,
        "is_admin": user.is_admin,
        "exp": int(
            datetime.now(UTC).timestamp() + settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        ),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def _is_from_frontend(request: Request) -> bool:
    """Whether our own page sent this request (CSRF check for cookie requests).

    Browsers send Origin with every POST and pages cannot change it.
    """
    frontend = urlsplit(settings.FRONTEND_URL)
    return request.headers.get("Origin") == f"{frontend.scheme}://{frontend.netloc}"


def _access_token_response(
    request: Request, response: Response, user: User, refresh: RefreshToken
) -> dict:
    """The access token for the page; the refresh token goes in its cookie only."""
    # Not for other sites: a login form posted from one must not plant its cookie
    if _is_from_frontend(request):
        set_refresh_cookie(response, refresh.token, refresh.ttl)
    response.headers["Cache-Control"] = "no-store"
    return {
        "access_token": _issue_access_token(user, refresh.session_id),
        "token_type": "bearer",
    }


async def _start_session(
    db: AsyncSession, user: User, password_hash: str | None
) -> RefreshToken | None:
    """A session for a user whose login was checked against `password_hash`.

    None if the user was suspended or got a new password since: ending all sessions
    then missed this one, which did not exist yet. So look again now that it does.
    """
    refresh = await create_session(user.id)
    # Always a query, and at READ COMMITTED it sees what others committed meanwhile
    await db.refresh(user)
    if user.deleted_at is not None or user.password_hash != password_hash:
        await revoke_session(refresh.session_id)
        return None
    # Give the connection back: the login is recorded with one of its own
    await db.commit()
    return refresh


async def _log_failed_login(
    request: Request,
    db: AsyncSession,
    provider: str | None,
    reason: str,
    user_id: int | None = None,
) -> None:
    await db.rollback()
    if await hit(
        f"login-log:{get_client_ip(request)}", FAILED_LOGIN_LOGS_PER_HOUR, 60 * 60
    ):
        return
    await write_log(
        request,
        LogAction.LOGIN,
        user_id=user_id,
        success=False,
        provider=provider,
        reason=reason,
    )


async def _log_failed_local_login(
    request: Request, db: AsyncSession, name: str, reason: str
) -> None:
    """Record a failed password login, with a better reason if the account has one.

    A name without an account is not recorded: it may be a password typed into the
    wrong field.
    """
    user = (await db.execute(select(User).where(User.name == name))).scalar_one_or_none()
    user_id = user.id if user else None
    if user is None:
        reason = "unknown_account"
    elif user.deleted_at is not None:
        reason = "suspended"
    elif not user.is_local or not user.password_hash:
        reason = "no_password"
    await _log_failed_login(request, db, "local", reason, user_id)


def _login_callback_redirect(**params: str) -> RedirectResponse:
    return RedirectResponse(
        url=f"{settings.FRONTEND_URL}/login/callback?{urlencode(params)}"
    )


async def _reject_oauth_login(
    request: Request,
    db: AsyncSession,
    provider: str,
    error: str,
    user_id: int | None = None,
) -> RedirectResponse:
    await _log_failed_login(request, db, provider, error, user_id)
    return _login_callback_redirect(error=error)


async def _finish_oauth_login(
    request: Request, user: User, provider: str
) -> RedirectResponse:
    """Hand the browser a one-time code it can trade for its tokens."""
    exchange_code = secrets.token_urlsafe(32)
    await get_redis().setex(
        f"{OAUTH_CODE_KEY_PREFIX}{exchange_code}",
        OAUTH_CODE_TTL_SECONDS,
        str(user.id),
    )
    request.session["oauth_code"] = exchange_code
    request.session["oauth_provider"] = provider
    return _login_callback_redirect(code=exchange_code)


async def _sign_in(
    request: Request,
    db: AsyncSession,
    user: User,
    provider: str,
    *,
    new: bool = False,
) -> RedirectResponse:
    """Save a new or returning OAuth user and finish the login with a redirect."""
    if not new and user.deleted_at is not None:
        return await _reject_oauth_login(request, db, provider, "suspended", user.id)
    user.last_login = datetime.now(UTC)
    if new:
        db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        # A new account's name or email belongs to another (e.g. local) account,
        # or the same Google account was bound to another row in the meantime.
        # No identifiers in the log: the subject is the student's NYCU id.
        await db.rollback()
        logger.warning("An OAuth sign-in conflicts with an existing account")
        return await _reject_oauth_login(request, db, provider, "conflict")
    await db.refresh(user)
    return await _finish_oauth_login(request, user, provider)


async def _find_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(
        select(User).where(func.lower(User.email) == email.lower()).order_by(User.id)
    )
    return result.scalars().first()


@router.post("/login")
async def login(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_session),
):
    """
    Local login endpoint for users with password authentication
    """
    # Count attempts per login name; behind the proxy every request shares one IP.
    # The attempt is counted before the password check so parallel requests cannot
    # all slip through, and a successful login clears the count.
    login_key = f"login:{form_data.username.strip().lower()}"
    retry_after = await hit(
        login_key,
        settings.LOGIN_FAILURE_LIMIT,
        settings.LOGIN_FAILURE_WINDOW_SECONDS,
    )
    if retry_after is not None:
        await _log_failed_local_login(
            request, db, form_data.username, "too_many_attempts"
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts, please try again later",
            headers={"Retry-After": str(retry_after)},
        )

    invalid_credentials = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    user = await authenticate_user(form_data.username, form_data.password, db)
    if not user:
        await _log_failed_local_login(
            request, db, form_data.username, "wrong_password"
        )
        raise invalid_credentials
    password_hash = user.password_hash

    await reset(login_key)

    # Update last_login timestamp
    user.last_login = datetime.now(UTC)
    await db.commit()

    refresh = await _start_session(db, user, password_hash)
    if refresh is None:
        await _log_failed_local_login(
            request, db, form_data.username, "wrong_password"
        )
        raise invalid_credentials
    await write_log(request, LogAction.LOGIN, user_id=user.id, provider="local")
    return _access_token_response(request, response, user, refresh)


@router.get("/oauth/login")
async def oauth_login(request: Request):
    """
    Initialize OAuth login flow
    Supports NYCU OAuth login
    """
    csrf_token = secrets.token_urlsafe(32)
    request.session["csrf_token"] = csrf_token

    auth_params = {
        "client_id": settings.OAUTH_CLIENT_ID,
        "response_type": "code",
        "state": csrf_token,
        "scope": "profile",
        "redirect_uri": settings.OAUTH_REDIRECT_URI,
    }
    auth_url = f"{settings.OAUTH_AUTHORIZE_URL}?{urlencode(auth_params)}"
    return RedirectResponse(url=auth_url)


@router.get("/nycu/callback")
# The address before /nycu/callback, until NYCU no longer sends anyone here
@router.get("/oauth/callback", include_in_schema=False)
async def auth_callback_endpoint(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_session),
):
    """
    NYCU redirects the browser here after its login page.
    The browser lands here directly, so every outcome redirects back to the
    frontend, which shows an error message for `?error=`.
    """
    stored_state = request.session.pop("csrf_token", None)
    if error or not code:
        return await _reject_oauth_login(request, db, "nycu", "denied")

    try:
        info = await oauth_callback(code, state, stored_state)
    except HTTPException as exc:
        logger.warning("OAuth callback failed: %s", exc.detail)
        return await _reject_oauth_login(
            request, db, "nycu", "state" if exc.status_code == 400 else "provider"
        )
    if not info.get("sub") or not info.get("email"):
        logger.warning("OAuth provider returned no subject or email")
        return await _reject_oauth_login(request, db, "nycu", "provider")

    result = await db.execute(
        select(User).where(
            User.oauth_provider == info["provider"], User.oauth_sub == info["sub"]
        )
    )
    user = result.scalar_one_or_none()

    if user is None:
        # An account first created through Google sign-in (same school email)
        # becomes this NYCU account, so the student keeps one account
        linked = await _find_user_by_email(db, info["email"])
        if linked is not None and linked.oauth_provider == "google":
            user = linked
            user.oauth_provider = info["provider"]
            user.oauth_sub = info["sub"]

    if user is None:
        return await _sign_in(
            request,
            db,
            User(
                oauth_provider=info["provider"],
                oauth_sub=info["sub"],
                email=info["email"],
                name=info["name"],
                nickname=info["name"],
                is_local=False,
            ),
            "nycu",
            new=True,
        )
    return await _sign_in(request, db, user, "nycu")


@router.get("/providers")
async def login_providers():
    """Which optional login methods are configured, so the frontend can offer them."""
    return {"google": settings.google_login_enabled}


@router.get("/google/login")
async def google_login(request: Request):
    """
    Start "Sign in with Google", limited to school Google accounts.
    A fallback for when the NYCU login is unavailable.
    """
    if not settings.google_login_enabled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Google login is disabled"
        )
    state = secrets.token_urlsafe(32)
    request.session["google_state"] = state
    auth_params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "response_type": "code",
        "state": state,
        "scope": "openid email profile",
        "redirect_uri": settings.google_redirect_uri,
        # Only a hint for Google's account picker; the callback enforces the domain
        "hd": settings.GOOGLE_ALLOWED_DOMAIN,
        "prompt": "select_account",
    }
    return RedirectResponse(url=f"{GOOGLE_AUTHORIZE_URL}?{urlencode(auth_params)}")


@router.get("/google/callback")
async def google_callback_endpoint(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_session),
):
    """
    Google redirects the browser here. Signs in the account bound to this Google
    account, else binds the OAuth account with the same school email, or creates one.
    """
    stored_state = request.session.pop("google_state", None)
    if not settings.google_login_enabled:
        return _login_callback_redirect(error="provider")
    if error or not code:
        return await _reject_oauth_login(request, db, "google", "denied")

    try:
        info = await google_callback(code, state, stored_state)
    except HTTPException as exc:
        logger.warning("Google callback failed: %s", exc.detail)
        return await _reject_oauth_login(
            request, db, "google", "state" if exc.status_code == 400 else "provider"
        )

    email = info.get("email") or ""
    if not info.get("sub") or not email:
        logger.warning("Google returned no subject or email")
        return await _reject_oauth_login(request, db, "google", "provider")

    # Only verified addresses of the school's own Google Workspace: `hd` is set by
    # Google for Workspace accounts and cannot be chosen by the user
    domain = settings.GOOGLE_ALLOWED_DOMAIN.lower()
    if (
        not info.get("email_verified")
        or (info.get("hd") or "").lower() != domain
        or not email.endswith(f"@{domain}")
    ):
        return await _reject_oauth_login(request, db, "google", "domain")

    result = await db.execute(select(User).where(User.google_sub == info["sub"]))
    user = result.scalar_one_or_none()

    if user is None:
        user = await _find_user_by_email(db, email)
        if user is not None:
            # Password accounts only open with their password; an account already
            # bound to another Google account (e.g. a reissued address) stays closed
            if user.is_local or user.google_sub is not None:
                logger.warning("Google sign-in matched an account it may not open")
                return await _reject_oauth_login(request, db, "google", "conflict")
            user.google_sub = info["sub"]

    if user is None:
        local_part = email.split("@", 1)[0]
        return await _sign_in(
            request,
            db,
            User(
                oauth_provider=info["provider"],
                oauth_sub=info["sub"],
                google_sub=info["sub"],
                email=email,
                name=local_part,
                # Like NYCU accounts (student id): discussions show this, not the
                # real name
                nickname=local_part,
                is_local=False,
            ),
            "google",
            new=True,
        )
    return await _sign_in(request, db, user, "google")


@router.post("/oauth/exchange")
async def oauth_exchange(
    request: Request,
    response: Response,
    body: OAuthCodeExchange,
    db: AsyncSession = Depends(get_session),
):
    """
    Trade the one-time code from the OAuth callback for an access token and the
    refresh cookie.
    Only the browser session that completed the callback can redeem it.
    """
    stored_code = request.session.pop("oauth_code", None)
    provider = request.session.pop("oauth_provider", None)
    # Compare bytes: compare_digest rejects non-ASCII str with a TypeError (500)
    if not stored_code or not hmac.compare_digest(
        stored_code.encode(), body.code.encode()
    ):
        await _log_failed_login(request, db, provider, "code")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid login code"
        )
    user_id = await get_redis().getdel(f"{OAUTH_CODE_KEY_PREFIX}{body.code}")
    user = (
        await get_active_user(db, int(user_id))
        if user_id and user_id.isdigit()
        else None
    )
    refresh = await _start_session(db, user, user.password_hash) if user else None
    if refresh is None:
        await _log_failed_login(request, db, provider, "code")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid login code"
        )
    await write_log(request, LogAction.LOGIN, user_id=user.id, provider=provider)
    return _access_token_response(request, response, user, refresh)


def _session_over() -> JSONResponse:
    response = JSONResponse(
        {"detail": "Login session is over"}, status_code=status.HTTP_401_UNAUTHORIZED
    )
    delete_refresh_cookie(response)
    return response


@router.post("/refresh")
async def refresh_access_token(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_session),
):
    """
    Trade the refresh cookie for a new access token and the next refresh cookie.
    401 means the session is over; 409 that the browser has a newer cookie already,
    so asking again works.
    """
    if not _is_from_frontend(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Invalid origin"
        )
    token = read_refresh_cookie(request)
    session = await find_session(token) if token else None
    if session is None:
        return _session_over()
    session_id, user_id = session

    retry_after = await hit(
        f"refresh:{session_id}", settings.REFRESH_LIMIT_PER_MINUTE, 60
    )
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many refreshes, please try again later",
            headers={"Retry-After": str(retry_after)},
        )

    user = await get_active_user(db, user_id)
    if user is None:
        await revoke_user_sessions(user_id)
        return _session_over()

    result = await rotate_refresh_token(token)
    if result.status == "superseded":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Already refreshed"
        )
    if result.refresh is None:
        if result.reused:
            logger.warning(
                "A used refresh token came back; ended the session (user_id=%s)",
                user_id,
            )
        return _session_over()
    return _access_token_response(request, response, user, result.refresh)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    body: LogoutRequest | None = None,
    db: AsyncSession = Depends(get_session),
):
    """
    End the login session: its access tokens, refresh tokens and cookie.
    Also works when the access token has expired, or with the cookie alone.
    The browser that logs out gets no more notifications for the user.
    """
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    claims = read_expired_access_token(token) if scheme.lower() == "bearer" else None
    user_id = claims.get("uid") if claims else None

    if _is_from_frontend(request):
        cookie = read_refresh_cookie(request)
        session = await find_session(cookie) if cookie else None
        # Tabs can be logged in as different users, but the browser has one cookie:
        # leave it alone if it is another user's
        if session is None or user_id in (None, session[1]):
            delete_refresh_cookie(response)
            if session is not None:
                await revoke_session(session[0])
                user_id = session[1]
    elif claims is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Invalid origin"
        )

    if claims:
        await blacklist_token(token)
        if session_id := claims.get("sid"):
            await revoke_session(session_id)

    if user_id is not None and body and body.push_endpoint:
        await db.execute(
            delete(PushSubscription).where(
                PushSubscription.endpoint == body.push_endpoint,
                PushSubscription.user_id == user_id,
            )
        )
        await db.commit()

    user = await get_active_user(db, user_id) if user_id is not None else None
    if user:
        user.last_logout = datetime.now(UTC)
        await db.commit()
        await write_log(request, LogAction.LOGOUT, user_id=user.id)
    return {"message": "Successfully logged out"}


@router.post("/ws-ticket")
async def create_ws_ticket(
    body: WsTicketRequest,
    current_user: UserRoles = Depends(get_current_user),
    token: str = Depends(get_current_token),
):
    """
    A one-time ticket to open a WebSocket (`discussion:<archive_id>`), for
    connections that did not get one with an earlier response, e.g. reconnects.
    The socket itself checks access to what it opens.
    """
    if not is_ws_ticket_purpose(body.purpose):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid purpose"
        )
    return {"ticket": await issue_ws_ticket(token, current_user.user_id, body.purpose)}
