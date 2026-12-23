import asyncio
import hashlib
import json
import logging
import threading
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.websockets import WebSocketDisconnect

from app.api.services import auth as auth_service
from app.api.services import courses as courses_service
from app.core.config import settings
from app.main import app
from app.models.models import Archive, ArchiveType, Course, CourseCategory, User
from app.utils import auth as auth_utils
from app.utils import sessions
from app.utils.auth import jwt
from app.utils.redis import get_redis

DAY_SECONDS = 24 * 60 * 60


def _set_cookie(response):
    """The refresh cookie a response sets, with its attributes; None without one."""
    for header in response.headers.get_list("set-cookie"):
        cookie = SimpleCookie(header)
        for name in ("refresh_token", "__Host-refresh_token"):
            if name in cookie:
                return cookie[name]
    return None


async def _post(
    path, *, cookie=None, access=None, origin=settings.FRONTEND_URL, **kwargs
):
    """A request with exactly these credentials (no cookie jar in between)."""
    headers = {}
    if cookie:
        headers["Cookie"] = f"refresh_token={cookie}"
    if access:
        headers["Authorization"] = f"Bearer {access}"
    if origin:
        headers["Origin"] = origin
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as browser:
        return await browser.post(path, headers=headers, **kwargs)


async def _login(user):
    response = await _post(
        "/auth/login", data={"username": user.name, "password": user.password}
    )
    assert response.status_code == 200
    return response.json()["access_token"], _set_cookie(response).value


async def _me_status(client, access):
    response = await client.get(
        "/users/me", headers={"Authorization": f"Bearer {access}"}
    )
    return response.status_code


def _claims(access):
    return jwt.decode(access, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


def _expired(access, ago=timedelta(minutes=5)):
    claims = _claims(access)
    claims["exp"] = int((datetime.now(UTC) - ago).timestamp())
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def _change(client, admin, user, change):
    headers = {"Authorization": f"Bearer {(await _login(admin))[0]}"}
    url = f"/users/admin/users/{user.id}"
    if change == "suspend":
        response = await client.delete(url, headers=headers)
    else:
        response = await client.put(
            url, headers=headers, json={"password": "AnotherPass456!"}
        )
    assert response.status_code == 200


@pytest.fixture
def clock(monkeypatch):
    """Moves the time the sessions see forward."""
    offset = {"ms": 0}
    real = sessions._now_ms
    monkeypatch.setattr(sessions, "_now_ms", lambda: real() + offset["ms"])

    def advance(*, seconds=0, days=0):
        offset["ms"] += int((seconds + days * DAY_SECONDS) * 1000)

    return advance


@pytest.mark.asyncio
async def test_login_sets_the_refresh_cookie(make_user, monkeypatch):
    user = await make_user()
    form = {"username": user.name, "password": user.password}

    response = await _post("/auth/login", data=form)
    cookie = _set_cookie(response)
    assert cookie.key == "refresh_token"
    assert cookie["path"] == "/"
    assert cookie["httponly"] is True
    assert cookie["samesite"] == "strict"
    assert not cookie["secure"]
    assert int(cookie["max-age"]) == settings.REFRESH_TOKEN_IDLE_DAYS * DAY_SECONDS
    assert len(cookie.value) >= 43
    assert cookie.value not in response.text

    # A form on another site cannot log this browser in as someone else
    foreign = await _post("/auth/login", data=form, origin="https://evil.example")
    assert foreign.status_code == 200
    assert _set_cookie(foreign) is None

    monkeypatch.setattr(settings, "FRONTEND_URL", "https://pastexam.example")
    secure = await _post("/auth/login", data=form, origin="https://pastexam.example")
    # Browsers take a __Host- cookie from this host only, and only with these
    cookie = _set_cookie(secure)
    assert cookie.key == "__Host-refresh_token"
    assert cookie["secure"] is True
    assert cookie["path"] == "/"
    assert not cookie["domain"]


@pytest.mark.asyncio
async def test_a_cookie_planted_by_a_sibling_site_changes_nothing(
    make_user, monkeypatch
):
    """Any host under the same parent domain can set a plain `refresh_token`."""
    origin = "https://pastexam.example"
    monkeypatch.setattr(settings, "FRONTEND_URL", origin)
    user = await make_user()
    login = await _post(
        "/auth/login",
        origin=origin,
        data={"username": user.name, "password": user.password},
    )
    cookie = _set_cookie(login)
    # In whichever order the browser sends them
    for header in (
        f"{cookie.key}={{}}; refresh_token=planted",
        f"refresh_token=planted; {cookie.key}={{}}",
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as browser:
            response = await browser.post(
                "/auth/refresh",
                headers={"Origin": origin, "Cookie": header.format(cookie.value)},
            )
        assert response.status_code == 200
        cookie = _set_cookie(response)


@pytest.mark.asyncio
async def test_a_planted_oauth_session_is_ignored(monkeypatch):
    """Else an attacker's half-finished OAuth login could be finished by a victim."""
    from starlette.middleware.sessions import SessionMiddleware

    from app.utils.cookies import session_cookie_options

    used = next(m for m in app.user_middleware if m.cls is SessionMiddleware)
    assert used.kwargs.items() >= session_cookie_options().items()

    monkeypatch.setattr(settings, "FRONTEND_URL", "https://pastexam.example")

    async def echo(scope, receive, send):
        request = Request(scope)
        seen = request.session.get("oauth_code", "nothing")
        request.session["oauth_code"] = "own"
        await PlainTextResponse(seen)(scope, receive, send)

    secured = SessionMiddleware(echo, secret_key="k", **session_cookie_options())
    async with AsyncClient(
        transport=ASGITransport(app=secured), base_url="https://testserver"
    ) as browser:
        first = await browser.get("/")
        header = first.headers["set-cookie"]
        assert header.startswith("__Host-session=")
        assert "; path=/;" in header and "secure" in header
        assert "domain" not in header
        value = header.split("=", 1)[1].split(";", 1)[0]
        browser.cookies.clear()
        planted = await browser.get("/", headers={"Cookie": f"session={value}"})
        assert planted.text == "nothing"


@pytest.mark.asyncio
async def test_redis_only_holds_hashes(make_user):
    user = await make_user()
    _, first = await _login(user)
    second = _set_cookie(await _post("/auth/refresh", cookie=first)).value

    redis = get_redis()
    stored = []
    for token in (first, second):
        key = f"refresh_token:{hashlib.sha256(token.encode()).hexdigest()}"
        entry = await redis.hgetall(key)
        assert entry["uid"] == str(user.id)
        assert entry["sid"] and entry["created"]
        stored += [key, json.dumps(entry)]
        stored.append(json.dumps(await redis.hgetall(f"session:{entry['sid']}")))
    assert not any(token in text for token in (first, second) for text in stored)


@pytest.mark.asyncio
async def test_refresh_rotates_and_reads_the_role_again(
    client, make_user, session_maker
):
    user = await make_user()
    access, cookie = await _login(user)
    assert _claims(access)["is_admin"] is False

    async with session_maker() as db:
        (await db.get(User, user.id)).is_admin = True
        await db.commit()

    response = await _post("/auth/refresh", cookie=cookie)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    renewed = response.json()["access_token"]
    assert _claims(renewed)["uid"] == user.id
    assert _claims(renewed)["is_admin"] is True
    assert _claims(renewed)["sid"] == _claims(access)["sid"]
    assert _set_cookie(response).value != cookie
    assert await _me_status(client, renewed) == 200
    # Requests under way with the previous access token are not cut off
    assert await _me_status(client, access) == 200


@pytest.mark.asyncio
async def test_two_concurrent_refreshes_get_the_same_successor(client, make_user):
    _, cookie = await _login(await make_user())
    responses = await asyncio.gather(
        *(_post("/auth/refresh", cookie=cookie) for _ in range(5))
    )
    assert [r.status_code for r in responses] == [200] * 5
    successors = {_set_cookie(r).value for r in responses}
    assert len(successors) == 1
    assert (await _post("/auth/refresh", cookie=successors.pop())).status_code == 200


@pytest.mark.asyncio
async def test_grace_period_is_short_and_reuse_ends_the_session(
    client, make_user, clock, caplog
):
    user = await make_user()
    _, stolen = await _login(user)
    other_access, _ = await _login(user)

    current = _set_cookie(await _post("/auth/refresh", cookie=stolen)).value
    # A lost response: the browser repeats the request with the cookie it still has
    clock(seconds=settings.REFRESH_TOKEN_GRACE_SECONDS - 1)
    repeated = await _post("/auth/refresh", cookie=stolen)
    assert _set_cookie(repeated).value == current

    # Repeating it did not restart the grace period
    clock(seconds=2)
    with caplog.at_level(logging.WARNING):
        reused = await _post("/auth/refresh", cookie=stolen)
    assert reused.status_code == 401
    assert _set_cookie(reused).value == ""
    assert "ended the session" in caplog.text
    assert stolen not in caplog.text and current not in caplog.text

    # The whole family is gone, with the access tokens it gave out
    assert (await _post("/auth/refresh", cookie=current)).status_code == 401
    assert await _me_status(client, repeated.json()["access_token"]) == 401
    # Another login of the same user is not affected
    assert await _me_status(client, other_access) == 200


@pytest.mark.asyncio
async def test_a_repeated_refresh_does_not_tell_when_the_first_one_was(make_user):
    _, cookie = await _login(await make_user())
    first = _set_cookie(await _post("/auth/refresh", cookie=cookie))
    await asyncio.sleep(1.1)
    repeated = _set_cookie(await _post("/auth/refresh", cookie=cookie))
    assert repeated.value == first.value
    assert repeated["max-age"] == first["max-age"]


@pytest.mark.asyncio
async def test_a_used_token_gives_nothing_once_its_successor_was_used(make_user):
    _, first = await _login(await make_user())
    second = _set_cookie(await _post("/auth/refresh", cookie=first)).value
    third = _set_cookie(await _post("/auth/refresh", cookie=second)).value

    late = await _post("/auth/refresh", cookie=first)
    assert late.status_code == 409
    # The browser's newer cookie stays, and still works
    assert _set_cookie(late) is None
    assert (await _post("/auth/refresh", cookie=third)).status_code == 200


@pytest.mark.asyncio
async def test_session_lifetimes(make_user, clock):
    access, cookie = await _login(await make_user())
    session_key = f"session:{_claims(access)['sid']}"
    redis = get_redis()
    idle = settings.REFRESH_TOKEN_IDLE_DAYS * DAY_SECONDS

    # Using it starts the idle time again
    await redis.expire(session_key, 60)
    cookie = _set_cookie(await _post("/auth/refresh", cookie=cookie)).value
    assert idle - 60 < await redis.ttl(session_key) <= idle

    # The last days are capped by the absolute lifetime
    clock(days=settings.REFRESH_TOKEN_MAX_DAYS - 1)
    renewed = _set_cookie(await _post("/auth/refresh", cookie=cookie))
    assert int(renewed["max-age"]) <= DAY_SECONDS
    clock(days=2)
    assert (await _post("/auth/refresh", cookie=renewed.value)).status_code == 401


@pytest.mark.asyncio
async def test_an_idle_session_ends(make_user):
    access, cookie = await _login(await make_user())
    # What Redis does after REFRESH_TOKEN_IDLE_DAYS
    await get_redis().pexpire(f"session:{_claims(access)['sid']}", 1)
    await asyncio.sleep(0.05)
    assert (await _post("/auth/refresh", cookie=cookie)).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("cookie", [None, "unknown"])
async def test_refresh_without_a_known_token(cookie):
    response = await _post("/auth/refresh", cookie=cookie)
    assert response.status_code == 401
    assert _set_cookie(response)["max-age"] == "0"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "origin",
    [None, "null", "https://evil.example", f"{settings.FRONTEND_URL}.evil.example"],
)
async def test_other_origins_cannot_use_the_cookie(client, make_user, origin):
    access, cookie = await _login(await make_user())

    for path in ("/auth/refresh", "/auth/logout"):
        response = await _post(path, cookie=cookie, origin=origin)
        assert response.status_code == 403
        assert _set_cookie(response) is None

    assert await _me_status(client, access) == 200
    assert (await _post("/auth/refresh", cookie=cookie)).status_code == 200


@pytest.mark.asyncio
async def test_refresh_is_rate_limited_per_session(make_user, monkeypatch):
    monkeypatch.setattr(settings, "REFRESH_LIMIT_PER_MINUTE", 2)
    user = await make_user()
    _, cookie = await _login(user)
    for _ in range(2):
        cookie = _set_cookie(await _post("/auth/refresh", cookie=cookie)).value
    limited = await _post("/auth/refresh", cookie=cookie)
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0
    assert _set_cookie(limited) is None
    # Another session has its own limit
    _, other = await _login(user)
    assert (await _post("/auth/refresh", cookie=other)).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["suspend", "password"])
async def test_suspending_or_a_new_password_ends_every_session(
    client, make_user, change
):
    admin = await make_user(is_admin=True)
    user = await make_user()
    admin_access, _ = await _login(admin)
    logins = [await _login(user), await _login(user)]
    await _change(client, admin, user, change)

    for access, cookie in logins:
        assert (await _post("/auth/refresh", cookie=cookie)).status_code == 401
        assert await _me_status(client, access) == 401
    assert await _me_status(client, admin_access) == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["suspend", "password"])
async def test_a_login_under_way_does_not_survive_the_change(
    client, make_user, monkeypatch, change
):
    """The change lands while the login is still checking the old password."""
    admin = await make_user(is_admin=True)
    user = await make_user()
    checking, go_on = threading.Event(), threading.Event()
    verify_password = auth_utils.verify_password

    def slow_verify(password, password_hash):
        result = verify_password(password, password_hash)
        if password == user.password and password_hash == user.password_hash:
            checking.set()
            go_on.wait(10)
        return result

    monkeypatch.setattr(auth_utils, "verify_password", slow_verify)
    user_login = asyncio.create_task(
        _post("/auth/login", data={"username": user.name, "password": user.password})
    )
    await asyncio.to_thread(checking.wait, 10)
    await _change(client, admin, user, change)
    go_on.set()

    response = await user_login
    assert response.status_code == 401
    assert _set_cookie(response) is None
    for sid in await get_redis().zrange(f"user_sessions:{user.id}", 0, -1):
        assert not await get_redis().exists(f"session:{sid}")


@pytest.mark.asyncio
async def test_an_oauth_login_under_way_does_not_survive_a_suspension(
    client, make_user, session_maker, monkeypatch
):
    admin = await make_user(is_admin=True)
    user = await make_user(is_local=False)
    create_session = auth_service.create_session

    async def suspended_first(user_id):
        # After the exchange looked the user up, before it has a session to revoke
        monkeypatch.setattr(auth_service, "create_session", create_session)
        await _change(client, admin, user, "suspend")
        return await create_session(user_id)

    monkeypatch.setattr(
        auth_service,
        "oauth_callback",
        AsyncMock(
            return_value={
                "provider": "nycu",
                "sub": f"sub-{user.id}",
                "email": user.email,
                "name": user.name,
            }
        ),
    )
    async with session_maker() as db:
        row = await db.get(User, user.id)
        row.oauth_provider, row.oauth_sub = "nycu", f"sub-{user.id}"
        await db.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as browser:
        start = await browser.get("/auth/oauth/login")
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        callback = await browser.get(
            "/auth/oauth/callback", params={"code": "c", "state": state}
        )
        code = parse_qs(urlparse(callback.headers["location"]).query)["code"][0]
        monkeypatch.setattr(auth_service, "create_session", suspended_first)
        response = await browser.post(
            "/auth/oauth/exchange",
            json={"code": code},
            headers={"Origin": settings.FRONTEND_URL},
        )
    assert response.status_code == 400
    assert _set_cookie(response) is None
    for sid in await get_redis().zrange(f"user_sessions:{user.id}", 0, -1):
        assert not await get_redis().exists(f"session:{sid}")


@pytest.mark.asyncio
async def test_a_user_suspended_elsewhere_cannot_refresh(make_user, session_maker):
    """Not through the endpoint, e.g. directly in the database."""
    user = await make_user()
    _, cookie = await _login(user)
    async with session_maker() as db:
        (await db.get(User, user.id)).deleted_at = datetime.now(UTC)
        await db.commit()
    assert (await _post("/auth/refresh", cookie=cookie)).status_code == 401

    # Nor after being restored
    async with session_maker() as db:
        (await db.get(User, user.id)).deleted_at = None
        await db.commit()
    assert (await _post("/auth/refresh", cookie=cookie)).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("credentials", ["both", "cookie", "access"])
async def test_logout_ends_the_session_even_with_an_expired_access_token(
    client, make_user, session_maker, credentials
):
    user = await make_user()
    access, cookie = await _login(user)
    response = await _post(
        "/auth/logout",
        cookie=cookie if credentials != "access" else None,
        access=_expired(access) if credentials != "cookie" else None,
    )
    assert response.status_code == 200
    assert _set_cookie(response)["max-age"] == "0"

    assert (await _post("/auth/refresh", cookie=cookie)).status_code == 401
    # Also for access tokens of the session that have not expired
    assert await _me_status(client, access) == 401
    async with session_maker() as db:
        assert (await db.get(User, user.id)).last_logout is not None


@pytest.mark.asyncio
async def test_logout_leaves_another_users_cookie_alone(client, make_user):
    """Two tabs can be logged in as different users; the cookie is the last one's."""
    first_access, first_cookie = await _login(await make_user())
    second_access, second_cookie = await _login(await make_user())

    response = await _post("/auth/logout", cookie=second_cookie, access=first_access)
    assert response.status_code == 200
    assert _set_cookie(response) is None
    assert await _me_status(client, first_access) == 401
    assert (await _post("/auth/refresh", cookie=first_cookie)).status_code == 401
    assert await _me_status(client, second_access) == 200
    assert (await _post("/auth/refresh", cookie=second_cookie)).status_code == 200


@pytest.mark.asyncio
async def test_logout_rejects_forged_access_tokens(client, make_user):
    access, cookie = await _login(await make_user())
    forged = jwt.encode(_claims(access), "x" * 32, algorithm=settings.ALGORITHM)
    response = await _post("/auth/logout", access=forged, origin=None)
    assert response.status_code == 403
    assert (await _post("/auth/refresh", cookie=cookie)).status_code == 200


@pytest.mark.asyncio
async def test_logout_rejects_long_expired_access_tokens(client, make_user):
    """An old leaked token must not log its owner out."""
    access, cookie = await _login(await make_user())
    response = await _post(
        "/auth/logout", access=_expired(access, timedelta(hours=25)), origin=None
    )
    assert response.status_code == 403
    assert await _me_status(client, access) == 200

    recent = _expired(access, timedelta(hours=23))
    assert (await _post("/auth/logout", access=recent, origin=None)).status_code == 200
    assert (await _post("/auth/refresh", cookie=cookie)).status_code == 401


@pytest.mark.asyncio
async def test_access_tokens_from_before_sessions_keep_working(client, make_user):
    user = await make_user()
    access = jwt.encode(
        {
            "uid": user.id,
            "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert await _me_status(client, access) == 200
    assert (await _post("/auth/logout", access=access)).status_code == 200
    assert await _me_status(client, access) == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["logout", "expiry"])
async def test_reading_a_discussion_ends_with_the_login(
    client, make_user, session_maker, monkeypatch, ending
):
    """The socket closes although its user sends nothing, and a refreshed access
    token opens a new one."""
    if ending == "logout":
        monkeypatch.setattr(courses_service, "DISCUSSION_LOGIN_CHECK_SECONDS", 0.05)
    user = await make_user()
    async with session_maker() as db:
        course = Course(name=f"Sessions {user.name}", category=CourseCategory.GRADUATE)
        db.add(course)
        await db.commit()
        archive = Archive(
            name="Sessions",
            academic_year=2024,
            archive_type=ArchiveType.FINAL,
            professor="Prof",
            has_answers=False,
            object_name=f"archives/sessions-{user.id}.pdf",
            uploader_id=user.id,
            course_id=course.id,
        )
        db.add(archive)
        await db.commit()
        course_id, archive_id = course.id, archive.id

    access, cookie = await _login(user)

    async def open_url(token):
        response = await _post(
            "/auth/ws-ticket",
            access=token,
            json={"purpose": f"discussion:{archive_id}"},
        )
        assert response.status_code == 200
        return (
            f"/courses/{course_id}/archives/{archive_id}/discussion/ws"
            f"?ticket={response.json()['ticket']}"
        )

    if ending == "expiry":
        claims = _claims(access)
        claims["exp"] = int(datetime.now(UTC).timestamp()) + 2
        access = jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

    url = await open_url(access)
    with TestClient(app) as ws_client:
        with ws_client.websocket_connect(url) as ws:
            assert ws.receive_json()["type"] == "history"
            if ending == "logout":
                await _post("/auth/logout", cookie=cookie)
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
        assert closed.value.code == 4401

        renewed = await _post("/auth/refresh", cookie=cookie)
        if ending == "logout":
            assert renewed.status_code == 401
            return
        url = await open_url(renewed.json()["access_token"])
        with ws_client.websocket_connect(url) as ws:
            assert ws.receive_json()["type"] == "history"


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["logout", "expiry"])
async def test_following_an_ai_task_ends_with_the_login(make_user, monkeypatch, ending):
    from app.api.services import ai_exam

    user = await make_user()
    access, cookie = await _login(user)
    login = {**_claims(access), "token": access}
    if ending == "logout":
        await _post("/auth/logout", cookie=cookie)
    else:
        login["exp"] = datetime.now(UTC).timestamp() - 1

    class FakeQueue:
        async def get(self, _key):
            return json.dumps({"user_id": user.id}).encode()

    class RunningJob:
        def __init__(self, *_args):
            pass

        async def status(self):
            return ai_exam.JobStatus.in_progress

    async def get_redis_pool():
        return FakeQueue()

    closed = []

    async def send_json(_data):
        pass

    async def close(code):
        closed.append(code)

    monkeypatch.setattr("app.worker.get_redis_pool", get_redis_pool)
    monkeypatch.setattr(ai_exam, "Job", RunningJob)
    await ai_exam._stream_task_status(
        SimpleNamespace(send_json=send_json, close=close), "task", login
    )
    assert closed == [4401]
