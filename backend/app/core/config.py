import logging

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    DB_HOST: str
    DB_PORT: int
    DB_USER: str
    DB_PASSWORD: str
    DB_NAME: str

    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    # A login lasts this long without being used, and at most this long in total
    REFRESH_TOKEN_IDLE_DAYS: int = 7
    REFRESH_TOKEN_MAX_DAYS: int = 30
    # How long a just-rotated refresh token still gets the same successor. The page
    # asks again within this time when a response is lost (frontend utils/session.js)
    REFRESH_TOKEN_GRACE_SECONDS: int = 5

    OAUTH_CLIENT_ID: str
    OAUTH_CLIENT_SECRET: str
    OAUTH_AUTHORIZE_URL: str
    OAUTH_TOKEN_URL: str
    OAUTH_REDIRECT_URI: str
    OAUTH_USERINFO_URL: str
    FRONTEND_URL: str

    # Optional "Sign in with Google" for school Google accounts, a fallback for when
    # the NYCU login is down. Disabled while GOOGLE_CLIENT_ID is empty.
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    # Defaults to {FRONTEND_URL}/api/auth/google/callback
    GOOGLE_REDIRECT_URI: str = ""
    GOOGLE_ALLOWED_DOMAIN: str = "nycu.edu.tw"

    RUSTFS_ENDPOINT: str
    RUSTFS_ACCESS_KEY: str
    RUSTFS_SECRET_KEY: str
    RUSTFS_BUCKET_NAME: str
    EXTERNAL_ENDPOINT: str
    # RustFS, like MinIO, uses us-east-1 unless configured otherwise
    RUSTFS_REGION: str = "us-east-1"

    REDIS_URL: str

    # ClamAV service that scans uploads. Empty skips the scan.
    CLAMAV_HOST: str = ""
    CLAMAV_PORT: int = 3310

    # Rate limits (per user, or per login name for failed logins)
    UPLOAD_LIMIT_PER_HOUR: int = 30
    ATTACHMENT_LIMIT_PER_HOUR: int = 100
    REPORT_LIMIT_PER_HOUR: int = 20
    DISCUSSION_MESSAGE_LIMIT_PER_MINUTE: int = 10
    LOGIN_FAILURE_LIMIT: int = 10
    LOGIN_FAILURE_WINDOW_SECONDS: int = 15 * 60
    # Per login session; restoring a window with many tabs refreshes once per tab
    REFRESH_LIMIT_PER_MINUTE: int = 60

    DEFAULT_ADMIN_NAME: str
    DEFAULT_ADMIN_PASSWORD: str
    DEFAULT_ADMIN_EMAIL: str

    @field_validator("SECRET_KEY")
    @classmethod
    def _check_secret_key(cls, value: str) -> str:
        # Signs every JWT; an empty key would make tokens forgeable
        if not value.strip():
            raise ValueError("SECRET_KEY must be set (e.g. `openssl rand -hex 32`)")
        if len(value) < 32:
            logger.warning("SECRET_KEY is shorter than 32 characters")
        return value

    @property
    def google_login_enabled(self) -> bool:
        return bool(self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET)

    @property
    def google_redirect_uri(self) -> str:
        return (
            self.GOOGLE_REDIRECT_URI
            or f"{self.FRONTEND_URL.rstrip('/')}/api/auth/google/callback"
        )

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()
