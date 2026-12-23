import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import delete, select

from app.core.config import settings
from app.models.models import User
from app.utils.jwt import jwt


@pytest.fixture()
def google_enabled(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "google-client")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "google-secret")


def school_email(prefix: str = "student") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@nycu.edu.tw"


async def google_sign_in(client, monkeypatch, **profile):
    """Run /google/login and /google/callback with a faked Google profile."""
    sub = profile.pop("sub", None) or f"google-{uuid.uuid4().hex[:8]}"
    login = await client.get("/auth/google/login", follow_redirects=False)
    assert login.status_code in {302, 307}
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]

    async def fake_google_callback(code, state_param, stored_state):
        assert code == "google-code"
        assert state_param == stored_state == state
        return {
            "provider": "google",
            "sub": sub,
            "email_verified": True,
            "hd": "nycu.edu.tw",
            "name": "Student Name",
            **profile,
        }

    monkeypatch.setattr("app.api.services.auth.google_callback", fake_google_callback)
    callback = await client.get(
        "/auth/google/callback",
        params={"code": "google-code", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code in {302, 307}
    return parse_qs(urlparse(callback.headers["location"]).query)


async def exchange_uid(client, query) -> int:
    response = await client.post(
        "/auth/oauth/exchange",
        json={"code": query["code"][0]},
        headers={"Origin": settings.FRONTEND_URL},
    )
    assert response.status_code == 200
    assert "refresh_token" in response.cookies
    payload = jwt.decode(
        response.json()["access_token"],
        settings.SECRET_KEY,
        algorithms=[settings.ALGORITHM],
    )
    return payload["uid"]


async def delete_users(session_maker, *emails):
    async with session_maker() as session:
        await session.execute(delete(User).where(User.email.in_(emails)))
        await session.commit()


@pytest.mark.asyncio
async def test_providers_reports_google_off_by_default(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    response = await client.get("/auth/providers")
    assert response.status_code == 200
    assert response.json() == {"google": False}


@pytest.mark.asyncio
async def test_providers_reports_google_when_configured(client, google_enabled):
    response = await client.get("/auth/providers")
    assert response.json() == {"google": True}


@pytest.mark.asyncio
async def test_google_login_disabled_returns_404(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    response = await client.get("/auth/google/login", follow_redirects=False)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_google_login_redirects_to_google_for_school_accounts(
    client, google_enabled
):
    response = await client.get("/auth/google/login", follow_redirects=False)
    assert response.status_code in {302, 307}
    location = urlparse(response.headers["location"])
    query = parse_qs(location.query)
    assert location.netloc == "accounts.google.com"
    assert query["client_id"] == ["google-client"]
    assert query["hd"] == ["nycu.edu.tw"]
    assert query["scope"] == ["openid email profile"]
    assert query["redirect_uri"] == [
        f"{settings.FRONTEND_URL.rstrip('/')}/api/auth/google/callback"
    ]
    assert query["state"][0]


@pytest.mark.asyncio
async def test_google_signs_in_the_existing_nycu_account(
    client, monkeypatch, google_enabled, make_user, session_maker
):
    email = school_email()
    # Stored with different case than Google returns it
    existing = await make_user(
        email=email.upper(),
        is_local=False,
        oauth_provider="nycu",
        oauth_sub=f"nycu-{uuid.uuid4().hex[:8]}",
        password_hash=None,
    )

    google_sub = f"google-{uuid.uuid4().hex[:8]}"
    query = await google_sign_in(client, monkeypatch, email=email, sub=google_sub)

    assert "code" in query
    assert await exchange_uid(client, query) == existing.id
    async with session_maker() as session:
        users = (
            (
                await session.execute(
                    select(User).where(User.email.in_([email, email.upper()]))
                )
            )
            .scalars()
            .all()
        )
        assert len(users) == 1
        assert users[0].oauth_provider == "nycu"
        assert users[0].google_sub == google_sub
        assert users[0].last_login is not None


@pytest.mark.asyncio
async def test_google_creates_account_that_nycu_login_later_takes_over(
    client, monkeypatch, google_enabled, session_maker
):
    email = school_email("newcomer")
    google_sub = f"google-{uuid.uuid4().hex[:8]}"
    try:
        query = await google_sign_in(
            client, monkeypatch, email=email, name="New Comer", sub=google_sub
        )
        uid = await exchange_uid(client, query)

        async with session_maker() as session:
            user = await session.get(User, uid)
            assert user.email == email
            assert user.oauth_provider == "google"
            assert user.google_sub == google_sub
            assert user.name == email.split("@")[0]
            # The real name from Google is not shown in discussions
            assert user.nickname == email.split("@")[0]
            assert user.is_local is False

        # Once the NYCU login works again, the same student keeps this account
        login = await client.get("/auth/oauth/login", follow_redirects=False)
        state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]

        async def fake_oauth_callback(code, state_param, stored_state):
            return {
                "provider": "nycu",
                "sub": "student-id-123",
                "email": email,
                "name": "student-id-123",
            }

        monkeypatch.setattr("app.api.services.auth.oauth_callback", fake_oauth_callback)
        callback = await client.get(
            "/auth/oauth/callback",
            params={"code": "nycu-code", "state": state},
            follow_redirects=False,
        )
        nycu_query = parse_qs(urlparse(callback.headers["location"]).query)
        assert await exchange_uid(client, nycu_query) == uid

        async with session_maker() as session:
            user = await session.get(User, uid)
            assert user.oauth_provider == "nycu"
            assert user.oauth_sub == "student-id-123"
            assert user.google_sub == google_sub

        # The Google account stays bound, so Google sign-in still reaches it
        query = await google_sign_in(client, monkeypatch, email=email, sub=google_sub)
        assert await exchange_uid(client, query) == uid
    finally:
        await delete_users(session_maker, email)


@pytest.mark.asyncio
async def test_google_refuses_an_address_bound_to_another_google_account(
    client, monkeypatch, google_enabled, make_user, session_maker
):
    # E.g. the school reissued the address: a new Google account, a new subject
    email = school_email("reissued")
    existing = await make_user(
        email=email,
        is_local=False,
        oauth_provider="nycu",
        oauth_sub=f"nycu-{uuid.uuid4().hex[:8]}",
        google_sub="google-original",
        password_hash=None,
    )

    query = await google_sign_in(client, monkeypatch, email=email, sub="google-new")

    assert query == {"error": ["conflict"]}
    async with session_maker() as session:
        user = await session.get(User, existing.id)
        assert user.google_sub == "google-original"


@pytest.mark.asyncio
async def test_google_does_not_sign_in_to_local_password_accounts(
    client, monkeypatch, google_enabled, make_user, session_maker
):
    email = school_email("local")
    existing = await make_user(email=email, is_local=True, is_admin=True)

    query = await google_sign_in(client, monkeypatch, email=email)

    assert query == {"error": ["conflict"]}
    async with session_maker() as session:
        user = await session.get(User, existing.id)
        assert user.google_sub is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profile",
    [
        {"email": "someone@gmail.com", "hd": None},
        {"email": "someone@nycu.edu.tw", "hd": None},
        {"email": "someone@nycu.edu.tw", "hd": "nycu.edu.tw", "email_verified": False},
        {"email": "someone@other.edu.tw", "hd": "nycu.edu.tw"},
    ],
)
async def test_google_rejects_accounts_outside_the_school(
    client, monkeypatch, google_enabled, session_maker, profile
):
    query = await google_sign_in(client, monkeypatch, **profile)
    assert query == {"error": ["domain"]}
    async with session_maker() as session:
        found = (
            await session.execute(select(User).where(User.email == profile["email"]))
        ).scalar_one_or_none()
        assert found is None


@pytest.mark.asyncio
async def test_google_refuses_suspended_accounts(
    client, monkeypatch, google_enabled, make_user
):
    from datetime import UTC, datetime

    email = school_email("suspended")
    await make_user(email=email, is_local=False, deleted_at=datetime.now(UTC))
    query = await google_sign_in(client, monkeypatch, email=email)
    assert query == {"error": ["suspended"]}


@pytest.mark.asyncio
async def test_google_callback_with_wrong_state_is_rejected(client, google_enabled):
    await client.get("/auth/google/login", follow_redirects=False)
    response = await client.get(
        "/auth/google/callback",
        params={"code": "google-code", "state": "forged"},
        follow_redirects=False,
    )
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query == {"error": ["state"]}


@pytest.mark.asyncio
async def test_google_callback_denied_by_user(client, google_enabled):
    response = await client.get(
        "/auth/google/callback",
        params={"error": "access_denied"},
        follow_redirects=False,
    )
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query == {"error": ["denied"]}
