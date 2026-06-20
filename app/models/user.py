"""
User model - represents employees.
"""

from datetime import datetime, timezone
from typing import Optional, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from sqlalchemy import Column, String
from enum import Enum


def _utc_now():
    """UTC now factory for SQLModel default (naive, matching TIMESTAMP WITHOUT TIME ZONE columns)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)

if TYPE_CHECKING:
    from app.models.store import Store
    from app.models.role import Role


class UserStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    BLOCKED = "blocked"


class LanguagePreference(str, Enum):
    RU = "ru"
    TJ = "tj"


# Valid system roles for authorization
VALID_SYSTEM_ROLES = {
    # Administrative roles
    "sys_admin",    # Full system access
    "ld_admin",     # Learning & Development admin
    "hr_admin",     # HR functions admin
    "store_admin",  # Store-level admin
    "director",     # Director with analytics access
    # Employee roles
    "learner",      # Regular employee/learner
    "cashier",      # Cashier
    "seller",       # Seller
    "senior_seller", # Senior seller
}


class User(SQLModel, table=True):
    """User/Employee entity."""

    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Employee identification
    employee_code: Optional[str] = Field(default=None, max_length=50, unique=True, index=True)
    phone: str = Field(max_length=20, unique=True, index=True)

    # Personal info
    full_name: str = Field(max_length=255)
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    middle_name: Optional[str] = Field(default=None, max_length=100)

    # Organization
    store_id: Optional[int] = Field(default=None, foreign_key="stores.id", index=True)
    role_id: Optional[int] = Field(default=None, foreign_key="roles.id", index=True)
    position: Optional[str] = Field(default=None, max_length=255)
    department: Optional[str] = Field(default=None, max_length=255)

    # System role (for permissions)
    system_role: str = Field(default="learner", max_length=50)

    # Settings
    language_pref: str = Field(sa_column=Column(String(10), nullable=False, server_default='ru'))

    # Status
    status: str = Field(sa_column=Column(String(20), nullable=False, server_default='active'))
    is_active: bool = Field(default=True)

    # Auth
    last_login: Optional[datetime] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)

    # Relationships
    store: Optional["Store"] = Relationship(back_populates="users")
    role: Optional["Role"] = Relationship(back_populates="users")

    def get_display_name(self) -> str:
        """Get display name for user."""
        return self.full_name or f"{self.first_name or ''} {self.last_name or ''}".strip()


class UserProfile(SQLModel, table=True):
    """Extended user profile information."""

    __tablename__ = "user_profiles"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)

    # Additional info
    birth_date: Optional[datetime] = Field(default=None)
    hire_date: Optional[datetime] = Field(default=None)
    avatar_url: Optional[str] = Field(default=None, max_length=500)
    bio_ru: Optional[str] = Field(default=None)
    bio_tj: Optional[str] = Field(default=None)

    # Contacts
    email: Optional[str] = Field(default=None, max_length=255)
    telegram: Optional[str] = Field(default=None, max_length=100)

    # Metadata
    extra_data: Optional[str] = Field(default=None, description="JSON for additional data")

    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)
