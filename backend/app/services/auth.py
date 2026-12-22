import hmac

import httpx
from fastapi import HTTPException

from app.core.config import settings


async def oauth_callback(
    code: str, state: str | None = None, stored_state: str | None = None
):
    """
    Verify CSRF token and handle OAuth callback for NYCU OAuth
    """
    if not state or not stored_state or not hmac.compare_digest(state, stored_state):
        raise HTTPException(status_code=400, detail="Invalid state parameter")
    try:
        async with httpx.AsyncClient() as client:
            token_resp = await client.post(
                settings.OAUTH_TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": settings.OAUTH_CLIENT_ID,
                    "client_secret": settings.OAUTH_CLIENT_SECRET,
                    "redirect_uri": settings.OAUTH_REDIRECT_URI,
                },
            )
    except httpx.RequestError as e:
        raise HTTPException(
            status_code=502, detail=f"Failed to connect to OAuth server: {e}"
        )

    # 502 like the Google login: the provider's own status (400 for a reused or
    # expired code) must not read as our 400 for a bad state
    if token_resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"OAuth token exchange failed ({token_resp.status_code})",
        )
    access_token = token_resp.json().get("access_token")
    if not access_token:
        raise HTTPException(status_code=502, detail="OAuth token response has no token")

    try:
        async with httpx.AsyncClient() as client:
            profile_resp = await client.get(
                settings.OAUTH_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
    except httpx.RequestError as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch user info: {e}")

    if profile_resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot fetch user info ({profile_resp.status_code})",
        )
    userinfo = profile_resp.json()
    return {
        "provider": "nycu",
        "sub": userinfo.get("username"),
        "email": userinfo.get("email"),
        "name": userinfo.get("username"),
        "avatar_url": None,
    }


GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


async def google_callback(
    code: str, state: str | None = None, stored_state: str | None = None
):
    """
    Verify CSRF token, exchange the code with Google and return the OpenID profile
    """
    if not state or not stored_state or not hmac.compare_digest(state, stored_state):
        raise HTTPException(status_code=400, detail="Invalid state parameter")
    try:
        async with httpx.AsyncClient() as client:
            token_resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": settings.google_redirect_uri,
                },
            )
    except httpx.RequestError as e:
        raise HTTPException(status_code=502, detail=f"Failed to connect to Google: {e}")

    if token_resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Google token exchange failed")
    access_token = token_resp.json().get("access_token")
    if not access_token:
        raise HTTPException(
            status_code=502, detail="Google token response has no token"
        )

    try:
        async with httpx.AsyncClient() as client:
            profile_resp = await client.get(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
    except httpx.RequestError as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch user info: {e}")

    if profile_resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Cannot fetch Google user info")
    userinfo = profile_resp.json()
    return {
        "provider": "google",
        "sub": userinfo.get("sub"),
        "email": (userinfo.get("email") or "").strip().lower(),
        "email_verified": userinfo.get("email_verified") is True,
        "hd": userinfo.get("hd"),
        "name": userinfo.get("name"),
    }
