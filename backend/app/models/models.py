from datetime import UTC, datetime
from enum import Enum as PyEnum
from typing import Optional

from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from pydantic import Field as PydanticField
from sqlalchemy import Column, DateTime, Index, String, Text, text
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


class NotificationSeverity(str, PyEnum):
    INFO = "info"
    DANGER = "danger"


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
    gemini_api_key: str | None = Field(default=None)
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


class ArchiveListItem(ArchiveRead):
    # Same as GET .../preview returns, so opening the preview needs no request
    preview_url: str | None = None


class WsTicketRequest(BaseModel):
    # discussion:<archive_id> or task:<task_id>
    purpose: str


class ArchiveEditResult(ArchiveRead):
    # The course the archive is in after the edit
    course: CourseSummary
    course_created: bool = False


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


# AI Exam related models


# The generate modal lets a user pick at most this many archives
AI_EXAM_MAX_ARCHIVES = 3
AI_EXAM_MAX_PROMPT_LENGTH = 10_000


class GenerateExamRequest(BaseModel):
    # An empty list is answered with a 400 by the endpoint
    archive_ids: list[int] = PydanticField(max_length=AI_EXAM_MAX_ARCHIVES)
    prompt: str | None = PydanticField(
        default=None, max_length=AI_EXAM_MAX_PROMPT_LENGTH
    )
    # Gemini 3 is tuned for its default temperature; only send one when asked to.
    # Gemini accepts 0 to 2.
    temperature: float | None = PydanticField(default=None, ge=0.0, le=2.0)

    @field_validator("archive_ids")
    @classmethod
    def _archive_ids_unique(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("archive_ids must not repeat")
        return value


class TaskSubmitResponse(BaseModel):
    task_id: str
    status: str
    message: str
    # Opens the task's status socket once, within a minute
    ws_ticket: str | None = None


class TaskStatusResponse(BaseModel):
    task_id: str
    status: str  # pending, in_progress, complete, failed, not_found
    result: dict | None = None
    error: str | None = None
    created_at: str | None = None
    completed_at: str | None = None


class GenerateExamResponse(BaseModel):
    success: bool
    generated_content: str
    archives_used: list[dict]


# API Key related models


class ApiKeyUpdate(BaseModel):
    gemini_api_key: str | None = None


class ApiKeyResponse(BaseModel):
    has_api_key: bool
    api_key_masked: str | None = None
