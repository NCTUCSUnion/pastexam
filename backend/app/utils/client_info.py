"""Where a request came from, for the operation log."""

import ipaddress
import re

from fastapi import Request

MAX_USER_AGENT_LENGTH = 300

# In order: later names also appear in the user agents of the browsers above them
_BROWSERS = (
    ("Edge", r"Edg(?:e|A|iOS)?/"),
    ("Opera", r"OPR/|OPiOS/|Opera"),
    ("Samsung Internet", r"SamsungBrowser/"),
    ("LINE", r"\bLine/"),
    ("Firefox", r"Firefox/|FxiOS/"),
    ("Chrome", r"Chrome/|CriOS/"),
    ("Safari", r"Safari/"),
)
_SYSTEMS = (
    ("iPhone", r"iPhone"),
    ("iPad", r"iPad"),
    ("Android", r"Android"),
    ("Windows", r"Windows"),
    ("ChromeOS", r"CrOS"),
    ("macOS", r"Macintosh"),
    ("Linux", r"Linux"),
)


def get_client_ip(request: Request) -> str | None:
    """The visitor's address as nginx saw it.

    nginx sets X-Real-IP itself. The first address of X-Forwarded-For, which uvicorn
    takes for request.client, is whatever the visitor sent.
    """
    address = request.headers.get("x-real-ip") or (
        request.client.host if request.client else ""
    )
    try:
        return str(ipaddress.ip_address(address.strip()))
    except ValueError:
        return None


def describe_device(user_agent: str) -> str | None:
    """A short text such as "Chrome，Windows"; None for an unknown client."""

    def find(names) -> str | None:
        return next((n for n, p in names if re.search(p, user_agent)), None)

    return "，".join(filter(None, (find(_BROWSERS), find(_SYSTEMS)))) or None
