import hmac

import httpx
from fastapi import HTTPException

from app.core.config import settings

GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def _check_state(state: str | None, stored_state: str | None) -> None:
    """CSRF check: the state must be the one this browser session started with."""
    if not state or not stored_state or not hmac.compare_digest(state, stored_state):
        raise HTTPException(status_code=400, detail="Invalid state parameter")


async def _fetch_userinfo(
    provider: str, token_url: str, token_data: dict, userinfo_url: str
) -> dict:
    """Trade the authorization code for an access token and fetch the profile.

    Every provider failure is a 502, so the provider's own status (e.g. 400 for a
    reused or expired code) cannot read as our 400 for a bad state.
    """
    # One client for both requests, so the profile request reuses the connection
    async with httpx.AsyncClient() as client:
        try:
            token_resp = await client.post(token_url, data=token_data)
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=502, detail=f"Failed to connect to {provider}: {e}"
            )
        if token_resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"{provider} token exchange failed ({token_resp.status_code})",
            )
        access_token = token_resp.json().get("access_token")
        if not access_token:
            raise HTTPException(
                status_code=502, detail=f"{provider} token response has no token"
            )

        try:
            profile_resp = await client.get(
                userinfo_url, headers={"Authorization": f"Bearer {access_token}"}
            )
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=502, detail=f"Failed to fetch {provider} user info: {e}"
            )
    if profile_resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot fetch {provider} user info ({profile_resp.status_code})",
        )
    return profile_resp.json()


async def oauth_callback(
    code: str, state: str | None = None, stored_state: str | None = None
):
    """
    Verify CSRF token and handle OAuth callback for NYCU OAuth
    """
    _check_state(state, stored_state)
    userinfo = await _fetch_userinfo(
        "NYCU OAuth",
        settings.OAUTH_TOKEN_URL,
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": settings.OAUTH_CLIENT_ID,
            "client_secret": settings.OAUTH_CLIENT_SECRET,
            "redirect_uri": settings.OAUTH_REDIRECT_URI,
        },
        settings.OAUTH_USERINFO_URL,
    )
    return {
        "provider": "nycu",
        "sub": userinfo.get("username"),
        "email": userinfo.get("email"),
        "name": userinfo.get("username"),
        "avatar_url": None,
    }


async def google_callback(
    code: str, state: str | None = None, stored_state: str | None = None
):
    """
    Verify CSRF token, exchange the code with Google and return the OpenID profile
    """
    _check_state(state, stored_state)
    userinfo = await _fetch_userinfo(
        "Google",
        GOOGLE_TOKEN_URL,
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": settings.google_redirect_uri,
        },
        GOOGLE_USERINFO_URL,
    )
    return {
        "provider": "google",
        "sub": userinfo.get("sub"),
        "email": (userinfo.get("email") or "").strip().lower(),
        "email_verified": userinfo.get("email_verified") is True,
        "hd": userinfo.get("hd"),
        "name": userinfo.get("name"),
    }
