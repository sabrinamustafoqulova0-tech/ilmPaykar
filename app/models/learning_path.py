"""
Learning Path models - learning trajectories and enrollments.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship, Column
from sqlalchemy import String
from enum import Enum

if TYPE_CHECKING:
    from app.models.course import Course


class LearningPathStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class EnrollmentStatus(str, Enum):
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    OVERDUE = "overdue"
    CANCELLED = "cancelled"


class ProgressStatus(str, Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class LearningPath(SQLModel, table=True):
    """Learning path - ordered collection of courses."""

    __tablename__ = "learning_paths"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    cover_url: Optional[str] = Field(default=None, max_length=500)

    # Settings
    status: LearningPathStatus = Field(default=LearningPathStatus.DRAFT, sa_column=Column(String, index=True, default=LearningPathStatus.DRAFT.value))
    estimated_days: int = Field(default=0, description="Estimated days to complete")
    is_sequential: bool = Field(default=True, description="Courses must be completed in order")

    # Target audience
    target_role_id: Optional[int] = Field(default=None, foreign_key="roles.id")
    target_store_ids: Optional[str] = Field(default=None, description="JSON array of store IDs")
    is_mandatory: bool = Field(default=False, description="Required for target audience")

    # Completion settings
    certificate_enabled: bool = Field(default=False)
    require_all_courses: bool = Field(default=True)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    published_at: Optional[datetime] = Field(default=None)
    published_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    items: List["LearningPathItem"] = Relationship(back_populates="learning_path")

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru


class LearningPathItem(SQLModel, table=True):
    """Item in a learning path (course reference)."""

    __tablename__ = "learning_path_items"

    id: Optional[int] = Field(default=None, primary_key=True)
    learning_path_id: int = Field(foreign_key="learning_paths.id", index=True)
    course_id: int = Field(foreign_key="courses.id", index=True)

    # Order and settings
    sort_order: int = Field(default=0)
    is_required: bool = Field(default=True)
    unlock_after_days: int = Field(default=0, description="Days after enrollment to unlock")

    # Deadline settings
    deadline_days: Optional[int] = Field(default=None, description="Days to complete from unlock")

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    learning_path: Optional[LearningPath] = Relationship(back_populates="items")


class Enrollment(SQLModel, table=True):
    """User enrollment in a learning path."""

    __tablename__ = "enrollments"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    learning_path_id: int = Field(foreign_key="learning_paths.id", index=True)

    # Status
    status: EnrollmentStatus = Field(default=EnrollmentStatus.ASSIGNED, sa_column=Column(String, index=True, default=EnrollmentStatus.ASSIGNED.value))

    # Progress
    progress_percent: int = Field(default=0)
    completed_courses: int = Field(default=0)
    total_courses: int = Field(default=0)

    # Dates
    assigned_at: datetime = Field(default_factory=utc_now)
    started_at: Optional[datetime] = Field(default=None)
    deadline_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)

    # Assignment info
    assigned_by: Optional[int] = Field(default=None, foreign_key="users.id")
    assignment_type: str = Field(default="manual", description="manual, auto, rule")
    assignment_rule_id: Optional[int] = Field(default=None)

    # Notification tracking
    reminder_sent_at: Optional[datetime] = Field(default=None)
    overdue_notified: bool = Field(default=False)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class CourseProgress(SQLModel, table=True):
    """User progress in a course."""

    __tablename__ = "course_progress"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    course_id: int = Field(foreign_key="courses.id", index=True)
    enrollment_id: Optional[int] = Field(default=None, foreign_key="enrollments.id", index=True)

    # Status
    status: ProgressStatus = Field(default=ProgressStatus.NOT_STARTED, sa_column=Column(String, index=True, default=ProgressStatus.NOT_STARTED.value))

    # Progress tracking
    progress_percent: int = Field(default=0)
    completed_modules: int = Field(default=0)
    total_modules: int = Field(default=0)

    # Score (for graded courses)
    score: Optional[int] = Field(default=None)
    passed: Optional[bool] = Field(default=None)

    # Time tracking
    time_spent_seconds: int = Field(default=0)

    # Dates
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)
    last_accessed_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ModuleProgress(SQLModel, table=True):
    """User progress in a course module."""

    __tablename__ = "module_progress"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    course_module_id: int = Field(foreign_key="course_modules.id", index=True)
    course_progress_id: Optional[int] = Field(default=None, foreign_key="course_progress.id", index=True)

    # Status
    status: ProgressStatus = Field(default=ProgressStatus.NOT_STARTED, sa_column=Column(String, index=True, default=ProgressStatus.NOT_STARTED.value))

    # Progress data
    progress_percent: int = Field(default=0)
    score: Optional[int] = Field(default=None)
    passed: Optional[bool] = Field(default=None)
    attempts: int = Field(default=0)

    # For video
    watch_time_seconds: int = Field(default=0)
    max_watch_percent: int = Field(default=0)

    # For SCORM/H5P
    runtime_data: Optional[str] = Field(default=None, description="JSON runtime state")
    raw_score: Optional[str] = Field(default=None)

    # Time tracking
    time_spent_seconds: int = Field(default=0)

    # Dates
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)
    last_accessed_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AssignmentRule(SQLModel, table=True):
    """Auto-assignment rules for learning paths."""

    __tablename__ = "assignment_rules"

    id: Optional[int] = Field(default=None, primary_key=True)
    learning_path_id: int = Field(foreign_key="learning_paths.id", index=True)

    # Rule conditions
    rule_type: str = Field(max_length=50, description="role, store, department, new_hire")
    target_role_id: Optional[int] = Field(default=None, foreign_key="roles.id")
    target_store_id: Optional[int] = Field(default=None, foreign_key="stores.id")
    target_department: Optional[str] = Field(default=None, max_length=255)

    # Deadline settings
    deadline_days: Optional[int] = Field(default=None)
    deadline_date: Optional[datetime] = Field(default=None)

    # Options
    is_active: bool = Field(default=True)
    send_notification: bool = Field(default=True)
    priority: int = Field(default=0)

    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
