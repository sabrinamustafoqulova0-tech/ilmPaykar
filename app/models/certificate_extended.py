"""
Extended Certificate models - sharing, badges, renewal, showcase.
"""

from datetime import datetime, date
from typing import Optional, List
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

from app.utils.datetime_utils import utc_now


class BadgeLevel(str, Enum):
    """Badge achievement level."""
    BRONZE = "bronze"
    SILVER = "silver"
    GOLD = "gold"
    PLATINUM = "platinum"


class BadgeCategory(str, Enum):
    """Badge category."""
    COURSE = "course"
    SKILL = "skill"
    ACHIEVEMENT = "achievement"
    SPECIAL = "special"
    COMPLIANCE = "compliance"


class SharePlatform(str, Enum):
    """Share platform."""
    LINK = "link"
    EMAIL = "email"
    LINKEDIN = "linkedin"
    TELEGRAM = "telegram"
    WHATSAPP = "whatsapp"


class RenewalStatus(str, Enum):
    """Certificate renewal request status."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"


# ============ Digital Badges ============

class Badge(SQLModel, table=True):
    """Digital badge definition."""
    __tablename__ = "badges"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    # Badge details
    category: BadgeCategory = Field(default=BadgeCategory.ACHIEVEMENT)
    level: BadgeLevel = Field(default=BadgeLevel.BRONZE)

    # Visual
    icon_url: Optional[str] = Field(default=None, max_length=500)
    color: str = Field(default="#4299e1", max_length=20)

    # Criteria (JSON)
    # Example: {"type": "course_complete", "course_id": 5}
    # Example: {"type": "courses_count", "min_count": 10}
    # Example: {"type": "skill_level", "skill_id": 3, "min_level": 4}
    criteria_json: Optional[str] = Field(default=None)

    # Points value
    points_value: int = Field(default=0)

    # Rarity
    max_recipients: Optional[int] = Field(default=None, description="Limit badge recipients")
    current_recipients: int = Field(default=0)

    # Status
    is_active: bool = Field(default=True)
    is_auto_award: bool = Field(default=True, description="Auto-award when criteria met")

    # Dates
    available_from: Optional[datetime] = Field(default=None)
    available_until: Optional[datetime] = Field(default=None)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class UserBadge(SQLModel, table=True):
    """Badge awarded to a user."""
    __tablename__ = "user_badges"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    badge_id: int = Field(foreign_key="badges.id", index=True)

    # Award details
    awarded_at: datetime = Field(default_factory=utc_now)
    awarded_by: Optional[int] = Field(default=None, foreign_key="users.id")
    award_reason: Optional[str] = Field(default=None, max_length=500)

    # Reference (what triggered the award)
    reference_type: Optional[str] = Field(default=None, max_length=50)
    reference_id: Optional[int] = Field(default=None)

    # Display settings
    is_featured: bool = Field(default=False, description="Show on profile")
    is_public: bool = Field(default=True)
    display_order: int = Field(default=0)

    # Revocation
    is_revoked: bool = Field(default=False)
    revoked_at: Optional[datetime] = Field(default=None)
    revoked_by: Optional[int] = Field(default=None, foreign_key="users.id")
    revoke_reason: Optional[str] = Field(default=None, max_length=500)


# ============ Certificate Sharing ============

class CertificateShare(SQLModel, table=True):
    """Certificate share tracking."""
    __tablename__ = "certificate_shares"

    id: Optional[int] = Field(default=None, primary_key=True)
    certificate_id: int = Field(foreign_key="certificates.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Share details
    platform: SharePlatform = Field(default=SharePlatform.LINK)
    share_code: str = Field(max_length=100, unique=True)
    share_url: Optional[str] = Field(default=None, max_length=500)

    # Recipient (for email shares)
    recipient_email: Optional[str] = Field(default=None, max_length=255)
    recipient_name: Optional[str] = Field(default=None, max_length=255)
    message: Optional[str] = Field(default=None, max_length=1000)

    # Stats
    view_count: int = Field(default=0)
    last_viewed_at: Optional[datetime] = Field(default=None)

    # Expiration
    expires_at: Optional[datetime] = Field(default=None)
    is_active: bool = Field(default=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


class CertificateShareView(SQLModel, table=True):
    """Track views of shared certificates."""
    __tablename__ = "certificate_share_views"

    id: Optional[int] = Field(default=None, primary_key=True)
    share_id: int = Field(foreign_key="certificate_shares.id", index=True)

    # Viewer info
    viewer_ip: Optional[str] = Field(default=None, max_length=50)
    viewer_user_agent: Optional[str] = Field(default=None, max_length=500)
    viewer_user_id: Optional[int] = Field(default=None, foreign_key="users.id")

    viewed_at: datetime = Field(default_factory=utc_now)


# ============ Certificate Renewal ============

class CertificateRenewalRequest(SQLModel, table=True):
    """Request to renew an expired or expiring certificate."""
    __tablename__ = "certificate_renewal_requests"

    id: Optional[int] = Field(default=None, primary_key=True)
    certificate_id: int = Field(foreign_key="certificates.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Request details
    status: RenewalStatus = Field(default=RenewalStatus.PENDING)
    reason: Optional[str] = Field(default=None, max_length=1000)

    # Renewal requirements
    requires_reassessment: bool = Field(default=False)
    requires_course_retake: bool = Field(default=False)
    additional_requirements: Optional[str] = Field(default=None)

    # Processing
    processed_by: Optional[int] = Field(default=None, foreign_key="users.id")
    processed_at: Optional[datetime] = Field(default=None)
    processor_notes: Optional[str] = Field(default=None, max_length=1000)

    # New certificate (if renewed)
    new_certificate_id: Optional[int] = Field(default=None, foreign_key="certificates.id")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


# ============ Certificate Showcase ============

class CertificateShowcase(SQLModel, table=True):
    """User's public certificate showcase/portfolio."""
    __tablename__ = "certificate_showcases"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True)

    # Showcase settings
    is_public: bool = Field(default=True)
    public_url_slug: Optional[str] = Field(default=None, max_length=100, unique=True)

    # Profile
    display_name: Optional[str] = Field(default=None, max_length=255)
    bio_ru: Optional[str] = Field(default=None, max_length=1000)
    bio_tj: Optional[str] = Field(default=None, max_length=1000)
    avatar_url: Optional[str] = Field(default=None, max_length=500)

    # Theme
    theme: str = Field(default="default", max_length=50)
    primary_color: str = Field(default="#4299e1", max_length=20)

    # Stats
    total_views: int = Field(default=0)
    last_viewed_at: Optional[datetime] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ShowcaseCertificate(SQLModel, table=True):
    """Certificate displayed in showcase."""
    __tablename__ = "showcase_certificates"

    id: Optional[int] = Field(default=None, primary_key=True)
    showcase_id: int = Field(foreign_key="certificate_showcases.id", index=True)
    certificate_id: int = Field(foreign_key="certificates.id", index=True)

    # Display settings
    is_featured: bool = Field(default=False)
    display_order: int = Field(default=0)
    custom_description: Optional[str] = Field(default=None, max_length=500)

    added_at: datetime = Field(default_factory=utc_now)


class ShowcaseBadge(SQLModel, table=True):
    """Badge displayed in showcase."""
    __tablename__ = "showcase_badges"

    id: Optional[int] = Field(default=None, primary_key=True)
    showcase_id: int = Field(foreign_key="certificate_showcases.id", index=True)
    user_badge_id: int = Field(foreign_key="user_badges.id", index=True)

    # Display settings
    is_featured: bool = Field(default=False)
    display_order: int = Field(default=0)

    added_at: datetime = Field(default_factory=utc_now)


# ============ Certificate Groups ============

class CertificateGroup(SQLModel, table=True):
    """Group certificates by category for organization."""
    __tablename__ = "certificate_groups"

    id: Optional[int] = Field(default=None, primary_key=True)

    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    icon: Optional[str] = Field(default=None, max_length=100)
    color: str = Field(default="#4299e1", max_length=20)

    # Parent group (for hierarchy)
    parent_id: Optional[int] = Field(default=None, foreign_key="certificate_groups.id")

    sort_order: int = Field(default=0)
    is_active: bool = Field(default=True)

    created_at: datetime = Field(default_factory=utc_now)


class CertificateGroupMembership(SQLModel, table=True):
    """Assign certificates to groups."""
    __tablename__ = "certificate_group_memberships"

    id: Optional[int] = Field(default=None, primary_key=True)
    certificate_id: int = Field(foreign_key="certificates.id", index=True)
    group_id: int = Field(foreign_key="certificate_groups.id", index=True)

    added_at: datetime = Field(default_factory=utc_now)


# ============ Certificate Notifications ============

class CertificateExpiryNotification(SQLModel, table=True):
    """Track certificate expiry notifications sent."""
    __tablename__ = "certificate_expiry_notifications"

    id: Optional[int] = Field(default=None, primary_key=True)
    certificate_id: int = Field(foreign_key="certificates.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Notification details
    days_until_expiry: int
    notification_type: str = Field(max_length=50)  # email, push, in_app
    sent_at: datetime = Field(default_factory=utc_now)

    # Status
    is_read: bool = Field(default=False)
    read_at: Optional[datetime] = Field(default=None)


# ============ LinkedIn Integration ============

class LinkedInCertificatePost(SQLModel, table=True):
    """Track certificates posted to LinkedIn."""
    __tablename__ = "linkedin_certificate_posts"

    id: Optional[int] = Field(default=None, primary_key=True)
    certificate_id: int = Field(foreign_key="certificates.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # LinkedIn details
    linkedin_post_url: Optional[str] = Field(default=None, max_length=500)
    posted_at: datetime = Field(default_factory=utc_now)

    # Status
    status: str = Field(default="pending", max_length=50)  # pending, posted, failed
    error_message: Optional[str] = Field(default=None, max_length=500)
