import re
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import urllib3
from minio import Minio
from minio.error import S3Error

from app.core.config import settings

_storage_client = None
_bucket_ready = False

SIGNED_URL_LIFETIME = timedelta(hours=2)
SIGNED_URL_CACHE_CONTROL = "private, max-age=3600"


def _get_client() -> Minio:
    """The client without any request to storage, which is all that signing needs."""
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
            # By default requests wait for minutes, and with a few of them the threads
            # that logins and course pages need as well are all taken
            http_client=urllib3.PoolManager(
                # Sending a file counts as connecting, so a short stall must fit in there
                timeout=urllib3.Timeout(connect=12, read=15),
                retries=urllib3.Retry(
                    total=1, backoff_factor=0.2, status_forcelist=[500, 502, 503, 504]
                ),
            ),
        )
    return _storage_client


def get_storage_client() -> Minio:
    """The client for reading and writing files, once the bucket exists."""
    global _bucket_ready
    client = _get_client()
    if not _bucket_ready:
        if not client.bucket_exists(settings.RUSTFS_BUCKET_NAME):
            client.make_bucket(settings.RUSTFS_BUCKET_NAME)
        _bucket_ready = True
    return client


def object_exists(object_name: str) -> bool:
    """Whether storage has this file; raises when storage cannot be asked."""
    try:
        _get_client().stat_object(settings.RUSTFS_BUCKET_NAME, object_name)
    except S3Error as error:
        if error.code in ("NoSuchKey", "NoSuchObject", "NoSuchBucket"):
            return False
        raise
    return True


def get_object_size(object_name: str) -> int:
    return _get_client().stat_object(settings.RUSTFS_BUCKET_NAME, object_name).size


def _attachment(file_name: str) -> str:
    # The plain name is only for clients without RFC 6266 support
    extension = re.search(r"\.[A-Za-z0-9]+$", file_name)
    return (
        f'attachment; filename="archive{extension[0] if extension else ""}"; '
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

    client = _get_client()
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
