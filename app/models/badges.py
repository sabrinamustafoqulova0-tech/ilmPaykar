"""
OpenBadges models - digital badges and credentials.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum
import uuid

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.course import Course
    from app.models.learning_path import LearningPath


class BadgeVisibility(str, Enum):
    PUBLIC = "public"
    PRIVATE = "private"
    BADGE_ONLY = "badge_only"


class BadgeTemplate(SQLModel, table=True):
    """Badge template - defines a type of badge that can be issued."""

    __tablename__ = "badge_templates"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: str
    description_tj: str
    image_url: str = Field(max_length=500)

    # Criteria
    criteria_narrative_ru: Optional[str] = Field(default=None)
    criteria_narrative_tj: Optional[str] = Field(default=None)
    criteria_url: Optional[str] = Field(default=None, max_length=500)
    criteria_json: Optional[str] = Field(default=None, description="Machine-readable criteria")

    # Issuer info (OpenBadges 2.0)
    issuer_name: str = Field(max_length=255)
    issuer_url: Optional[str] = Field(default=None, max_length=500)
    issuer_email: Optional[str] = Field(default=None, max_length=255)
    issuer_image_url: Optional[str] = Field(default=None, max_length=500)

    # Badge class
    badge_class: Optional[str] = Field(default=None, max_length=100)
    tags_json: Optional[str] = Field(default=None)
    alignment_json: Optional[str] = Field(default=None, description="Alignment to standards/competencies")

    # Expiration
    expires_days: Optional[int] = Field(default=None, description="Days until badge expires after issue")

    # OpenBadges settings
    version: str = Field(default="2.0")
    is_open_badge: bool = Field(default=True)

    # Status
    is_active: bool = Field(default=True, index=True)

    # Auto-issue settings
    auto_issue: bool = Field(default=False)
    auto_issue_config_json: Optional[str] = Field(default=None, description="Conditions for auto-issuing")

    # Linked content
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    learning_path_id: Optional[int] = Field(default=None, foreign_key="learning_paths.id")

    # Stats
    total_issued: int = Field(default=0)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    issued_badges: List["BadgeIssued"] = Relationship(back_populates="template")
    endorsements: List["BadgeEndorsement"] = Relationship(back_populates="badge_template")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class BadgeIssued(SQLModel, table=True):
    """Issued badge instance."""

    __tablename__ = "badge_issued"

    id: Optional[int] = Field(default=None, primary_key=True)
    badge_template_id: int = Field(foreign_key="badge_templates.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Unique identifier for OpenBadges
    uid: str = Field(max_length=100, unique=True, default_factory=lambda: str(uuid.uuid4()))

    # Issue/Expiry
    issued_at: datetime = Field(default_factory=utc_now)
    expires_at: Optional[datetime] = Field(default=None)

    # Revocation
    revoked: bool = Field(default=False)
    revoked_at: Optional[datetime] = Field(default=None)
    revocation_reason: Optional[str] = Field(default=None)

    # Evidence
    evidence_url: Optional[str] = Field(default=None, max_length=500)
    evidence_narrative: Optional[str] = Field(default=None)
    narrative: Optional[str] = Field(default=None)

    # OpenBadges assertion
    assertion_json: Optional[str] = Field(default=None, description="Full OpenBadge assertion")
    baked_image_url: Optional[str] = Field(default=None, max_length=500, description="Badge image with embedded assertion")
    verification_url: Optional[str] = Field(default=None, max_length=500)

    # Source
    issued_by: Optional[int] = Field(default=None, foreign_key="users.id")
    source_type: Optional[str] = Field(default=None, max_length=50, description="course, path, manual, event")
    source_id: Optional[int] = Field(default=None)

    # User settings
    accepted: bool = Field(default=True)
    visibility: str = Field(default=BadgeVisibility.PUBLIC)
    shared_to_json: Optional[str] = Field(default=None, description="Platforms shared to (LinkedIn, etc)")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    template: Optional[BadgeTemplate] = Relationship(back_populates="issued_badges")
    endorsements: List["BadgeEndorsement"] = Relationship(back_populates="issued_badge")


class BadgeEndorsement(SQLModel, table=True):
    """Endorsement of a badge (template or issued)."""

    __tablename__ = "badge_endorsements"

    id: Optional[int] = Field(default=None, primary_key=True)
    badge_template_id: Optional[int] = Field(default=None, foreign_key="badge_templates.id")
    issued_badge_id: Optional[int] = Field(default=None, foreign_key="badge_issued.id")

    # Endorser info
    issuer_name: str = Field(max_length=255)
    issuer_url: Optional[str] = Field(default=None, max_length=500)
    issuer_email: Optional[str] = Field(default=None, max_length=255)

    # Claim
    claim: str

    # Timestamps
    issued_on: datetime = Field(default_factory=utc_now)
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    badge_template: Optional[BadgeTemplate] = Relationship(back_populates="endorsements")
    issued_badge: Optional[BadgeIssued] = Relationship(back_populates="endorsements")
