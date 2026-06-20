"""
Import history model - tracks Excel imports.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional
from sqlmodel import SQLModel, Field
from sqlalchemy import Column, String
from enum import Enum


class ImportStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"  # Some rows failed


class ImportType(str, Enum):
    EMPLOYEES = "employees"
    STORES = "stores"
    COURSES = "courses"


class ImportHistory(SQLModel, table=True):
    """Import history entry."""

    __tablename__ = "import_history"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Import info
    import_type: str = Field(sa_column=Column(String(50), nullable=False, index=True))
    file_name: str = Field(max_length=255)
    file_size: int = Field(default=0)

    # Status
    status: str = Field(sa_column=Column(String(20), nullable=False, server_default="pending", index=True))

    # Statistics
    total_rows: int = Field(default=0)
    processed_rows: int = Field(default=0)
    success_count: int = Field(default=0)
    error_count: int = Field(default=0)
    skip_count: int = Field(default=0)  # Duplicates skipped

    # Results
    errors_json: Optional[str] = Field(default=None, description="JSON array of errors")
    warnings_json: Optional[str] = Field(default=None, description="JSON array of warnings")

    # Actor
    imported_by: int = Field(foreign_key="users.id", index=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)


class ImportError(SQLModel):
    """Import error detail (not a table)."""
    row: int
    column: Optional[str] = None
    value: Optional[str] = None
    message: str
    severity: str = "error"  # error, warning
