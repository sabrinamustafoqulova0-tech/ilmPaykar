"""
GDPR Schemas - data protection compliance DTOs.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

from app.models.gdpr import GDPRRequestType, GDPRRequestStatus, ConsentType


# ============ Request Schemas ============

class GDPRRequestCreate(BaseModel):
    """Create GDPR request."""
    request_type: GDPRRequestType
    reason: Optional[str] = None
    specific_data: Optional[Dict[str, Any]] = None


class GDPRRequestResponse(BaseModel):
    """GDPR request response."""
    id: int
    user_id: int
    request_type: GDPRRequestType
    status: GDPRRequestStatus
    reason: Optional[str] = None
    deadline_at: datetime
    result_file_url: Optional[str] = None
    verified_identity: bool
    created_at: datetime
    processed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class GDPRRequestDetail(GDPRRequestResponse):
    """Detailed GDPR request."""
    specific_data: Optional[str] = None
    result_notes: Optional[str] = None
    rejection_reason: Optional[str] = None
    assigned_to: Optional[int] = None
    verification_method: Optional[str] = None
    verified_at: Optional[datetime] = None
    verified_by: Optional[int] = None


class GDPRRequestAssign(BaseModel):
    """Assign GDPR request to admin."""
    assigned_to: int


class GDPRIdentityVerify(BaseModel):
    """Verify identity for GDPR request."""
    verification_method: str = Field(..., description="Method used: document, phone, email, etc.")


# ============ Consent Schemas ============

class ConsentUpdate(BaseModel):
    """Update consent."""
    consent_type: ConsentType
    granted: bool
    version: str = "1.0"


class ConsentResponse(BaseModel):
    """Consent response."""
    id: int
    user_id: int
    consent_type: ConsentType
    granted: bool
    version: str
    granted_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    source: str
    created_at: datetime

    class Config:
        from_attributes = True


class ConsentBatchUpdate(BaseModel):
    """Batch update consents."""
    consents: List[ConsentUpdate]


class UserConsentsResponse(BaseModel):
    """All user consents."""
    user_id: int
    consents: List[ConsentResponse]


# ============ Data Export ============

class DataExportResponse(BaseModel):
    """Data export result."""
    export_date: str
    request_id: int
    user: Optional[Dict[str, Any]] = None
    consents: List[Dict[str, Any]] = []
    enrollments: List[Dict[str, Any]] = []
    quiz_attempts: List[Dict[str, Any]] = []
    gamification: Optional[Dict[str, Any]] = None
    notifications: List[Dict[str, Any]] = []


# ============ Data Deletion ============

class DataDeletionResponse(BaseModel):
    """Data deletion result."""
    status: str
    anonymized_hash: str
    records_deleted: Dict[str, int]


# ============ Retention Policy ============

class RetentionPolicyCreate(BaseModel):
    """Create retention policy."""
    name: str = Field(..., max_length=255)
    description: Optional[str] = None
    data_category: str
    table_name: Optional[str] = None
    retention_days: int = Field(..., ge=1)
    action: str = "anonymize"
    is_automated: bool = False


class RetentionPolicyResponse(BaseModel):
    """Retention policy response."""
    id: int
    name: str
    description: Optional[str] = None
    data_category: str
    table_name: Optional[str] = None
    retention_days: int
    action: str
    is_automated: bool
    last_run_at: Optional[datetime] = None
    next_run_at: Optional[datetime] = None
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class RetentionRunResponse(BaseModel):
    """Retention policy run result."""
    policy_id: int
    records_affected: int
    next_run_at: str


# ============ Processing Log ============

class ProcessingLogResponse(BaseModel):
    """Processing log response."""
    id: int
    action: str
    data_category: str
    affected_user_id: Optional[int] = None
    performed_by: Optional[int] = None
    performed_by_system: bool
    gdpr_request_id: Optional[int] = None
    records_affected: int
    legal_basis: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Statistics ============

class GDPRStatsResponse(BaseModel):
    """GDPR compliance statistics."""
    pending_requests: int
    overdue_requests: int
    completed_this_month: int
    compliance_status: str  # "ok" or "warning"
