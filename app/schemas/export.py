"""
Export Center schemas.
"""

from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List, Dict, Any
from app.models.export import ExportType, ExportFormat, JobStatus, ScheduleFrequency


# ============ Column Config Schemas ============

class ExportColumnRead(BaseModel):
    """Export column configuration."""
    column_key: str
    column_name_ru: str
    column_name_tj: str
    is_default: bool
    is_required: bool
    data_type: str

    class Config:
        from_attributes = True


# ============ Template Schemas ============

class ExportTemplateCreate(BaseModel):
    """Create export template."""
    name: str = Field(max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)
    export_type: ExportType
    default_format: ExportFormat = ExportFormat.XLSX
    filters: Optional[Dict[str, Any]] = None
    columns: Optional[List[str]] = None
    sort_by: Optional[str] = None
    sort_desc: bool = False
    is_public: bool = False


class ExportTemplateUpdate(BaseModel):
    """Update export template."""
    name: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)
    default_format: Optional[ExportFormat] = None
    filters: Optional[Dict[str, Any]] = None
    columns: Optional[List[str]] = None
    sort_by: Optional[str] = None
    sort_desc: Optional[bool] = None
    is_public: Optional[bool] = None
    is_active: Optional[bool] = None


class ExportTemplateRead(BaseModel):
    """Export template response."""
    id: int
    name: str
    description: Optional[str] = None
    export_type: ExportType
    default_format: ExportFormat
    filters: Optional[Dict[str, Any]] = None
    columns: Optional[List[str]] = None
    sort_by: Optional[str] = None
    sort_desc: bool
    is_public: bool
    is_active: bool
    created_by: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ============ Job Schemas ============

class ExportJobCreate(BaseModel):
    """Create export job."""
    export_type: ExportType
    export_format: ExportFormat = ExportFormat.XLSX
    template_id: Optional[int] = None
    filters: Optional[Dict[str, Any]] = None
    columns: Optional[List[str]] = None


class ExportJobRead(BaseModel):
    """Export job response."""
    id: int
    export_type: ExportType
    export_format: ExportFormat
    template_id: Optional[int] = None
    status: JobStatus
    progress: int
    error_message: Optional[str] = None
    file_url: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None
    rows_count: Optional[int] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    created_by: int
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Schedule Schemas ============

class ExportRecipientCreate(BaseModel):
    """Add recipient to schedule."""
    user_id: Optional[int] = None
    email: str = Field(max_length=255)
    name: Optional[str] = Field(default=None, max_length=255)


class ExportRecipientRead(BaseModel):
    """Recipient response."""
    id: int
    user_id: Optional[int] = None
    email: str
    name: Optional[str] = None
    is_active: bool

    class Config:
        from_attributes = True


class ExportScheduleCreate(BaseModel):
    """Create export schedule."""
    name: str = Field(max_length=255)
    template_id: int
    export_format: ExportFormat = ExportFormat.XLSX
    frequency: ScheduleFrequency = ScheduleFrequency.WEEKLY
    day_of_week: Optional[int] = Field(default=None, ge=0, le=6)
    day_of_month: Optional[int] = Field(default=None, ge=1, le=28)
    hour: int = Field(default=8, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    timezone: str = Field(default="Asia/Dushanbe", max_length=50)
    send_email: bool = True
    email_subject: Optional[str] = Field(default=None, max_length=255)
    recipients: List[ExportRecipientCreate] = []


class ExportScheduleUpdate(BaseModel):
    """Update export schedule."""
    name: Optional[str] = Field(default=None, max_length=255)
    export_format: Optional[ExportFormat] = None
    frequency: Optional[ScheduleFrequency] = None
    day_of_week: Optional[int] = Field(default=None, ge=0, le=6)
    day_of_month: Optional[int] = Field(default=None, ge=1, le=28)
    hour: Optional[int] = Field(default=None, ge=0, le=23)
    minute: Optional[int] = Field(default=None, ge=0, le=59)
    send_email: Optional[bool] = None
    email_subject: Optional[str] = Field(default=None, max_length=255)
    is_active: Optional[bool] = None


class ExportScheduleRead(BaseModel):
    """Export schedule response."""
    id: int
    name: str
    template_id: int
    template_name: Optional[str] = None
    export_type: Optional[ExportType] = None
    export_format: ExportFormat
    frequency: ScheduleFrequency
    day_of_week: Optional[int] = None
    day_of_month: Optional[int] = None
    hour: int
    minute: int
    timezone: str
    send_email: bool
    email_subject: Optional[str] = None
    is_active: bool
    last_run_at: Optional[datetime] = None
    next_run_at: Optional[datetime] = None
    recipients: List[ExportRecipientRead] = []
    created_by: int
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Quick Export Schemas ============

class QuickExportRequest(BaseModel):
    """Quick export without template."""
    export_type: ExportType
    export_format: ExportFormat = ExportFormat.XLSX
    filters: Optional[Dict[str, Any]] = None
    columns: Optional[List[str]] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None


# ============ Available Exports ============

class ExportTypeInfo(BaseModel):
    """Information about export type."""
    export_type: ExportType
    name_ru: str
    name_tj: str
    description_ru: str
    description_tj: str
    available_formats: List[ExportFormat]
    available_columns: List[ExportColumnRead]
    available_filters: List[str]


# ============ Stats Schemas ============

class ExportStats(BaseModel):
    """Export statistics."""
    total_jobs: int
    completed_jobs: int
    failed_jobs: int
    pending_jobs: int
    active_schedules: int
    total_templates: int
    jobs_today: int
    avg_processing_time_seconds: Optional[float] = None
