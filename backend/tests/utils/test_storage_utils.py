import pytest
from minio.error import S3Error

from app.utils import storage


class FakeStorage:
    def __init__(self, *, exists=False):
        self.exists = exists
        self.called_make_bucket = False

    def bucket_exists(self, bucket):
        return self.exists

    def make_bucket(self, bucket):
        self.called_make_bucket = True

    def presigned_get_object(self, bucket_name, object_name, expires, **_kwargs):
        return (
            f"http://{storage.settings.RUSTFS_ENDPOINT}/{bucket_name}/"
            f"{object_name}?expires={int(expires.total_seconds())}"
        )


def test_get_storage_client_creates_bucket(monkeypatch):
    fake = FakeStorage()
    monkeypatch.setattr(storage, "_storage_client", None)
    monkeypatch.setattr(storage, "_bucket_ready", False)
    monkeypatch.setattr(storage, "Minio", lambda *args, **kwargs: fake)

    client = storage.get_storage_client()
    assert client is fake
    assert fake.called_make_bucket is True


def test_presigned_get_url_rewrites_endpoint(monkeypatch):
    fake = FakeStorage(exists=True)
    monkeypatch.setattr(storage, "_storage_client", fake)

    url = storage.presigned_get_url("path/to/file.pdf")
    assert url.startswith(storage.settings.EXTERNAL_ENDPOINT)
    assert "path/to/file.pdf" in url


def test_presigning_needs_no_request_to_storage(monkeypatch):
    """Without a region the client asks the server for the bucket's location
    (a blocking request) before it can sign a URL."""
    monkeypatch.setattr(storage, "_storage_client", None)
    # Nothing listens here, so any request would fail
    monkeypatch.setattr(storage.settings, "RUSTFS_ENDPOINT", "127.0.0.1:9")

    url = storage.presigned_get_url("a.pdf")
    assert "a.pdf" in url


def _signing_client(monkeypatch):
    monkeypatch.setattr(storage, "_storage_client", None)


def _query(url: str) -> dict[str, str]:
    from urllib.parse import parse_qsl, urlsplit

    return dict(parse_qsl(urlsplit(url).query))


def test_signed_urls_stay_the_same_within_an_hour(monkeypatch):
    from datetime import UTC, datetime

    _signing_client(monkeypatch)
    early = datetime(2026, 12, 23, 10, 0, 5, tzinfo=UTC)
    late = datetime(2026, 12, 23, 10, 59, 59, tzinfo=UTC)
    next_hour = datetime(2026, 12, 23, 11, 0, 0, tzinfo=UTC)

    first = storage.presigned_get_url("archives/1/a.pdf", now=early)
    # The browser can reuse what it already loaded for the same URL
    assert storage.presigned_get_url("archives/1/a.pdf", now=late) == first
    assert storage.presigned_get_url("archives/1/a.pdf", now=next_hour) != first

    query = _query(first)
    assert query["X-Amz-Date"] == "20261223T100000Z"
    # Signed at the start of the hour and valid for two: at least an hour left
    assert query["X-Amz-Expires"] == "7200"
    assert query["response-cache-control"] == "private, max-age=3600"
    assert "response-content-disposition" not in query


def test_download_urls_ask_the_browser_to_save_the_file(monkeypatch):
    _signing_client(monkeypatch)

    url = storage.presigned_get_url(
        "archives/1/a.pdf", download_name="2024_微積分 (一)_王教授_期中考.pdf"
    )

    disposition = _query(url)["response-content-disposition"]
    assert disposition == (
        "attachment; filename=\"archive.pdf\"; filename*=UTF-8''"
        "2024_%E5%BE%AE%E7%A9%8D%E5%88%86%20%28%E4%B8%80%29_"
        "%E7%8E%8B%E6%95%99%E6%8E%88_%E6%9C%9F%E4%B8%AD%E8%80%83.pdf"
    )


def test_bucket_is_checked_again_after_storage_was_down(monkeypatch):
    fake = FakeStorage()
    monkeypatch.setattr(storage, "_storage_client", fake)
    monkeypatch.setattr(storage, "_bucket_ready", False)

    def down(_bucket):
        raise ConnectionError

    monkeypatch.setattr(fake, "bucket_exists", down)
    with pytest.raises(ConnectionError):
        storage.get_storage_client()

    monkeypatch.setattr(fake, "bucket_exists", lambda _bucket: False)
    storage.get_storage_client()
    assert fake.called_make_bucket is True


@pytest.mark.parametrize(
    "code, expected", [(None, True), ("NoSuchKey", False), ("AccessDenied", None)]
)
def test_object_exists(monkeypatch, code, expected):
    fake = FakeStorage()

    def stat_object(_bucket, _name):
        if code:
            raise S3Error(None, code, "", "", "", "")

    fake.stat_object = stat_object
    monkeypatch.setattr(storage, "_storage_client", fake)

    if expected is None:
        with pytest.raises(S3Error):
            storage.object_exists("a.pdf")
    else:
        assert storage.object_exists("a.pdf") is expected


def test_storage_that_does_not_answer_is_given_up(monkeypatch):
    _signing_client(monkeypatch)
    options = storage._get_client()._http.connection_pool_kw
    assert options["timeout"].connect_timeout + options["timeout"].read_timeout < 30
    assert options["retries"].total == 1


def test_storage_that_pauses_while_taking_a_file_still_gets_it(monkeypatch):
    import io
    import socket
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, HTTPServer

    received = []

    class SlowStorage(BaseHTTPRequestHandler):
        def do_PUT(self):
            time.sleep(4)
            received.append(len(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("ETag", '"a"')
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), SlowStorage)
    # Otherwise the file fits in the buffer and is never waiting to be sent
    server.socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(storage, "_storage_client", None)
    monkeypatch.setattr(
        storage.settings, "RUSTFS_ENDPOINT", f"127.0.0.1:{server.server_port}"
    )
    size = 5 * 1024 * 1024
    try:
        storage._get_client().put_object(
            bucket_name="bucket",
            object_name="a.pdf",
            data=io.BytesIO(b"x" * size),
            length=size,
        )
    finally:
        server.shutdown()
    assert received == [size]
