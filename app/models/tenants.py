"""
Multi-tenancy models.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum
import secrets

if TYPE_CHECKING:
    from app.models.user import User


class TenantStatus(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    TRIAL = "trial"
    CANCELLED = "cancelled"


class TenantAdminRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    BILLING = "billing"


class Tenant(SQLModel, table=True):
    """Tenant/organization in multi-tenant setup."""

    __tablename__ = "tenants"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name: str = Field(max_length=255)
    slug: str = Field(max_length=100, unique=True)
    subdomain: Optional[str] = Field(default=None, max_length=100, unique=True)
    custom_domain: Optional[str] = Field(default=None, max_length=255, unique=True)
    description: Optional[str] = Field(default=None)

    # Branding
    logo_url: Optional[str] = Field(default=None, max_length=500)
    favicon_url: Optional[str] = Field(default=None, max_length=500)
    primary_color: Optional[str] = Field(default=None, max_length=20)
    secondary_color: Optional[str] = Field(default=None, max_length=20)
    theme_json: Optional[str] = Field(default=None)

    # Settings
    settings_json: Optional[str] = Field(default=None)
    features_json: Optional[str] = Field(default=None, description="Enabled features")
    limits_json: Optional[str] = Field(default=None, description="Usage limits")

    # Contact
    contact_email: Optional[str] = Field(default=None, max_length=255)
    contact_phone: Optional[str] = Field(default=None, max_length=50)

    # Localization
    timezone: str = Field(default="Asia/Dushanbe", max_length=50)
    default_language: str = Field(default="ru", max_length=5)

    # Status
    status: str = Field(default=TenantStatus.ACTIVE)

    # Subscription
    trial_ends_at: Optional[datetime] = Field(default=None)
    subscription_plan: Optional[str] = Field(default=None, max_length=50)
    subscription_ends_at: Optional[datetime] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    admins: List["TenantAdmin"] = Relationship(back_populates="tenant")
    api_keys: List["TenantAPIKey"] = Relationship(back_populates="tenant")


class TenantAdmin(SQLModel, table=True):
    """Tenant administrator."""

    __tablename__ = "tenant_admins"

    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id")
    user_id: int = Field(foreign_key="users.id")

    role: str = Field(default=TenantAdminRole.ADMIN, max_length=50)
    permissions_json: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    tenant: Optional[Tenant] = Relationship(back_populates="admins")


class TenantAPIKey(SQLModel, table=True):
    """API key for tenant."""

    __tablename__ = "tenant_api_keys"

    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id")

    name: str = Field(max_length=255)
    key_prefix: str = Field(max_length=20, index=True)
    key_hash: str = Field(max_length=255)

    scopes_json: Optional[str] = Field(default=None)
    rate_limit: Optional[int] = Field(default=None)

    expires_at: Optional[datetime] = Field(default=None)
    last_used_at: Optional[datetime] = Field(default=None)
    is_active: bool = Field(default=True)

    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    tenant: Optional[Tenant] = Relationship(back_populates="api_keys")

    @staticmethod
    def generate_key() -> tuple[str, str]:
        """Generate API key and return (full_key, prefix)."""
        key = secrets.token_urlsafe(32)
        prefix = key[:8]
        return key, prefix


"""
Example settings_json:
{
    "allow_self_registration": false,
    "require_email_verification": true,
    "default_role": "learner",
    "session_timeout_minutes": 60
}

Example features_json:
{
    "gamification": true,
    "ai_assistant": true,
    "social": true,
    "badges": true,
    "xapi": false
}

Example limits_json:
{
    "max_users": 500,
    "max_courses": 100,
    "max_storage_gb": 50,
    "api_requests_per_day": 10000
}
"""
