"""
GDPR Compliance - data export, deletion, and consent management.
"""

from datetime import datetime
from typing import Optional, List
from enum import Enum
from sqlmodel import SQLModel, Field, Relationship

from app.utils.datetime_utils import utc_now


class GDPRRequestType(str, Enum):
    """Types of GDPR requests."""
    DATA_EXPORT = "data_export"          # Export all user data
    DATA_DELETE = "data_delete"          # Delete/anonymize user data
    DATA_RECTIFY = "data_rectify"        # Correct user data
    DATA_RESTRICT = "data_restrict"      # Restrict processing
    DATA_PORTABILITY = "data_portability"  # Data in portable format


class GDPRRequestStatus(str, Enum):
    """Status of GDPR request."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class ConsentType(str, Enum):
    """Types of user consent."""
    TERMS_OF_SERVICE = "terms_of_service"
    PRIVACY_POLICY = "privacy_policy"
    MARKETING_EMAIL = "marketing_email"
    MARKETING_SMS = "marketing_sms"
    MARKETING_PUSH = "marketing_push"
    ANALYTICS = "analytics"
    THIRD_PARTY_SHARING = "third_party_sharing"
    PROFILING = "profiling"
    COOKIES = "cookies"


class GDPRRequest(SQLModel, table=True):
    """GDPR data request from user."""
    __tablename__ = "gdpr_requests"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    request_type: GDPRRequestType
    status: GDPRRequestStatus = Field(default=GDPRRequestStatus.PENDING)

    # Request details
    reason: Optional[str] = None  # User's reason for request
    specific_data: Optional[str] = None  # JSON: specific data requested

    # Processing
    assigned_to: Optional[int] = Field(default=None, foreign_key="users.id")
    processed_at: Optional[datetime] = None
    deadline_at: datetime  # Must be processed within 30 days

    # Result
    result_file_url: Optional[str] = None  # For data export
    result_notes: Optional[str] = None
    rejection_reason: Optional[str] = None

    # Verification
    verified_identity: bool = Field(default=False)
    verification_method: Optional[str] = None
    verified_at: Optional[datetime] = None
    verified_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Audit
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class UserConsent(SQLModel, table=True):
    """User consent records."""
    __tablename__ = "user_consents"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    consent_type: ConsentType
    granted: bool = Field(default=False)

    # Consent details
    version: str = Field(default="1.0")  # Version of policy/terms
    consent_text: Optional[str] = None   # Text shown to user

    # Timestamps
    granted_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None

    # Source
    source: str = Field(default="web")  # web, mobile, api, admin
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    class Config:
        # Unique constraint on user_id + consent_type
        pass


class DataRetentionPolicy(SQLModel, table=True):
    """Data retention policies for GDPR compliance."""
    __tablename__ = "data_retention_policies"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Policy info
    name: str = Field(max_length=255)
    description: Optional[str] = None

    # What data
    data_category: str  # user_data, learning_history, messages, etc.
    table_name: Optional[str] = None  # Specific table if applicable

    # Retention period
    retention_days: int  # Days to keep data
    action: str = Field(default="anonymize")  # anonymize, delete, archive

    # Automation
    is_automated: bool = Field(default=False)
    last_run_at: Optional[datetime] = None
    next_run_at: Optional[datetime] = None

    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DataProcessingLog(SQLModel, table=True):
    """Log of data processing activities for GDPR compliance."""
    __tablename__ = "data_processing_logs"

    id: Optional[int] = Field(default=None, primary_key=True)

    # What happened
    action: str  # export, delete, anonymize, access, modify
    data_category: str
    affected_user_id: Optional[int] = Field(default=None, foreign_key="users.id")

    # Who/what did it
    performed_by: Optional[int] = Field(default=None, foreign_key="users.id")
    performed_by_system: bool = Field(default=False)
    gdpr_request_id: Optional[int] = Field(default=None, foreign_key="gdpr_requests.id")

    # Details
    records_affected: int = Field(default=0)
    details_json: Optional[str] = None

    # Legal basis
    legal_basis: Optional[str] = None  # consent, contract, legal_obligation, etc.

    created_at: datetime = Field(default_factory=utc_now)


class AnonymizedUserData(SQLModel, table=True):
    """Store anonymized user data for analytics after deletion."""
    __tablename__ = "anonymized_user_data"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Original user reference (hashed)
    original_user_hash: str = Field(index=True)

    # Anonymized demographics (for analytics)
    store_id: Optional[int] = None
    role_category: Optional[str] = None  # learner, admin, etc.
    hire_year: Optional[int] = None

    # Learning stats (aggregated)
    total_courses_completed: int = Field(default=0)
    total_learning_hours: float = Field(default=0)
    average_quiz_score: Optional[float] = None

    # Deletion info
    deleted_at: datetime = Field(default_factory=utc_now)
    deletion_reason: Optional[str] = None
