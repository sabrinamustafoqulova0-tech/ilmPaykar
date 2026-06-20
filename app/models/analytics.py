"""
Analytics and reporting models.
"""

from datetime import datetime, date
from app.utils.datetime_utils import utc_now
from typing import Optional, List
from enum import Enum
from sqlmodel import SQLModel, Field


class ReportType(str, Enum):
    """Report types."""
    course_completion = "course_completion"
    user_progress = "user_progress"
    learning_path = "learning_path"
    quiz_results = "quiz_results"
    store_summary = "store_summary"
    overdue = "overdue"
    activity = "activity"


class ReportFormat(str, Enum):
    """Export formats."""
    xlsx = "xlsx"
    csv = "csv"
    pdf = "pdf"


class ReportStatus(str, Enum):
    """Report generation status."""
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class ReportRequest(SQLModel, table=True):
    """Report generation request."""
    __tablename__ = "report_requests"

    id: Optional[int] = Field(default=None, primary_key=True)

    report_type: ReportType
    report_format: ReportFormat = Field(default=ReportFormat.xlsx)
    status: ReportStatus = Field(default=ReportStatus.pending)

    # Filters (JSON)
    filters_json: Optional[str] = None

    # Date range
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    # Target (for filtered reports)
    store_id: Optional[int] = Field(default=None, foreign_key="stores.id")
    role_id: Optional[int] = Field(default=None, foreign_key="roles.id")
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    learning_path_id: Optional[int] = Field(default=None, foreign_key="learning_paths.id")

    # Result
    file_url: Optional[str] = Field(default=None, max_length=500)
    file_name: Optional[str] = Field(default=None, max_length=255)
    file_size: Optional[int] = None
    row_count: Optional[int] = None
    error_message: Optional[str] = None

    # Timing
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    requested_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


class DailyStats(SQLModel, table=True):
    """Daily aggregated statistics (for dashboards)."""
    __tablename__ = "daily_stats"

    id: Optional[int] = Field(default=None, primary_key=True)
    stats_date: date = Field(index=True)

    # Users
    total_users: int = Field(default=0)
    active_users: int = Field(default=0)  # Users who logged in
    new_users: int = Field(default=0)

    # Learning
    course_starts: int = Field(default=0)
    course_completions: int = Field(default=0)
    module_completions: int = Field(default=0)

    # Quizzes
    quiz_attempts: int = Field(default=0)
    quiz_passes: int = Field(default=0)
    quiz_fails: int = Field(default=0)

    # Time
    total_learning_minutes: int = Field(default=0)

    # Breakdown by store (JSON)
    store_breakdown_json: Optional[str] = None

    created_at: datetime = Field(default_factory=utc_now)


class UserActivityLog(SQLModel, table=True):
    """User activity log for analytics."""
    __tablename__ = "user_activity_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    activity_type: str = Field(max_length=50)  # login, course_start, module_complete, etc.
    activity_date: date = Field(index=True)
    activity_time: datetime = Field(default_factory=utc_now)

    # Context
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    module_id: Optional[int] = Field(default=None, foreign_key="course_modules.id")
    quiz_id: Optional[int] = Field(default=None, foreign_key="quizzes.id")

    # Details (JSON)
    details_json: Optional[str] = None

    # Duration in seconds
    duration_seconds: Optional[int] = None

    # Device info
    device_type: Optional[str] = Field(default=None, max_length=50)
    browser: Optional[str] = Field(default=None, max_length=100)

    created_at: datetime = Field(default_factory=utc_now)
