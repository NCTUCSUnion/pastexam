"""The cookies this app sets, in one place.

Other sites run under the same parent domain, and any of them can set a cookie for all
of its subdomains. Browsers only accept a `__Host-` cookie from this very host (Secure,
Path=/, no Domain), so over https nobody else can plant one. Plain http, i.e.
development, cannot have such cookies and uses the bare names.
"""

from urllib.parse import urlsplit

from fastapi import Request, Response

from app.core.config import settings


def _is_https() -> bool:
    return urlsplit(settings.FRONTEND_URL).scheme == "https"


def _name(name: str) -> str:
    return f"__Host-{name}" if _is_https() else name


def session_cookie_options() -> dict:
    """For SessionMiddleware, whose session carries an OAuth login while it runs."""
    return {
        "session_cookie": _name("session"),
        "path": "/",
        "https_only": _is_https(),
    }


def _refresh_cookie_options() -> dict:
    return {
        "key": _name("refresh_token"),
        "path": "/",
        "httponly": True,
        "samesite": "strict",
        "secure": _is_https(),
    }


def set_refresh_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(value=token, max_age=max_age, **_refresh_cookie_options())


def delete_refresh_cookie(response: Response) -> None:
    response.delete_cookie(**_refresh_cookie_options())


def read_refresh_cookie(request: Request) -> str | None:
    return request.cookies.get(_name("refresh_token"))
