"""
1C Integration models.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class Integration1CAuthType(str, Enum):
    BASIC = "basic"
    API_KEY = "api_key"
    OAUTH = "oauth"


class SyncDirection(str, Enum):
    IMPORT = "import"
    EXPORT = "export"
    BIDIRECTIONAL = "bidirectional"


class SyncStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"


class EntityType(str, Enum):
    USER = "user"
    STORE = "store"
    DEPARTMENT = "department"
    POSITION = "position"
    ROLE = "role"


class Integration1CConfig(SQLModel, table=True):
    """1C Integration configuration."""

    __tablename__ = "integration_1c_configs"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name: str = Field(max_length=255)
    description: Optional[str] = Field(default=None)

    # Connection
    endpoint_url: str = Field(max_length=500)
    auth_type: str = Field(default=Integration1CAuthType.BASIC)
    api_key_encrypted: Optional[str] = Field(default=None)
    username_encrypted: Optional[str] = Field(default=None)
    password_encrypted: Optional[str] = Field(default=None)

    # Sync settings
    sync_users: bool = Field(default=True)
    sync_stores: bool = Field(default=True)
    sync_departments: bool = Field(default=False)
    sync_positions: bool = Field(default=False)
    sync_interval_minutes: int = Field(default=60)

    # Field mapping
    field_mapping_json: Optional[str] = Field(default=None, description="JSON mapping of 1C fields to internal fields")
    filter_rules_json: Optional[str] = Field(default=None, description="Filter rules for what to sync")

    # Status
    enabled: bool = Field(default=False)
    last_sync_at: Optional[datetime] = Field(default=None)
    last_sync_status: Optional[str] = Field(default=None)
    last_sync_message: Optional[str] = Field(default=None)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    mappings: List["Integration1CMapping"] = Relationship(back_populates="config")
    sync_logs: List["Integration1CSyncLog"] = Relationship(back_populates="config")


class Integration1CMapping(SQLModel, table=True):
    """Mapping between 1C entities and internal entities."""

    __tablename__ = "integration_1c_mappings"

    id: Optional[int] = Field(default=None, primary_key=True)
    config_id: int = Field(foreign_key="integration_1c_configs.id")

    entity_type: str = Field(max_length=50)
    external_id: str = Field(max_length=255, index=True)
    internal_id: int

    # Cached external data
    external_data_json: Optional[str] = Field(default=None)

    # Sync status
    last_synced_at: Optional[datetime] = Field(default=None)
    sync_status: str = Field(default="synced")

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    config: Optional[Integration1CConfig] = Relationship(back_populates="mappings")


class Integration1CSyncLog(SQLModel, table=True):
    """Sync operation log."""

    __tablename__ = "integration_1c_sync_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    config_id: int = Field(foreign_key="integration_1c_configs.id", index=True)

    direction: str = Field(max_length=10)
    entity_type: Optional[str] = Field(default=None, max_length=50)

    # Timing
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)

    # Status
    status: str

    # Statistics
    records_processed: int = Field(default=0)
    records_created: int = Field(default=0)
    records_updated: int = Field(default=0)
    records_failed: int = Field(default=0)

    # Details
    errors_json: Optional[str] = Field(default=None)
    details_json: Optional[str] = Field(default=None)

    # Audit
    triggered_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Relationships
    config: Optional[Integration1CConfig] = Relationship(back_populates="sync_logs")
