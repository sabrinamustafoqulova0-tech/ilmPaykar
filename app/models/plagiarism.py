"""
Plagiarism Detection models.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, TYPE_CHECKING
from sqlmodel import SQLModel, Field
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.quiz import AssignmentSubmission


class PlagiarismProvider(str, Enum):
    ANTIPLAGIAT = "antiplagiat"
    TURNITIN = "turnitin"
    COPYSCAPE = "copyscape"
    INTERNAL = "internal"


class PlagiarismReportStatus(str, Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class PlagiarismConfig(SQLModel, table=True):
    """Plagiarism detection service configuration."""

    __tablename__ = "plagiarism_configs"

    id: Optional[int] = Field(default=None, primary_key=True)

    provider: str = Field(max_length=50)
    name: str = Field(max_length=255)

    # API settings
    api_url: Optional[str] = Field(default=None, max_length=500)
    api_key_encrypted: Optional[str] = Field(default=None)
    api_secret_encrypted: Optional[str] = Field(default=None)

    # Provider-specific settings
    settings_json: Optional[str] = Field(default=None)

    # Usage settings
    enabled_for_assignments: bool = Field(default=True)
    auto_check: bool = Field(default=False, description="Auto-check on submission")
    threshold_percent: int = Field(default=30, description="Alert threshold")

    # Status
    enabled: bool = Field(default=False)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class PlagiarismReport(SQLModel, table=True):
    """Plagiarism check report for a submission."""

    __tablename__ = "plagiarism_reports"

    id: Optional[int] = Field(default=None, primary_key=True)
    config_id: int = Field(foreign_key="plagiarism_configs.id")
    submission_id: int = Field(foreign_key="assignment_submissions.id", index=True)

    # External reference
    external_id: Optional[str] = Field(default=None, max_length=255)

    # Status
    status: str = Field(default=PlagiarismReportStatus.PENDING)

    # Results
    similarity_percent: Optional[float] = Field(default=None)
    originality_percent: Optional[float] = Field(default=None)
    report_url: Optional[str] = Field(default=None, max_length=500)
    report_pdf_url: Optional[str] = Field(default=None, max_length=500)

    # Details
    sources_json: Optional[str] = Field(default=None, description="List of matching sources")
    matches_count: Optional[int] = Field(default=None)
    word_count: Optional[int] = Field(default=None)

    # Error handling
    error_message: Optional[str] = Field(default=None)

    # Timestamps
    submitted_at: Optional[datetime] = Field(default=None)
    checked_at: Optional[datetime] = Field(default=None)

    # Audit
    requested_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


"""
Example sources_json:
[
    {
        "url": "https://example.com/article",
        "title": "Some Article",
        "match_percent": 15.5,
        "matched_text_count": 3
    }
]
"""
