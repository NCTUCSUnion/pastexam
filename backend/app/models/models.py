from datetime import UTC, date, datetime
from enum import Enum as PyEnum
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from pydantic import Field as PydanticField
from sqlalchemy import (
    ARRAY,
    BigInteger,
    Column,
    DateTime,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, Relationship, SQLModel


class CourseCategory(str, PyEnum):
    FRESHMAN = "freshman"
    SOPHOMORE = "sophomore"
    JUNIOR = "junior"
    SENIOR = "senior"
    GRADUATE = "graduate"
    INTERDISCIPLINARY = "interdisciplinary"
    GENERAL = "general"


class ArchiveType(str, PyEnum):
    QUIZ = "quiz"
    MIDTERM = "midterm"
    FINAL = "final"
    OTHER = "other"


# As the website names them, so people can search for what they see
ARCHIVE_TYPE_LABELS = {
    ArchiveType.MIDTERM: "期中考",
    ArchiveType.FINAL: "期末考",
    ArchiveType.QUIZ: "小考",
    ArchiveType.OTHER: "其他",
}


class NotificationSeverity(str, PyEnum):
    INFO = "info"
    DANGER = "danger"


class PushType(str, PyEnum):
    """What a device can be notified of. A new type is on for existing devices."""

    ANNOUNCEMENT = "announcement"
    COURSE_EXAM = "course_exam"
    REPORT_RESULT = "report_result"


class User(SQLModel, table=True):
    __tablename__ = "users"
    __table_args__ = (
        # OAuth sign-in looks users up by provider and subject
        Index(
            "ix_users_oauth_provider_oauth_sub",
            "oauth_provider",
            "oauth_sub",
            unique=True,
        ),
        # Sign-in matches accounts by email ignoring case
        Index("ix_users_email_lower", text("lower(email)")),
    )
    id: int | None = Field(default=None, primary_key=True)
    oauth_provider: str | None = Field(default=None)
    oauth_sub: str | None = Field(default=None)
    # Google account bound on the first Google sign-in; kept when NYCU takes over
    google_sub: str | None = Field(default=None, unique=True, index=True)
    email: str = Field(unique=True, index=True)
    name: str = Field(unique=True, index=True)
    nickname: str | None = Field(default=None, index=True)
    is_admin: bool = Field(default=False)
    password_hash: str | None = Field(default=None)
    is_local: bool = Field(default=False)
    deleted_at: datetime | None = Field(
        sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    last_login: datetime | None = Field(
        sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    last_logout: datetime | None = Field(
        sa_column=Column(DateTime(timezone=True), nullable=True)
    )

    archives: list["Archive"] = Relationship(back_populates="uploader")


class Course(SQLModel, table=True):
    __tablename__ = "courses"
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    category: CourseCategory
    deleted_at: datetime | None = Field(
        sa_column=Column(DateTime(timezone=True), nullable=True)
    )

    archives: list["Archive"] = Relationship(back_populates="course")


class Archive(SQLModel, table=True):
    __tablename__ = "archives"
    # Course pages list a course's non-deleted archives
    __table_args__ = (Index("ix_archives_course_id_deleted_at", "course_id", "deleted_at"),)
    id: int | None = Field(default=None, primary_key=True)

    name: str
    academic_year: int
    archive_type: ArchiveType
    professor: str = Field(index=True)
    has_answers: bool = False
    download_count: int = Field(default=0)

    object_name: str
    # When the worker finished compressing the file and reading its text; empty while
    # that is still to be done
    processed_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    # Of the file the uploader picked, and of the one stored now, which was cleaned and
    # compressed. The worker fills in what is missing; empty when the file is gone.
    original_sha256: str | None = Field(default=None, max_length=64, index=True)
    file_sha256: str | None = Field(default=None, max_length=64, index=True)

    uploader_id: int | None = Field(default=None, foreign_key="users.id")
    uploader: Optional["User"] = Relationship(back_populates="archives")

    course_id: int = Field(foreign_key="courses.id")
    course: "Course" = Relationship(back_populates="archives")

    created_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )
    updated_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )
    deleted_at: datetime | None = Field(
        sa_column=Column(DateTime(timezone=True), nullable=True)
    )


class ArchiveAttachment(SQLModel, table=True):
    __tablename__ = "archive_attachments"
    id: int | None = Field(default=None, primary_key=True)
    # Empty between the upload of the file and that of its archive, see attachments.py
    archive_id: int | None = Field(
        default=None, foreign_key="archives.id", index=True
    )
    # Unknown for files that were imported
    uploader_id: int | None = Field(default=None, foreign_key="users.id")
    # The name the uploader gave the file, which is also the name it downloads under
    name: str
    size: int
    object_name: str
    created_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )
    deleted_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )


class ArchiveDiscussionMessage(SQLModel, table=True):
    __tablename__ = "archive_discussion_messages"
    # Discussion history pages through an archive's messages by id
    __table_args__ = (
        Index("ix_archive_discussion_messages_archive_id_id", "archive_id", "id"),
    )
    id: int | None = Field(default=None, primary_key=True)
    archive_id: int = Field(foreign_key="archives.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    content: str = Field(sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )
    deleted_at: datetime | None = Field(
        sa_column=Column(DateTime(timezone=True), nullable=True)
    )


class ArchiveFavorite(SQLModel, table=True):
    __tablename__ = "archive_favorites"
    user_id: int = Field(foreign_key="users.id", primary_key=True, ondelete="CASCADE")
    archive_id: int = Field(
        foreign_key="archives.id", primary_key=True, ondelete="CASCADE"
    )
    created_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )


class ArchiveView(SQLModel, table=True):
    """An archive the user previewed; only the last few of each user are kept"""

    __tablename__ = "archive_views"
    user_id: int = Field(foreign_key="users.id", primary_key=True, ondelete="CASCADE")
    archive_id: int = Field(
        foreign_key="archives.id", primary_key=True, ondelete="CASCADE"
    )
    viewed_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )


class Meme(SQLModel, table=True):
    __tablename__ = "memes"
    id: int | None = Field(default=None, primary_key=True)
    content: str
    language: str


class Notification(SQLModel, table=True):
    __tablename__ = "notifications"
    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(sa_column=Column(String(150), nullable=False))
    body: str = Field(sa_column=Column(Text, nullable=False))
    severity: NotificationSeverity = Field(default=NotificationSeverity.INFO)
    is_active: bool = Field(default=True)
    deleted_at: datetime | None = Field(
        sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    starts_at: datetime | None = Field(
        sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    ends_at: datetime | None = Field(
        sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    created_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )
    updated_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )
    # When the worker sent it to the devices; empty while that is still to be done
    pushed_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )


class PushSubscription(SQLModel, table=True):
    """A browser that receives notifications, for the user who last enabled them."""

    __tablename__ = "push_subscriptions"
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True, ondelete="CASCADE")
    # Whoever knows the endpoint and keys can address the device: never log or show them
    endpoint: str = Field(unique=True)
    p256dh: str
    auth: str
    # PushType values that are turned off
    muted_types: list[str] = Field(
        default_factory=list,
        sa_column=Column(ARRAY(String), nullable=False, server_default="{}"),
    )
    created_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )


class CourseSubscription(SQLModel, table=True):
    __tablename__ = "course_subscriptions"
    __table_args__ = (UniqueConstraint("user_id", "course_id"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", ondelete="CASCADE")
    course_id: int = Field(foreign_key="courses.id", index=True, ondelete="CASCADE")
    created_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )


class ReviewItemType(str, PyEnum):
    # Reported by users
    WRONG_ARCHIVE = "wrong_archive"
    MISSING_ARCHIVE = "missing_archive"
    SITE_ISSUE = "site_issue"
    # Noticed by the site while it processed an upload
    ORIENTATION = "orientation"
    PROCESSING_FAILED = "processing_failed"
    # Someone downloaded unusually many files in a day
    DOWNLOADS = "downloads"


class ReviewItem(SQLModel, table=True):
    """Something an admin has to look at"""

    __tablename__ = "review_items"
    __table_args__ = (
        Index("ix_review_items_reporter_id_created_at", "reporter_id", "created_at"),
        Index("ix_review_items_handled_at_created_at", "handled_at", "created_at"),
    )
    id: int | None = Field(default=None, primary_key=True)
    type: str = Field(sa_column=Column(String(32), nullable=False))
    # What is wrong with the archive, or the kind of site issue
    reason: str | None = Field(default=None, max_length=32)
    title: str = Field(max_length=200)
    description: str = Field(default="", sa_column=Column(Text, nullable=False))
    details: dict = Field(default_factory=dict, sa_column=Column(JSONB, nullable=False))
    # Empty for what the site noticed itself
    reporter_id: int | None = Field(
        default=None, foreign_key="users.id", ondelete="SET NULL"
    )
    archive_id: int | None = Field(
        default=None, foreign_key="archives.id", index=True, ondelete="SET NULL"
    )
    created_at: datetime = Field(
        sa_column=Column(
            DateTime(timezone=True),
            default=lambda: datetime.now(UTC),
            nullable=False,
        )
    )
    handled_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    handled_by_id: int | None = Field(
        default=None, foreign_key="users.id", ondelete="SET NULL"
    )
    # Shown to the reporter
    result: str | None = Field(default=None, sa_column=Column(Text, nullable=True))


class WrongArchiveReason(str, PyEnum):
    YEAR_OR_TYPE = "year_or_type"
    UNCLEAR = "unclear"
    PAGES = "pages"
    OTHER = "other"


class SiteIssueKind(str, PyEnum):
    BUG = "bug"
    ENHANCEMENT = "enhancement"
    PERFORMANCE = "performance"
    UI_UX = "ui-ux"
    QUESTION = "question"


ReportText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]
ReportNote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
ReportName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
]


class WrongArchiveReport(BaseModel):
    type: Literal[ReviewItemType.WRONG_ARCHIVE]
    archive_id: int
    reason: WrongArchiveReason
    description: ReportNote = ""


class MissingArchiveReport(BaseModel):
    type: Literal[ReviewItemType.MISSING_ARCHIVE]
    course: ReportName
    professor: ReportName
    year: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""
    archive_type: ArchiveType | None = None
    description: ReportNote = ""


class SiteIssueReport(BaseModel):
    type: Literal[ReviewItemType.SITE_ISSUE]
    reason: SiteIssueKind
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    description: ReportText
    # Where it happened, to find the cause
    page: Annotated[str, StringConstraints(max_length=300)] = ""


ReportCreate = Annotated[
    WrongArchiveReport | MissingArchiveReport | SiteIssueReport,
    PydanticField(discriminator="type"),
]


class ReportRead(BaseModel):
    id: int
    type: str
    reason: str | None
    title: str
    created_at: datetime
    handled_at: datetime | None
    result: str | None

    model_config = ConfigDict(from_attributes=True)


class ReviewItemRead(ReportRead):
    description: str
    details: dict
    reporter_name: str | None = None
    handled_by_name: str | None = None
    # Only while the archive exists
    archive_id: int | None = None
    course_id: int | None = None


class ReviewItemPage(BaseModel):
    items: list[ReviewItemRead]
    total: int


class ReviewItemResult(BaseModel):
    result: ReportText


class PageTurns(BaseModel):
    # Quarter turns clockwise by page number
    turns: dict[int, Annotated[int, PydanticField(ge=0, le=3)]]


class LogAction(str, PyEnum):
    LOGIN = "login"
    LOGOUT = "logout"
    DOWNLOAD = "download"
    UPLOAD_ARCHIVE = "upload_archive"
    UPDATE_ARCHIVE = "update_archive"
    DELETE_ARCHIVE = "delete_archive"
    CREATE_COURSE = "create_course"
    UPDATE_COURSE = "update_course"
    DELETE_COURSE = "delete_course"
    CREATE_USER = "create_user"
    UPDATE_USER = "update_user"
    SUSPEND_USER = "suspend_user"
    RESTORE_USER = "restore_user"
    CREATE_NOTIFICATION = "create_notification"
    UPDATE_NOTIFICATION = "update_notification"
    DELETE_NOTIFICATION = "delete_notification"


class LogTarget(str, PyEnum):
    ARCHIVE = "archive"
    COURSE = "course"
    USER = "user"
    NOTIFICATION = "notification"


class OperationLog(SQLModel, table=True):
    """What someone did; written with app/utils/operation_log.py."""

    __tablename__ = "operation_logs"
    __table_args__ = (
        Index("ix_operation_logs_created_at_id", "created_at", "id"),
        Index("ix_operation_logs_user_id_created_at", "user_id", "created_at"),
        Index("ix_operation_logs_action_created_at", "action", "created_at"),
        Index(
            "ix_operation_logs_target_type_target_id_created_at",
            "target_type",
            "target_id",
            "created_at",
        ),
    )
    id: int | None = Field(
        default=None, sa_column=Column(BigInteger, primary_key=True)
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    # No foreign keys: a record outlives what it is about, so it keeps the names too
    user_id: int | None = None
    user_name: str | None = None
    # A LogAction, as text so that a new one needs no migration
    action: str
    target_type: str | None = None
    target_id: int | None = None
    target_name: str | None = None
    success: bool = True
    # Files handed out by a download, else 0
    file_count: int = 0
    details: dict = Field(
        default_factory=dict, sa_column=Column(JSONB, nullable=False)
    )
    ip: str | None = None
    device: str | None = None
    user_agent: str | None = None


class SystemCheckStatus(str, PyEnum):
    OK = "ok"
    UNREACHABLE = "unreachable"
    ERROR = "error"
    # Not configured, or nothing to judge yet
    DISABLED = "disabled"


class SystemCheck(SQLModel, table=True):
    """The latest result for each item of the system status."""

    __tablename__ = "system_checks"
    item: str = Field(primary_key=True)
    status: str
    detail: str
    checked_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )


class SystemCheckDay(SQLModel, table=True):
    """The Taiwan days on which an item was checked."""

    __tablename__ = "system_check_days"
    item: str = Field(primary_key=True)
    day: date = Field(primary_key=True)


class SystemIncident(SQLModel, table=True):
    __tablename__ = "system_incidents"
    # One open incident per item
    __table_args__ = (
        Index(
            "ix_system_incidents_open_item",
            "item",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )
    id: int | None = Field(default=None, primary_key=True)
    item: str
    status: str
    started_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    ended_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )


class UserRead(BaseModel):
    id: int
    email: str
    name: str
    nickname: str | None = None
    is_admin: bool
    is_local: bool
    # "nycu" or "google" for accounts that sign in through OAuth
    oauth_provider: str | None = None
    last_login: datetime | None
    # Soft-deleted users are suspended: they cannot log in until restored
    suspended_at: datetime | None = PydanticField(
        default=None, validation_alias="deleted_at"
    )

    model_config = ConfigDict(from_attributes=True)


class UserPage(BaseModel):
    items: list[UserRead]
    total: int
    page: int
    page_size: int


class UserCreate(BaseModel):
    name: str
    email: str
    password: str
    is_admin: bool = False


class UserUpdate(BaseModel):
    name: str | None = None
    email: str | None = None
    password: str | None = None
    is_admin: bool | None = None


class UserNicknameUpdate(BaseModel):
    nickname: str


class UserRoles(BaseModel):
    user_id: int
    is_admin: bool = False

    model_config = ConfigDict(from_attributes=True)


class MemeRead(BaseModel):
    id: int
    content: str
    language: str

    model_config = ConfigDict(from_attributes=True)


class NotificationBase(BaseModel):
    title: str
    body: str
    severity: NotificationSeverity = NotificationSeverity.INFO
    is_active: bool = True
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class NotificationCreate(NotificationBase):
    pass


class NotificationUpdate(BaseModel):
    title: str | None = None
    body: str | None = None
    severity: NotificationSeverity | None = None
    is_active: bool | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @model_validator(mode="after")
    def _no_null_for_required_columns(self):
        # Leaving a field out keeps it; only the dates can be cleared with null
        for field in ("title", "body", "severity", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class NotificationRead(NotificationBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CourseInfo(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class CourseSummary(BaseModel):
    id: int
    name: str
    category: CourseCategory

    model_config = ConfigDict(from_attributes=True)


class CoursesByCategory(BaseModel):
    freshman: list[CourseInfo] = []
    sophomore: list[CourseInfo] = []
    junior: list[CourseInfo] = []
    senior: list[CourseInfo] = []
    graduate: list[CourseInfo] = []
    interdisciplinary: list[CourseInfo] = []
    general: list[CourseInfo] = []

    model_config = ConfigDict(from_attributes=True)


class ArchiveRead(BaseModel):
    id: int
    name: str
    academic_year: int
    archive_type: ArchiveType
    professor: str
    has_answers: bool
    created_at: datetime
    # Uploaders stay anonymous: only "is this mine" is exposed, never who uploaded
    is_mine: bool = False
    download_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class AttachmentRead(BaseModel):
    id: int
    name: str
    size: int

    model_config = ConfigDict(from_attributes=True)


class ArchiveListItem(ArchiveRead):
    # Same as GET .../preview returns, so opening the preview needs no request
    preview_url: str | None = None
    attachments: list[AttachmentRead] = []


class ArchiveSearchItem(BaseModel):
    id: int
    name: str
    academic_year: int
    archive_type: ArchiveType
    professor: str
    course_id: int
    course_name: str

    model_config = ConfigDict(from_attributes=True)


class ArchiveSearchResults(BaseModel):
    items: list[ArchiveSearchItem]
    # More archives match than are listed
    has_more: bool = False


class FavoriteArchives(BaseModel):
    # The newest few, for the course menu
    items: list[ArchiveSearchItem]
    # All of them
    ids: list[int]


class MyArchives(BaseModel):
    favorites: FavoriteArchives
    recent: list[ArchiveSearchItem]


class WsTicketRequest(BaseModel):
    # discussion:<archive_id>
    purpose: str


# More than any course has
MAX_BATCH_DOWNLOAD = 200


class ArchiveBatchDownload(BaseModel):
    archive_ids: list[int] = PydanticField(min_length=1, max_length=MAX_BATCH_DOWNLOAD)


class AttachmentLink(BaseModel):
    name: str
    url: str


class ArchiveDownloadLink(BaseModel):
    id: int
    url: str
    attachments: list[AttachmentLink] = []


class ArchiveEditResult(ArchiveRead):
    # The course the archive is in after the edit
    course: CourseSummary
    course_created: bool = False
    attachments: list[AttachmentRead] = []


class ArchiveDiscussionMessageRead(BaseModel):
    id: int
    archive_id: int
    user_id: int
    user_name: str
    content: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CourseCreate(BaseModel):
    name: str
    category: CourseCategory


class CourseUpdate(BaseModel):
    name: str | None = None
    category: CourseCategory | None = None


class CourseRead(BaseModel):
    id: int
    name: str
    category: CourseCategory

    model_config = ConfigDict(from_attributes=True)


# Browsers' endpoints have a few hundred characters
MAX_ENDPOINT_LENGTH = 2048


class PushStateRequest(BaseModel):
    # Of the browser that asks, if it has one
    endpoint: str | None = PydanticField(default=None, max_length=MAX_ENDPOINT_LENGTH)


class PushState(BaseModel):
    # Browsers subscribe with this key; null while push notifications are disabled
    public_key: str | None
    # Of the browser that asks; null when it gets no notifications for this user
    preferences: dict[PushType, bool] | None
    courses: list[CourseInfo]


class PushKeys(BaseModel):
    p256dh: str = PydanticField(max_length=200)
    auth: str = PydanticField(max_length=100)


class PushDeviceSave(BaseModel):
    endpoint: str = PydanticField(max_length=MAX_ENDPOINT_LENGTH)
    keys: PushKeys
    # Types left out are on
    preferences: dict[PushType, bool] = {}


class PushDevice(BaseModel):
    endpoint: str = PydanticField(max_length=MAX_ENDPOINT_LENGTH)


class LogoutRequest(BaseModel):
    # Of the browser that logs out, if it receives notifications. Any length: refusing
    # it would leave the user logged in.
    push_endpoint: str | None = None


class LogTargetNow(BaseModel):
    """What a record is about, as it is now; the page links to it."""

    name: str
    # The course an exam is in
    course_id: int | None = None


class OperationLogRead(BaseModel):
    id: int
    created_at: datetime
    user_id: int | None
    user_name: str | None
    # The account's name now, None when it is gone
    user_now: str | None = None
    action: str
    target_type: str | None
    target_id: int | None
    target_name: str | None
    # None for deleted targets
    target_now: LogTargetNow | None = None
    success: bool
    file_count: int
    details: dict
    ip: str | None
    device: str | None

    model_config = ConfigDict(from_attributes=True)


class OperationLogPage(BaseModel):
    items: list[OperationLogRead]
    total: int
    page: int
    page_size: int


class SystemItemRead(BaseModel):
    item: str
    # All empty until the first check
    status: SystemCheckStatus | None = None
    detail: str | None = None
    # Start of the trouble that is still going on
    since: datetime | None = None
    checked_at: datetime | None = None
    # Oldest first; None for days without a check
    days: list[bool | None]


class SystemIncidentRead(BaseModel):
    id: int
    item: str
    status: SystemCheckStatus
    started_at: datetime
    ended_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class SystemStatusRead(BaseModel):
    items: list[SystemItemRead]
    incidents: list[SystemIncidentRead]
