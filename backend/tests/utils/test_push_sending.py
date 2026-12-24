import json

import http_ece
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.utils import push
from app.utils.push import PushDeviceAddress, PushMessage, check_endpoint, check_keys
from app.utils.vapid import b64url_encode, load_private_key

PRIVATE_KEY = b64url_encode(b"\x07" * 32)
DEVICE_KEY = ec.generate_private_key(ec.SECP256R1())
P256DH = b64url_encode(
    DEVICE_KEY.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
)
AUTH_SECRET = b"\x01" * 16
AUTH = b64url_encode(AUTH_SECRET)
MESSAGE = PushMessage(title="微積分", body="新考古題", url="/archive", tag="course-1")


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://fcm.googleapis.com/fcm/send/abc:def",
        "https://updates.push.services.mozilla.com/wpush/v2/abc",
        "https://wns2-by3p.notify.windows.com/w/?token=BQ%2b%2fx%3d",
        "https://web.push.apple.com/abc",
        "https://api.push.apple.com/abc",
    ],
)
def test_known_push_services_are_accepted(endpoint):
    check_endpoint(endpoint)


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/fcm/send/abc",
        "https://fcm.googleapis.com:8443/abc",
        "https://fcm.googleapis.com@evil.com/",
        "https://fcm.googleapis.com\\@evil.com/",
        "https://user@fcm.googleapis.com/abc",
        "https://evil.com/?x=.push.apple.com",
        "https://evil.com#.push.apple.com",
        "https://evil.com%2f.push.apple.com/",
        "https://push.apple.com.evil.com/",
        "https://evilpush.apple.com/",
        "https://evil-fcm.googleapis.com/",
        "https://fcm.googleapis.com./",
        "https://169.254.169.254/latest",
        "https://127.0.0.1/",
        "https://[::1]/",
        "https://rustfs:9000/",
        "//fcm.googleapis.com/abc",
        "fcm.googleapis.com",
        "https://fcm.googleapis.com/a\r\nHost: evil.com",
        "",
    ],
)
def test_other_endpoints_are_refused(endpoint):
    with pytest.raises(ValueError):
        check_endpoint(endpoint)


@pytest.mark.parametrize(
    ("p256dh", "auth"),
    [
        (P256DH, "AAAA"),
        ("AAAA", AUTH),
        (b64url_encode(b"\x04" + b"\x01" * 64), AUTH),
        ("***", AUTH),
        (P256DH, "密鑰"),
    ],
)
def test_unusable_keys_are_refused(p256dh, auth):
    check_keys(P256DH, AUTH)
    with pytest.raises(ValueError):
        check_keys(p256dh, auth)


def test_a_bad_vapid_key_is_reported_without_showing_it():
    with pytest.raises(ValidationError) as error:
        Settings(VAPID_PRIVATE_KEY="not-the-secret")
    assert "openssl rand -base64 32" in str(error.value)
    assert "not-the-secret" not in str(error.value)


def _device(device_id: int, path: str = "abc", host: str = "fcm.googleapis.com"):
    return PushDeviceAddress(device_id, f"https://{host}/{path}", P256DH, AUTH)


@pytest.fixture
def push_service(monkeypatch):
    """Answers instead of the push services; returns what was sent to them."""
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", PRIVATE_KEY)
    monkeypatch.setattr(settings, "VAPID_SUBJECT", "mailto:admin@example.com")
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/timeout":
            raise httpx.ConnectTimeout(f"timeout for {request.url}")
        if request.url.path == "/redirect":
            return httpx.Response(307, headers={"Location": "https://127.0.0.1/"})
        status = request.url.path.strip("/")
        return httpx.Response(int(status) if status.isdigit() else 201)

    client = httpx.AsyncClient

    def client_with_answers(**kwargs):
        return client(transport=httpx.MockTransport(answer), **kwargs)

    monkeypatch.setattr(push.httpx, "AsyncClient", client_with_answers)
    return requests


async def test_a_push_can_be_read_by_the_device(push_service):
    assert await push.send_push([_device(1)], MESSAGE) == []

    (request,) = push_service
    content = http_ece.decrypt(
        request.content,
        private_key=DEVICE_KEY,
        auth_secret=AUTH_SECRET,
        version="aes128gcm",
    )
    assert json.loads(content) == {
        "title": "微積分",
        "body": "新考古題",
        "url": "/archive",
        "tag": "course-1",
    }
    assert int(request.headers["TTL"]) > 0
    assert request.headers["Topic"] == "course-1"

    scheme, _, rest = request.headers["Authorization"].partition(" ")
    parts = dict(part.strip().split("=", 1) for part in rest.split(","))
    assert scheme == "vapid"
    assert parts["k"] == push.public_key()
    claims = jwt.decode(
        parts["t"],
        load_private_key(PRIVATE_KEY).public_key(),
        algorithms=["ES256"],
        audience="https://fcm.googleapis.com",
    )
    assert claims["sub"] == "mailto:admin@example.com"


async def test_long_texts_fit_in_a_push(push_service):
    message = PushMessage(title="長" * 5000, body="\x01" * 5000, url="/", tag="t")
    await push.send_push([_device(1)], message)
    assert len(push_service[0].content) <= 4096


async def test_failures_stop_no_other_device_and_log_no_endpoint(push_service, caplog):
    devices = [
        _device(1, "410"),
        _device(2, "404"),
        _device(3, "500"),
        _device(4, "timeout"),
        _device(5, "redirect"),
        _device(6, "secret", "web.push.apple.com"),
    ]
    with caplog.at_level("DEBUG"):
        assert await push.send_push(devices, MESSAGE) == [1, 2]

    # The redirect was not followed
    assert len(push_service) == len(devices)
    assert "fcm.googleapis.com: 500" in caplog.text
    assert "ConnectTimeout" in caplog.text
    assert "https://" not in caplog.text
    assert P256DH not in caplog.text


async def test_nothing_is_sent_while_push_is_disabled(push_service, monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "")
    assert push.public_key() is None
    assert await push.send_push([_device(1)], MESSAGE) == []
    assert push_service == []
