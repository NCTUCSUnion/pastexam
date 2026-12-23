from types import SimpleNamespace

import pytest

from app.utils.client_info import describe_device, get_client_ip

MOZILLA = "Mozilla/5.0"
CHROME = "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0"


@pytest.mark.parametrize(
    ("user_agent", "device"),
    [
        (f"{MOZILLA} (Windows NT 10.0) {CHROME} Safari/537.36", "Chrome，Windows"),
        (f"{MOZILLA} (Windows NT 10.0) {CHROME} Safari/537.36 Edg/143", "Edge，Windows"),
        (f"{MOZILLA} (Linux; Android 15) {CHROME} Safari/537.36", "Chrome，Android"),
        (
            f"{MOZILLA} (iPhone; CPU iPhone OS 19_0 like Mac OS X) Safari/604.1",
            "Safari，iPhone",
        ),
        (f"{MOZILLA} (Macintosh; rv:140.0) Gecko Firefox/140.0", "Firefox，macOS"),
        ("curl/8.5.0", None),
        ("", None),
    ],
)
def test_device(user_agent, device):
    assert describe_device(user_agent) == device


@pytest.mark.parametrize(
    ("headers", "ip"),
    [
        ({"x-real-ip": "140.113.0.5"}, "140.113.0.5"),
        ({"x-real-ip": "2001:DB8::1"}, "2001:db8::1"),
        ({"x-real-ip": "<script>"}, None),
        ({}, "10.0.0.1"),
    ],
)
def test_client_ip(headers, ip):
    request = SimpleNamespace(headers=headers, client=SimpleNamespace(host="10.0.0.1"))
    assert get_client_ip(request) == ip
