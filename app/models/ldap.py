"""
LDAP / Active Directory Integration models.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class LDAPSyncStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class LDAPConfig(SQLModel, table=True):
    """LDAP/AD server configuration."""

    __tablename__ = "ldap_configs"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name: str = Field(max_length=255)
    description: Optional[str] = Field(default=None)

    # Connection
    server_url: str = Field(max_length=500)
    server_port: int = Field(default=389)
    use_ssl: bool = Field(default=False)
    use_tls: bool = Field(default=True)

    # Bind credentials (encrypted)
    bind_dn_encrypted: str
    bind_password_encrypted: str

    # Search settings
    base_dn: str = Field(max_length=500)
    user_search_base: Optional[str] = Field(default=None, max_length=500)
    user_filter: str = Field(default="(objectClass=user)", max_length=500)
    user_id_attribute: str = Field(default="sAMAccountName", max_length=100)

    # Group settings
    group_search_base: Optional[str] = Field(default=None, max_length=500)
    group_filter: Optional[str] = Field(default=None, max_length=500)
    group_member_attribute: str = Field(default="member", max_length=100)

    # Field mapping
    field_mapping_json: Optional[str] = Field(default=None, description="JSON mapping of LDAP fields to user fields")
    role_mapping_json: Optional[str] = Field(default=None, description="JSON mapping of LDAP groups to roles")
    store_mapping_json: Optional[str] = Field(default=None, description="JSON mapping of LDAP attributes to stores")

    # Sync settings
    sync_interval_minutes: int = Field(default=60)
    sync_on_login: bool = Field(default=True)
    create_users: bool = Field(default=True)
    update_users: bool = Field(default=True)
    deactivate_missing: bool = Field(default=False)

    # Status
    enabled: bool = Field(default=False)
    last_sync_at: Optional[datetime] = Field(default=None)
    last_sync_status: Optional[str] = Field(default=None)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    user_mappings: List["LDAPUserMapping"] = Relationship(back_populates="config")
    sync_logs: List["LDAPSyncLog"] = Relationship(back_populates="config")


class LDAPUserMapping(SQLModel, table=True):
    """Mapping between LDAP users and internal users."""

    __tablename__ = "ldap_user_mappings"

    id: Optional[int] = Field(default=None, primary_key=True)
    config_id: int = Field(foreign_key="ldap_configs.id")
    user_id: int = Field(foreign_key="users.id", index=True)

    # LDAP info
    ldap_dn: str = Field(max_length=500)
    ldap_uid: str = Field(max_length=255)
    ldap_groups_json: Optional[str] = Field(default=None)

    # Sync tracking
    last_synced_at: Optional[datetime] = Field(default=None)
    last_login_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    config: Optional[LDAPConfig] = Relationship(back_populates="user_mappings")


class LDAPSyncLog(SQLModel, table=True):
    """LDAP sync operation log."""

    __tablename__ = "ldap_sync_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    config_id: int = Field(foreign_key="ldap_configs.id")

    # Timing
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)

    # Status
    status: str

    # Statistics
    users_found: int = Field(default=0)
    users_created: int = Field(default=0)
    users_updated: int = Field(default=0)
    users_deactivated: int = Field(default=0)
    users_failed: int = Field(default=0)
    groups_synced: int = Field(default=0)

    # Errors
    errors_json: Optional[str] = Field(default=None)

    # Audit
    triggered_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Relationships
    config: Optional[LDAPConfig] = Relationship(back_populates="sync_logs")


"""
Example field_mapping_json:
{
    "full_name": "displayName",
    "email": "mail",
    "phone": "telephoneNumber",
    "employee_code": "employeeID",
    "department": "department",
    "title": "title"
}

Example role_mapping_json:
{
    "CN=Admins,OU=Groups,DC=company,DC=com": "sys_admin",
    "CN=Store Managers,OU=Groups,DC=company,DC=com": "store_admin",
    "CN=Employees,OU=Groups,DC=company,DC=com": "learner"
}

Example store_mapping_json:
{
    "attribute": "department",
    "mappings": {
        "Store-001": 1,
        "Store-002": 2
    }
}
"""
