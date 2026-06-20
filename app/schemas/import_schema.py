"""
Import schemas for API.
"""

from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from enum import Enum


class ImportStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"


class ImportType(str, Enum):
    EMPLOYEES = "employees"
    STORES = "stores"
    COURSES = "courses"


class ImportErrorDetail(BaseModel):
    """Single import error."""
    row: int
    column: Optional[str] = None
    value: Optional[str] = None
    message: str
    severity: str = "error"


class ValidationResult(BaseModel):
    """Validation result before import."""
    is_valid: bool
    total_rows: int
    valid_rows: int
    duplicate_phones: int
    duplicate_codes: int
    missing_required: int
    errors: List[ImportErrorDetail]
    warnings: List[ImportErrorDetail]


class ImportHistoryRead(BaseModel):
    """Import history response."""
    id: int
    import_type: ImportType
    file_name: str
    file_size: int
    status: ImportStatus
    total_rows: int
    processed_rows: int
    success_count: int
    error_count: int
    skip_count: int
    imported_by: int
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ImportHistoryDetail(ImportHistoryRead):
    """Import history with errors."""
    errors: List[ImportErrorDetail] = []
    warnings: List[ImportErrorDetail] = []


class ImportResponse(BaseModel):
    """Import result response."""
    success: bool
    message: str
    import_id: int
    total_rows: int
    success_count: int
    error_count: int
    skip_count: int
    errors: List[ImportErrorDetail] = []
