from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from minio import Minio

from app.core.config import settings

_storage_client = None

SIGNED_URL_LIFETIME = timedelta(hours=2)
SIGNED_URL_CACHE_CONTROL = "private, max-age=3600"


def get_storage_client() -> Minio:
    global _storage_client
    if _storage_client is None:
        _storage_client = Minio(
            endpoint=settings.RUSTFS_ENDPOINT,
            access_key=settings.RUSTFS_ACCESS_KEY,
            secret_key=settings.RUSTFS_SECRET_KEY,
            secure=False,
            # A known region lets URLs be signed locally; without one every new
            # client first asks the server for the bucket's location
            region=settings.RUSTFS_REGION,
        )
        if not _storage_client.bucket_exists(settings.RUSTFS_BUCKET_NAME):
            _storage_client.make_bucket(settings.RUSTFS_BUCKET_NAME)
    return _storage_client


def _attachment(file_name: str) -> str:
    # The plain name is only for clients without RFC 6266 support
    return (
        'attachment; filename="archive.pdf"; '
        f"filename*=UTF-8''{quote(file_name, safe='')}"
    )


def presigned_get_url(
    object_name: str,
    *,
    download_name: str | None = None,
    now: datetime | None = None,
) -> str:
    """
    Get a presigned GET URL for the frontend to preview or download a PDF.

    URLs are signed at the start of the current hour and stay valid for two, so
    every call within an hour returns the same URL (the browser can reuse what it
    already loaded) and a URL is always valid for at least another hour. Objects
    never change (their names are unique), so the browser may cache them for an
    hour. With `download_name` the browser saves the file under that name.
    """
    signed_at = (now or datetime.now(UTC)).replace(minute=0, second=0, microsecond=0)
    response_headers = {"response-cache-control": SIGNED_URL_CACHE_CONTROL}
    if download_name:
        response_headers["response-content-disposition"] = _attachment(download_name)

    client = get_storage_client()
    presigned_url = client.presigned_get_object(
        bucket_name=settings.RUSTFS_BUCKET_NAME,
        object_name=object_name,
        expires=SIGNED_URL_LIFETIME,
        response_headers=response_headers,
        request_date=signed_at,
    )

    return presigned_url.replace(
        f"http://{settings.RUSTFS_ENDPOINT}", f"{settings.EXTERNAL_ENDPOINT}", 1
    )
