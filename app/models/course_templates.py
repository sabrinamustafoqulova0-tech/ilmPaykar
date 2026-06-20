"""
Course Templates and Backup/Restore models.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, TYPE_CHECKING
from sqlmodel import SQLModel, Field
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.course import Course


class BackupStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class BackupType(str, Enum):
    FULL = "full"
    CONTENT_ONLY = "content_only"
    STRUCTURE_ONLY = "structure_only"


class RestoreStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class CourseTemplate(SQLModel, table=True):
    """Course template for reuse."""

    __tablename__ = "course_templates"

    id: Optional[int] = Field(default=None, primary_key=True)
    source_course_id: Optional[int] = Field(default=None, foreign_key="courses.id")

    # Basic info
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    # Categorization
    category: Optional[str] = Field(default=None, max_length=100, index=True)
    tags_json: Optional[str] = Field(default=None)
    thumbnail_url: Optional[str] = Field(default=None, max_length=500)

    # Template data
    template_data_json: Optional[str] = Field(default=None, description="Full course structure as JSON")

    # What to include
    include_content: bool = Field(default=True)
    include_activities: bool = Field(default=True)
    include_quizzes: bool = Field(default=True)

    # Visibility
    is_public: bool = Field(default=False, index=True)
    is_system: bool = Field(default=False, description="System-provided templates")

    # Stats
    usage_count: int = Field(default=0)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru

    def get_description(self, lang: str = "ru") -> str:
        if lang == "tj" and self.description_tj:
            return self.description_tj
        return self.description_ru or ""


class CourseBackup(SQLModel, table=True):
    """Course backup record."""

    __tablename__ = "course_backups"

    id: Optional[int] = Field(default=None, primary_key=True)
    course_id: int = Field(foreign_key="courses.id", index=True)

    # File info
    filename: str = Field(max_length=255)
    storage_key: str = Field(max_length=500)
    storage_bucket: Optional[str] = Field(default=None, max_length=100)
    file_size: int = Field(default=0)

    # Backup settings
    backup_type: str = Field(default=BackupType.FULL)
    include_user_data: bool = Field(default=False)
    include_files: bool = Field(default=True)
    backup_metadata_json: Optional[str] = Field(default=None)

    # Status
    status: str = Field(default=BackupStatus.PENDING)
    error_message: Optional[str] = Field(default=None)

    # Expiration
    expires_at: Optional[datetime] = Field(default=None)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)


class CourseRestore(SQLModel, table=True):
    """Course restore operation record."""

    __tablename__ = "course_restores"

    id: Optional[int] = Field(default=None, primary_key=True)
    backup_id: Optional[int] = Field(default=None, foreign_key="course_backups.id")
    source_filename: Optional[str] = Field(default=None, max_length=255)

    # Target
    target_course_id: Optional[int] = Field(default=None, foreign_key="courses.id", description="Restore into existing course")
    new_course_title_ru: Optional[str] = Field(default=None, max_length=500)
    new_course_title_tj: Optional[str] = Field(default=None, max_length=500)

    # Options
    restore_options_json: Optional[str] = Field(default=None)

    # Status
    status: str = Field(default=RestoreStatus.PENDING)
    progress_percent: int = Field(default=0)
    error_message: Optional[str] = Field(default=None)
    result_course_id: Optional[int] = Field(default=None, foreign_key="courses.id")

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)
