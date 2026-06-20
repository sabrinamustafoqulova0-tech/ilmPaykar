"""
Course models - courses, modules, content bank.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from pydantic import model_validator
from sqlmodel import SQLModel, Field, Relationship
from sqlalchemy import Column, String
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class CourseStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class CourseType(str, Enum):
    STANDARD = "standard"  # Regular course with modules
    SCORM = "scorm"        # Single SCORM package
    VIDEO = "video"        # Single video course


class ModuleType(str, Enum):
    VIDEO = "video"
    SCORM = "scorm"
    H5P = "h5p"
    QUIZ = "quiz"
    SURVEY = "survey"
    ASSIGNMENT = "assignment"
    TEXT = "text"
    FILE = "file"


class ContentType(str, Enum):
    SCORM_12 = "scorm_12"
    H5P = "h5p"
    VIDEO = "video"
    AUDIO = "audio"
    PDF = "pdf"
    IMAGE = "image"
    DOCUMENT = "document"
    OTHER = "other"


class Course(SQLModel, table=True):
    """Course entity."""

    __tablename__ = "courses"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    short_description_ru: Optional[str] = Field(default=None, max_length=500)
    short_description_tj: Optional[str] = Field(default=None, max_length=500)

    # Media
    cover_url: Optional[str] = Field(default=None, max_length=500)
    preview_video_url: Optional[str] = Field(default=None, max_length=500)

    # Settings
    course_type: CourseType = Field(default=CourseType.STANDARD, sa_column=Column(String, default=CourseType.STANDARD.value))
    status: CourseStatus = Field(default=CourseStatus.DRAFT, sa_column=Column(String, default=CourseStatus.DRAFT.value, index=True))
    estimated_minutes: int = Field(default=0)
    version: int = Field(default=1)

    # Completion settings
    completion_threshold: int = Field(default=100, description="Progress % required to complete")
    completion_points: int = Field(default=100, description="Points awarded for 100% course completion")
    certificate_enabled: bool = Field(default=False)

    # Categorization
    category_id: Optional[int] = Field(default=None, foreign_key="course_categories.id")
    tags: Optional[str] = Field(default=None, description="JSON array of tags")

    # Access control
    is_public: bool = Field(default=False, description="Available to all users")
    target_roles: Optional[str] = Field(default=None, description="JSON array of role IDs")
    target_stores: Optional[str] = Field(default=None, description="JSON array of store IDs")

    # Audit
    created_by: int = Field(foreign_key="users.id")
    updated_by: Optional[int] = Field(default=None, foreign_key="users.id")
    published_at: Optional[datetime] = Field(default=None)
    published_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    modules: List["CourseModule"] = Relationship(back_populates="course")

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru

    def get_description(self, lang: str = "ru") -> str:
        if lang == "tj" and self.description_tj:
            return self.description_tj
        return self.description_ru or ""


class CourseCategory(SQLModel, table=True):
    """Course category for organization."""

    __tablename__ = "course_categories"

    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(max_length=50, unique=True)
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    parent_id: Optional[int] = Field(default=None, foreign_key="course_categories.id")
    sort_order: int = Field(default=0)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)


class CourseModule(SQLModel, table=True):
    """Course module - a unit of content within a course."""

    __tablename__ = "course_modules"

    id: Optional[int] = Field(default=None, primary_key=True)
    course_id: int = Field(foreign_key="courses.id", index=True)

    # Basic info
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    # Module settings
    module_type: ModuleType = Field(sa_column=Column(String, index=True))
    activity_key: str = Field(
        default=ModuleType.TEXT.value,
        max_length=64,
        sa_column=Column(
            String(64),
            index=True,
            nullable=False,
            server_default=ModuleType.TEXT.value,
        ),
    )
    config_version: int = Field(default=1)
    sort_order: int = Field(default=0)
    estimated_minutes: int = Field(default=0)

    # Content reference
    content_id: Optional[int] = Field(default=None, foreign_key="content_bank.id")
    config_json: Optional[str] = Field(default=None, description="Module-specific config")

    # TEXT module rich content (for module_type=TEXT)
    text_content_ru: Optional[str] = Field(default=None, description="Rich text content RU (HTML/Markdown)")
    text_content_tj: Optional[str] = Field(default=None, description="Rich text content TJ (HTML/Markdown)")

    # Completion settings
    is_required: bool = Field(default=True)
    completion_type: str = Field(default="auto", description="auto, manual, score")
    pass_score: Optional[int] = Field(default=None, description="For quiz/scorm")
    min_watch_percent: Optional[int] = Field(default=None, description="For video")

    # Status
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    course: Optional[Course] = Relationship(back_populates="modules")

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru

    def _apply_activity_defaults(self) -> None:
        if hasattr(self.module_type, "value"):
            module_type_value = self.module_type.value
        else:
            module_type_value = str(self.module_type)

        if not self.activity_key or (
            self.activity_key == ModuleType.TEXT.value
            and module_type_value != ModuleType.TEXT.value
        ):
            self.activity_key = module_type_value

        if not self.config_version:
            self.config_version = 1

    @model_validator(mode="after")
    def normalize_activity_fields(self) -> "CourseModule":
        self._apply_activity_defaults()
        return self

    def model_post_init(self, __context) -> None:
        self._apply_activity_defaults()


class CourseVersion(SQLModel, table=True):
    """Course version history - stores snapshots of course state."""

    __tablename__ = "course_versions"

    id: Optional[int] = Field(default=None, primary_key=True)
    course_id: int = Field(foreign_key="courses.id", index=True)
    version: int = Field(description="Version number")

    # Snapshot of course data
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    short_description_ru: Optional[str] = Field(default=None, max_length=500)
    short_description_tj: Optional[str] = Field(default=None, max_length=500)
    cover_url: Optional[str] = Field(default=None, max_length=500)
    course_type: CourseType = Field(default=CourseType.STANDARD, sa_column=Column(String, default=CourseType.STANDARD.value))
    estimated_minutes: int = Field(default=0)
    completion_threshold: int = Field(default=100)
    completion_points: int = Field(default=100)
    certificate_enabled: bool = Field(default=False)
    category_id: Optional[int] = Field(default=None)
    is_public: bool = Field(default=False)
    target_roles: Optional[str] = Field(default=None, description="JSON array of role IDs")
    target_stores: Optional[str] = Field(default=None, description="JSON array of store IDs")
    tags: Optional[str] = Field(default=None, description="JSON array of tags")

    # Modules snapshot (JSON array of modules)
    modules_snapshot: Optional[str] = Field(default=None, description="JSON array of modules data")

    # Change info
    change_summary: Optional[str] = Field(default=None, max_length=500)
    changed_by: int = Field(foreign_key="users.id")
    changed_at: datetime = Field(default_factory=utc_now)


class ContentBankItem(SQLModel, table=True):
    """Content bank - reusable content items."""

    __tablename__ = "content_bank"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    # Content type
    content_type: ContentType = Field(sa_column=Column(String, index=True))

    # Storage
    storage_key: str = Field(default="", max_length=500, description="S3 object key")
    storage_bucket: Optional[str] = Field(default=None, max_length=100)
    original_filename: str = Field(max_length=255)
    file_size: int = Field(default=0)
    mime_type: Optional[str] = Field(default=None, max_length=100)

    # SCORM/H5P specific
    package_version: Optional[str] = Field(default=None, max_length=50)
    entry_point: Optional[str] = Field(default=None, max_length=500, description="index.html path")
    manifest_data: Optional[str] = Field(default=None, description="JSON parsed manifest")

    # Video specific
    duration_seconds: Optional[int] = Field(default=None)
    thumbnail_url: Optional[str] = Field(default=None, max_length=500)
    video_qualities: Optional[str] = Field(default=None, description="JSON array of available qualities")

    # Metadata
    metadata_json: Optional[str] = Field(default=None, description="Additional metadata")
    tags: Optional[str] = Field(default=None, description="JSON array of tags")

    # Status
    status: str = Field(default="processing", description="processing, ready, error")
    error_message: Optional[str] = Field(default=None, max_length=500)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru


class ModuleCommentStatus(str, Enum):
    ACTIVE = "active"
    RESOLVED = "resolved"
    ARCHIVED = "archived"


class ModuleComment(SQLModel, table=True):
    """
    Comments/notes on course modules by instructors or admins.
    Used for internal communication about module content.
    """

    __tablename__ = "module_comments"

    id: Optional[int] = Field(default=None, primary_key=True)
    module_id: int = Field(foreign_key="course_modules.id", index=True)
    course_id: int = Field(foreign_key="courses.id", index=True)

    # Comment content
    text: str = Field(max_length=2000)
    comment_type: str = Field(
        default="note",
        max_length=50,
        description="note, issue, suggestion, question"
    )

    # Status
    status: ModuleCommentStatus = Field(default=ModuleCommentStatus.ACTIVE, sa_column=Column(String, default=ModuleCommentStatus.ACTIVE.value))
    resolved_at: Optional[datetime] = Field(default=None)
    resolved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    resolution_note: Optional[str] = Field(default=None, max_length=500)

    # Visibility
    is_internal: bool = Field(default=True, description="Only visible to admins/instructors")

    # Reply support
    parent_id: Optional[int] = Field(default=None, foreign_key="module_comments.id")

    # Audit
    author_id: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
