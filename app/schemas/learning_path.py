"""
Learning Path schemas for API.
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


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


# Learning Path Schemas

class LearningPathItemCreate(BaseModel):
    """Item in learning path."""
    course_id: int
    is_required: bool = True
    unlock_after_days: int = 0
    deadline_days: Optional[int] = None


class LearningPathItemRead(BaseModel):
    """Learning path item response."""
    id: int
    course_id: int
    sort_order: int
    is_required: bool
    unlock_after_days: int
    deadline_days: Optional[int] = None

    # Course info (populated)
    course_title_ru: Optional[str] = None
    course_title_tj: Optional[str] = None
    course_cover_url: Optional[str] = None
    course_estimated_minutes: int = 0

    class Config:
        from_attributes = True


class LearningPathCreate(BaseModel):
    """Create learning path."""
    title_ru: str = Field(..., max_length=500)
    title_tj: str = Field(..., max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    cover_url: Optional[str] = None
    estimated_days: int = 0
    is_sequential: bool = True
    target_role_id: Optional[int] = None
    is_mandatory: bool = False
    certificate_enabled: bool = False
    items: List[LearningPathItemCreate] = []


class LearningPathUpdate(BaseModel):
    """Update learning path."""
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    cover_url: Optional[str] = None
    estimated_days: Optional[int] = None
    is_sequential: Optional[bool] = None
    target_role_id: Optional[int] = None
    is_mandatory: Optional[bool] = None
    certificate_enabled: Optional[bool] = None


class LearningPathRead(BaseModel):
    """Learning path response."""
    id: int
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    cover_url: Optional[str] = None
    status: LearningPathStatus
    estimated_days: int
    is_sequential: bool
    target_role_id: Optional[int] = None
    is_mandatory: bool
    certificate_enabled: bool
    created_by: int
    published_at: Optional[datetime] = None
    created_at: datetime
    courses_count: int = 0

    class Config:
        from_attributes = True


class LearningPathDetail(LearningPathRead):
    """Learning path with items."""
    items: List[LearningPathItemRead] = []
    target_role_name: Optional[str] = None


class LearningPathListItem(BaseModel):
    """Learning path list item."""
    id: int
    title_ru: str
    title_tj: str
    cover_url: Optional[str] = None
    status: LearningPathStatus
    estimated_days: int
    courses_count: int = 0
    is_mandatory: bool
    created_at: datetime

    class Config:
        from_attributes = True


# Enrollment Schemas

class EnrollmentCreate(BaseModel):
    """Create enrollment."""
    user_id: int
    learning_path_id: int
    deadline_at: Optional[datetime] = None


class BulkEnrollmentCreate(BaseModel):
    """Bulk enrollment request."""
    learning_path_id: int
    user_ids: Optional[List[int]] = None
    role_id: Optional[int] = None
    store_id: Optional[int] = None
    deadline_at: Optional[datetime] = None
    deadline_days: Optional[int] = None
    send_notification: bool = True


class EnrollmentRead(BaseModel):
    """Enrollment response."""
    id: int
    user_id: int
    learning_path_id: int
    status: EnrollmentStatus
    progress_percent: int
    completed_courses: int
    total_courses: int
    assigned_at: datetime
    started_at: Optional[datetime] = None
    deadline_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    assigned_by: Optional[int] = None
    assignment_type: str

    class Config:
        from_attributes = True


class EnrollmentDetail(EnrollmentRead):
    """Enrollment with related info."""
    user_name: Optional[str] = None
    learning_path_title: Optional[str] = None
    days_remaining: Optional[int] = None
    is_overdue: bool = False


class MyEnrollmentRead(BaseModel):
    """Enrollment for current user."""
    id: int
    learning_path_id: int
    learning_path_title_ru: str
    learning_path_title_tj: str
    learning_path_cover_url: Optional[str] = None
    status: EnrollmentStatus
    progress_percent: int
    completed_courses: int
    total_courses: int
    deadline_at: Optional[datetime] = None
    days_remaining: Optional[int] = None
    is_overdue: bool = False
    next_course_id: Optional[int] = None
    next_course_title: Optional[str] = None


# Progress Schemas

class CourseProgressRead(BaseModel):
    """Course progress response."""
    id: int
    user_id: int
    course_id: int
    status: ProgressStatus
    progress_percent: int
    completed_modules: int
    total_modules: int
    score: Optional[int] = None
    passed: Optional[bool] = None
    time_spent_seconds: int
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ModuleProgressRead(BaseModel):
    """Module progress response."""
    id: int
    user_id: int
    course_module_id: int
    status: ProgressStatus
    progress_percent: int
    score: Optional[int] = None
    passed: Optional[bool] = None
    attempts: int
    watch_time_seconds: int
    time_spent_seconds: int
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ModuleProgressUpdate(BaseModel):
    """Update module progress."""
    progress_percent: Optional[int] = None
    score: Optional[int] = None
    watch_time_seconds: Optional[int] = None
    time_spent_seconds: Optional[int] = None
    runtime_data: Optional[dict] = None
    completed: bool = False


class MyTaskItem(BaseModel):
    """Task item for user's timeline."""
    type: str  # "course", "path", "deadline"
    id: int
    title_ru: str
    title_tj: str
    cover_url: Optional[str] = None
    status: str
    progress_percent: int
    deadline_at: Optional[datetime] = None
    days_remaining: Optional[int] = None
    is_overdue: bool = False
    priority: int = 0  # Higher = more urgent


# Assignment Rule Schemas

class AssignmentRuleCreate(BaseModel):
    """Create assignment rule."""
    learning_path_id: int
    rule_type: str  # role, store, department, new_hire
    target_role_id: Optional[int] = None
    target_store_id: Optional[int] = None
    target_department: Optional[str] = None
    deadline_days: Optional[int] = None
    send_notification: bool = True


class AssignmentRuleRead(BaseModel):
    """Assignment rule response."""
    id: int
    learning_path_id: int
    rule_type: str
    target_role_id: Optional[int] = None
    target_store_id: Optional[int] = None
    target_department: Optional[str] = None
    deadline_days: Optional[int] = None
    is_active: bool
    send_notification: bool
    created_at: datetime

    class Config:
        from_attributes = True
