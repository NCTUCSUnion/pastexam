from datetime import timedelta

from app.utils import storage


class FakeStorage:
    def __init__(self, *, exists=False):
        self.exists = exists
        self.called_make_bucket = False

    def bucket_exists(self, bucket):
        return self.exists

    def make_bucket(self, bucket):
        self.called_make_bucket = True

    def presigned_get_object(self, bucket_name, object_name, expires):
        return (
            f"http://{storage.settings.RUSTFS_ENDPOINT}/{bucket_name}/"
            f"{object_name}?expires={int(expires.total_seconds())}"
        )


def test_get_storage_client_creates_bucket(monkeypatch):
    fake = FakeStorage()
    monkeypatch.setattr(storage, "_storage_client", None)
    monkeypatch.setattr(storage, "Minio", lambda *args, **kwargs: fake)

    client = storage.get_storage_client()
    assert client is fake
    assert fake.called_make_bucket is True


def test_presigned_get_url_rewrites_endpoint(monkeypatch):
    fake = FakeStorage(exists=True)
    monkeypatch.setattr(storage, "_storage_client", fake)

    url = storage.presigned_get_url(
        "path/to/file.pdf",
        expires=timedelta(minutes=10),
    )
    assert url.startswith(storage.settings.EXTERNAL_ENDPOINT)
    assert "path/to/file.pdf" in url


def test_presigning_needs_no_request_to_storage(monkeypatch):
    """Without a region the client asks the server for the bucket's location
    (a blocking request) before it can sign a URL."""
    monkeypatch.setattr(storage, "_storage_client", None)
    monkeypatch.setattr(storage.Minio, "bucket_exists", lambda *_a, **_k: True)
    # Nothing listens here, so any request would fail
    monkeypatch.setattr(storage.settings, "RUSTFS_ENDPOINT", "127.0.0.1:9")

    url = storage.presigned_get_url("a.pdf", expires=timedelta(minutes=1))
    assert "a.pdf" in url
