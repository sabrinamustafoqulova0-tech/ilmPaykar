"""
Extended Certificate schemas - badges, sharing, showcase, renewal.
"""

from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List, Dict, Any
from datetime import datetime, date
from enum import Enum


# ============ Enums ============

class BadgeLevel(str, Enum):
    BRONZE = "bronze"
    SILVER = "silver"
    GOLD = "gold"
    PLATINUM = "platinum"


class BadgeCategory(str, Enum):
    COURSE = "course"
    SKILL = "skill"
    ACHIEVEMENT = "achievement"
    SPECIAL = "special"
    COMPLIANCE = "compliance"


class SharePlatform(str, Enum):
    LINK = "link"
    EMAIL = "email"
    LINKEDIN = "linkedin"
    TELEGRAM = "telegram"
    WHATSAPP = "whatsapp"


class RenewalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"


# ============ Badge Schemas ============

class BadgeCreate(BaseModel):
    """Create badge request."""
    name_ru: str = Field(..., max_length=255)
    name_tj: str = Field(..., max_length=255)
    description_ru: Optional[str] = Field(None, max_length=1000)
    description_tj: Optional[str] = Field(None, max_length=1000)
    category: BadgeCategory = BadgeCategory.ACHIEVEMENT
    level: BadgeLevel = BadgeLevel.BRONZE
    icon_url: Optional[str] = None
    color: str = Field(default="#4299e1", max_length=20)
    criteria: Optional[Dict[str, Any]] = None
    points_value: int = Field(default=0, ge=0)
    max_recipients: Optional[int] = Field(None, ge=1)
    is_auto_award: bool = True


class BadgeUpdate(BaseModel):
    """Update badge request."""
    name_ru: Optional[str] = Field(None, max_length=255)
    name_tj: Optional[str] = Field(None, max_length=255)
    description_ru: Optional[str] = Field(None, max_length=1000)
    description_tj: Optional[str] = Field(None, max_length=1000)
    category: Optional[BadgeCategory] = None
    level: Optional[BadgeLevel] = None
    icon_url: Optional[str] = None
    color: Optional[str] = Field(None, max_length=20)
    criteria: Optional[Dict[str, Any]] = None
    points_value: Optional[int] = Field(None, ge=0)
    max_recipients: Optional[int] = Field(None, ge=1)
    is_active: Optional[bool] = None
    is_auto_award: Optional[bool] = None


class BadgeResponse(BaseModel):
    """Badge response."""
    id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    category: str
    level: str
    icon_url: Optional[str] = None
    color: str
    points_value: int
    max_recipients: Optional[int] = None
    current_recipients: int
    is_active: bool
    is_auto_award: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BadgeListResponse(BaseModel):
    """List of badges."""
    items: List[BadgeResponse]
    total: int


class UserBadgeResponse(BaseModel):
    """User badge response."""
    user_badge_id: int
    badge_id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    category: str
    level: str
    icon_url: Optional[str] = None
    color: str
    points_value: int
    awarded_at: datetime
    is_featured: bool
    is_revoked: bool = False


class AwardBadgeRequest(BaseModel):
    """Request to award a badge."""
    user_id: int
    badge_id: int
    reason: Optional[str] = Field(None, max_length=500)


class RevokeBadgeRequest(BaseModel):
    """Request to revoke a badge."""
    reason: Optional[str] = Field(None, max_length=500)


# ============ Share Schemas ============

class ShareCreateRequest(BaseModel):
    """Create share request."""
    certificate_id: int
    platform: SharePlatform = SharePlatform.LINK
    recipient_email: Optional[str] = Field(None, max_length=255)
    recipient_name: Optional[str] = Field(None, max_length=255)
    message: Optional[str] = Field(None, max_length=1000)
    expires_days: Optional[int] = Field(None, ge=1, le=365)


class ShareResponse(BaseModel):
    """Share response."""
    id: int
    certificate_id: int
    platform: str
    share_code: str
    share_url: Optional[str] = None
    view_count: int
    expires_at: Optional[datetime] = None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SharedCertificateView(BaseModel):
    """View of a shared certificate."""
    certificate_number: str
    holder_name: str
    title_ru: str
    title_tj: str
    certificate_type: str
    issued_at: datetime
    valid_until: Optional[date] = None
    is_valid: bool
    issuer: str = "Paykar"
    share_message: Optional[str] = None


# ============ Renewal Schemas ============

class RenewalRequestCreate(BaseModel):
    """Create renewal request."""
    certificate_id: int
    reason: Optional[str] = Field(None, max_length=1000)


class RenewalRequestProcess(BaseModel):
    """Process renewal request."""
    status: RenewalStatus
    notes: Optional[str] = Field(None, max_length=1000)
    requires_reassessment: bool = False
    requires_course_retake: bool = False
    additional_requirements: Optional[str] = None


class RenewalRequestResponse(BaseModel):
    """Renewal request response."""
    id: int
    certificate_id: int
    user_id: int
    status: str
    reason: Optional[str] = None
    requires_reassessment: bool
    requires_course_retake: bool
    additional_requirements: Optional[str] = None
    processor_notes: Optional[str] = None
    processed_at: Optional[datetime] = None
    new_certificate_id: Optional[int] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RenewalRequestListResponse(BaseModel):
    """List of renewal requests."""
    items: List[RenewalRequestResponse]
    total: int


# ============ Showcase Schemas ============

class ShowcaseUpdateRequest(BaseModel):
    """Update showcase request."""
    is_public: Optional[bool] = None
    display_name: Optional[str] = Field(None, max_length=255)
    bio_ru: Optional[str] = Field(None, max_length=1000)
    bio_tj: Optional[str] = Field(None, max_length=1000)
    theme: Optional[str] = Field(None, max_length=50)
    primary_color: Optional[str] = Field(None, max_length=20)


class ShowcaseResponse(BaseModel):
    """Showcase response."""
    id: int
    user_id: int
    is_public: bool
    public_url_slug: Optional[str] = None
    display_name: Optional[str] = None
    bio_ru: Optional[str] = None
    bio_tj: Optional[str] = None
    theme: str
    primary_color: str
    total_views: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ShowcaseCertificateItem(BaseModel):
    """Certificate in showcase."""
    certificate_id: int
    certificate_number: str
    title_ru: str
    title_tj: str
    certificate_type: str
    issued_at: datetime
    is_featured: bool
    custom_description: Optional[str] = None


class ShowcaseBadgeItem(BaseModel):
    """Badge in showcase."""
    badge_id: int
    name_ru: str
    name_tj: str
    icon_url: Optional[str] = None
    color: str
    level: str
    awarded_at: datetime
    is_featured: bool


class ShowcaseContentResponse(BaseModel):
    """Full showcase content."""
    showcase: ShowcaseResponse
    certificates: List[ShowcaseCertificateItem]
    badges: List[ShowcaseBadgeItem]


class AddToShowcaseRequest(BaseModel):
    """Add certificate/badge to showcase."""
    certificate_id: Optional[int] = None
    badge_id: Optional[int] = None
    is_featured: bool = False


# ============ Group Schemas ============

class CertificateGroupCreate(BaseModel):
    """Create certificate group."""
    name_ru: str = Field(..., max_length=255)
    name_tj: str = Field(..., max_length=255)
    description_ru: Optional[str] = Field(None, max_length=500)
    description_tj: Optional[str] = Field(None, max_length=500)
    icon: Optional[str] = Field(None, max_length=100)
    color: str = Field(default="#4299e1", max_length=20)
    parent_id: Optional[int] = None


class CertificateGroupResponse(BaseModel):
    """Certificate group response."""
    id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    icon: Optional[str] = None
    color: str
    parent_id: Optional[int] = None
    sort_order: int
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


# ============ Statistics ============

class BadgeStats(BaseModel):
    """Badge statistics."""
    total_badges: int
    total_awarded: int
    by_category: Dict[str, int]
    by_level: Dict[str, int]


class SharingStats(BaseModel):
    """Sharing statistics."""
    total_shares: int
    total_views: int
    by_platform: Dict[str, int]


class ExtendedCertificateStats(BaseModel):
    """Extended certificate statistics."""
    badges: BadgeStats
    sharing: SharingStats
    expiring_soon: int  # Certificates expiring in 30 days
    pending_renewals: int
    public_showcases: int
