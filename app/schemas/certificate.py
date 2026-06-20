"""
Certificate schemas.
"""

from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List, Any
from datetime import datetime, date
from enum import Enum


class CertificateType(str, Enum):
    """Certificate type enum."""
    COURSE = "course"
    LEARNING_PATH = "learning_path"


class ReferenceType(str, Enum):
    """Reference type enum."""
    COURSE = "course"
    LEARNING_PATH = "learning_path"
    COURSE_PROGRESS = "course_progress"
    PATH_PROGRESS = "path_progress"


class TemplateType(str, Enum):
    """Template type enum."""
    DEFAULT = "default"
    COURSE = "course"
    CUSTOM = "custom"


class TemplateOrientation(str, Enum):
    """Template orientation."""
    LANDSCAPE = "landscape"
    PORTRAIT = "portrait"


# ============ Template Schemas ============

class TemplateTextSettings(BaseModel):
    """Text element settings for certificate template."""
    x_mm: float = Field(description="X position in mm from left")
    y_mm: float = Field(description="Y position in mm from top")
    font_size: int = Field(default=24)
    font_family: str = Field(default="DejaVu Sans")
    font_color: str = Field(default="#1a365d")
    font_weight: str = Field(default="normal")  # normal, bold
    text_align: str = Field(default="center")  # left, center, right
    max_width_mm: Optional[float] = None


class TemplateSettings(BaseModel):
    """Full template settings."""
    # Text positions
    title_position: Optional[TemplateTextSettings] = None  # "СЕРТИФИКАТ"
    recipient_position: Optional[TemplateTextSettings] = None  # User name
    course_title_position: Optional[TemplateTextSettings] = None  # Course name
    date_position: Optional[TemplateTextSettings] = None  # Completion date
    cert_number_position: Optional[TemplateTextSettings] = None  # Certificate number
    validity_position: Optional[TemplateTextSettings] = None  # Valid until
    issuer_position: Optional[TemplateTextSettings] = None  # Issuer name/signature

    # QR code settings
    qr_x_mm: float = Field(default=15)
    qr_y_mm: float = Field(default=170)
    qr_size_mm: float = Field(default=25)
    show_qr: bool = Field(default=True)

    # Colors
    primary_color: str = Field(default="#1a365d")
    secondary_color: str = Field(default="#c6a94a")
    text_color: str = Field(default="#4a5568")

    # Additional text
    subtitle_text_ru: Optional[str] = None
    subtitle_text_tj: Optional[str] = None
    description_text_ru: Optional[str] = None
    description_text_tj: Optional[str] = None


class CertificateTemplateCreate(BaseModel):
    """Create certificate template request."""
    name_ru: str = Field(..., max_length=255)
    name_tj: str = Field(..., max_length=255)
    description_ru: Optional[str] = Field(None, max_length=500)
    description_tj: Optional[str] = Field(None, max_length=500)
    template_type: TemplateType = TemplateType.CUSTOM
    orientation: TemplateOrientation = TemplateOrientation.LANDSCAPE
    width_mm: int = Field(default=297)
    height_mm: int = Field(default=210)
    settings: Optional[TemplateSettings] = None
    is_default: bool = False


class CertificateTemplateUpdate(BaseModel):
    """Update certificate template request."""
    name_ru: Optional[str] = Field(None, max_length=255)
    name_tj: Optional[str] = Field(None, max_length=255)
    description_ru: Optional[str] = Field(None, max_length=500)
    description_tj: Optional[str] = Field(None, max_length=500)
    template_type: Optional[TemplateType] = None
    orientation: Optional[TemplateOrientation] = None
    width_mm: Optional[int] = None
    height_mm: Optional[int] = None
    settings: Optional[TemplateSettings] = None
    is_active: Optional[bool] = None
    is_default: Optional[bool] = None


class CertificateTemplateResponse(BaseModel):
    """Certificate template response."""
    id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    template_type: str
    background_url: Optional[str] = None
    orientation: str
    width_mm: int
    height_mm: int
    settings: Optional[dict] = None
    is_active: bool
    is_default: bool
    created_by: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CertificateTemplateListResponse(BaseModel):
    """List of certificate templates."""
    items: List[CertificateTemplateResponse]
    total: int


class TemplatePreviewRequest(BaseModel):
    """Request to preview a template."""
    template_id: Optional[int] = None
    user_name: str = Field(default="Иванов Иван Иванович")
    course_title: str = Field(default="Пример курса обучения")
    completion_date: Optional[date] = None
    valid_until: Optional[date] = None


# ============ Base Schemas ============

class CertificateBase(BaseModel):
    """Base certificate schema."""
    title_ru: str = Field(..., max_length=500)
    title_tj: str = Field(..., max_length=500)
    valid_until: Optional[date] = None


# ============ Response Schemas ============

class CertificateResponse(BaseModel):
    """Certificate response schema."""
    id: int
    certificate_number: str
    certificate_type: str
    title_ru: str
    title_tj: str
    issued_at: datetime
    valid_until: Optional[date] = None
    is_valid: bool
    pdf_url: Optional[str] = None
    verification_code: Optional[str] = None
    template_id: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


class CertificateDetailResponse(CertificateResponse):
    """Detailed certificate response with user info."""
    user_id: int
    user_name: Optional[str] = None
    reference_type: str
    reference_id: int
    created_at: datetime


class CertificateListResponse(BaseModel):
    """List of certificates response."""
    items: List[CertificateResponse]
    total: int


class CertificateVerifyResponse(BaseModel):
    """Certificate verification response."""
    is_valid: bool
    certificate_number: str
    holder_name: str
    title_ru: str
    title_tj: str
    certificate_type: str
    issued_at: datetime
    valid_until: Optional[date] = None
    issuer: str = "Paykar"
    verification_message: str


# ============ Create/Issue Schemas ============

class CertificateIssueRequest(BaseModel):
    """Request to issue a certificate."""
    user_id: int
    certificate_type: CertificateType
    reference_type: ReferenceType
    reference_id: int
    title_ru: str = Field(..., max_length=500)
    title_tj: str = Field(..., max_length=500)
    valid_until: Optional[date] = None
    template_id: Optional[int] = None  # Use specific template
    generate_pdf: bool = True


class CertificateBulkIssueRequest(BaseModel):
    """Request to issue certificates in bulk."""
    user_ids: List[int]
    certificate_type: CertificateType
    reference_type: ReferenceType
    reference_id: int
    title_ru: str = Field(..., max_length=500)
    title_tj: str = Field(..., max_length=500)
    valid_until: Optional[date] = None
    template_id: Optional[int] = None  # Use specific template
    generate_pdf: bool = True


class CertificateBulkIssueResponse(BaseModel):
    """Response for bulk certificate issuance."""
    issued_count: int
    failed_count: int
    certificate_numbers: List[str]
    errors: List[str]


# ============ Revoke Schema ============

class CertificateRevokeRequest(BaseModel):
    """Request to revoke a certificate."""
    reason: Optional[str] = Field(None, max_length=500)


# ============ Statistics ============

class CertificateStats(BaseModel):
    """Certificate statistics."""
    total_issued: int
    total_valid: int
    total_expired: int
    total_revoked: int
    by_type: dict  # {type: count}
    issued_last_30_days: int
    issued_last_7_days: int


# ============ Filter Schema ============

class CertificateFilter(BaseModel):
    """Certificate filter parameters."""
    certificate_type: Optional[CertificateType] = None
    is_valid: Optional[bool] = None
    user_id: Optional[int] = None
    issued_from: Optional[date] = None
    issued_to: Optional[date] = None
    search: Optional[str] = None
