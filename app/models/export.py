"""
Export Center models - report templates, jobs, schedules.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class ExportFormat(str, Enum):
    """Export file format."""
    XLSX = "xlsx"
    CSV = "csv"
    PDF = "pdf"


class ExportType(str, Enum):
    """Type of export/report."""
    USER_LIST = "user_list"
    COURSE_COMPLETION = "course_completion"
    LEARNING_PATH_PROGRESS = "learning_path_progress"
    QUIZ_RESULTS = "quiz_results"
    OVERDUE_REPORT = "overdue_report"
    ACTIVITY_REPORT = "activity_report"
    STORE_SUMMARY = "store_summary"
    TIME_SPENT = "time_spent"
    GAMIFICATION_REPORT = "gamification_report"
    SUPPORT_TICKETS = "support_tickets"


class JobStatus(str, Enum):
    """Export job status."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ScheduleFrequency(str, Enum):
    """Schedule frequency."""
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class ExportTemplate(SQLModel, table=True):
    """Saved export template with filters."""

    __tablename__ = "export_templates"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Owner
    created_by: int = Field(foreign_key="users.id", index=True)

    # Template info
    name: str = Field(max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)
    export_type: ExportType = Field(index=True)
    default_format: ExportFormat = Field(default=ExportFormat.XLSX)

    # Filters (JSON)
    filters_json: Optional[str] = Field(default=None, description="JSON filters")

    # Columns to include (JSON array)
    columns_json: Optional[str] = Field(default=None, description="JSON column list")

    # Sorting
    sort_by: Optional[str] = Field(default=None, max_length=50)
    sort_desc: bool = Field(default=False)

    # Visibility
    is_public: bool = Field(default=False, description="Visible to all admins")
    is_active: bool = Field(default=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ExportJob(SQLModel, table=True):
    """Export job/task."""

    __tablename__ = "export_jobs"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Owner
    created_by: int = Field(foreign_key="users.id", index=True)

    # Job info
    export_type: ExportType = Field(index=True)
    export_format: ExportFormat = Field(default=ExportFormat.XLSX)
    template_id: Optional[int] = Field(default=None, foreign_key="export_templates.id")

    # Filters used (JSON snapshot)
    filters_json: Optional[str] = Field(default=None)
    columns_json: Optional[str] = Field(default=None)

    # Status
    status: JobStatus = Field(default=JobStatus.PENDING, index=True)
    progress: int = Field(default=0, description="0-100 percent")
    error_message: Optional[str] = Field(default=None, max_length=1000)

    # Result
    file_url: Optional[str] = Field(default=None, max_length=500)
    file_name: Optional[str] = Field(default=None, max_length=255)
    file_size: Optional[int] = Field(default=None)
    rows_count: Optional[int] = Field(default=None)

    # Timing
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)

    # Expiration
    expires_at: Optional[datetime] = Field(default=None, description="File auto-delete time")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)


class ExportSchedule(SQLModel, table=True):
    """Scheduled automatic export."""

    __tablename__ = "export_schedules"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Owner
    created_by: int = Field(foreign_key="users.id", index=True)

    # Schedule info
    name: str = Field(max_length=255)
    template_id: int = Field(foreign_key="export_templates.id")
    export_format: ExportFormat = Field(default=ExportFormat.XLSX)

    # Frequency
    frequency: ScheduleFrequency = Field(default=ScheduleFrequency.WEEKLY)
    day_of_week: Optional[int] = Field(default=None, description="0=Monday, for weekly")
    day_of_month: Optional[int] = Field(default=None, description="1-28, for monthly")
    hour: int = Field(default=8, description="Hour to run (0-23)")
    minute: int = Field(default=0, description="Minute to run (0-59)")
    timezone: str = Field(default="Asia/Dushanbe", max_length=50)

    # Email delivery
    send_email: bool = Field(default=True)
    email_subject: Optional[str] = Field(default=None, max_length=255)

    # Status
    is_active: bool = Field(default=True)
    last_run_at: Optional[datetime] = Field(default=None)
    last_job_id: Optional[int] = Field(default=None, foreign_key="export_jobs.id")
    next_run_at: Optional[datetime] = Field(default=None, index=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ExportRecipient(SQLModel, table=True):
    """Email recipients for scheduled exports."""

    __tablename__ = "export_recipients"

    id: Optional[int] = Field(default=None, primary_key=True)
    schedule_id: int = Field(foreign_key="export_schedules.id", index=True)

    # Recipient
    user_id: Optional[int] = Field(default=None, foreign_key="users.id")
    email: str = Field(max_length=255)
    name: Optional[str] = Field(default=None, max_length=255)

    # Status
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)


class ExportColumnConfig(SQLModel, table=True):
    """Available columns for each export type."""

    __tablename__ = "export_column_configs"

    id: Optional[int] = Field(default=None, primary_key=True)
    export_type: ExportType = Field(index=True)

    # Column info
    column_key: str = Field(max_length=50)
    column_name_ru: str = Field(max_length=100)
    column_name_tj: str = Field(max_length=100)

    # Settings
    is_default: bool = Field(default=True, description="Included by default")
    is_required: bool = Field(default=False, description="Cannot be excluded")
    sort_order: int = Field(default=0)

    # Data type hint
    data_type: str = Field(default="string", max_length=20, description="string, number, date, percent")
