"""
Offline Sync - mobile offline support with delta updates.
"""

from datetime import datetime
from typing import Optional, List
from enum import Enum
from sqlmodel import SQLModel, Field

from app.utils.datetime_utils import utc_now


class SyncEntityType(str, Enum):
    """Types of entities that can be synced."""
    COURSE = "course"
    MODULE = "module"
    LESSON = "lesson"
    QUIZ = "quiz"
    QUESTION = "question"
    FLASHCARD = "flashcard"
    NOTIFICATION = "notification"
    PROGRESS = "progress"
    USER_SETTINGS = "user_settings"


class SyncActionType(str, Enum):
    """Types of sync actions."""
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class ConflictResolution(str, Enum):
    """How to resolve sync conflicts."""
    SERVER_WINS = "server_wins"
    CLIENT_WINS = "client_wins"
    LATEST_WINS = "latest_wins"
    MERGE = "merge"


class SyncCheckpoint(SQLModel, table=True):
    """User's sync checkpoint for delta updates."""
    __tablename__ = "sync_checkpoints"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    device_id: str = Field(max_length=255, index=True)

    # Checkpoint info
    entity_type: SyncEntityType
    last_sync_at: datetime
    last_sync_version: int = Field(default=0)  # Incremental version number

    # Device info
    device_name: Optional[str] = None
    app_version: Optional[str] = None
    platform: Optional[str] = None  # ios, android

    # Sync stats
    total_syncs: int = Field(default=0)
    last_sync_items: int = Field(default=0)
    last_sync_duration_ms: int = Field(default=0)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class OfflineAction(SQLModel, table=True):
    """Actions performed offline, pending sync."""
    __tablename__ = "offline_actions"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    device_id: str = Field(max_length=255, index=True)

    # Action details
    action_type: SyncActionType
    entity_type: SyncEntityType
    entity_id: Optional[int] = None  # Server ID (null for creates)
    local_id: Optional[str] = None   # Client-side temp ID

    # Action data
    action_data_json: str  # The actual change data
    client_timestamp: datetime  # When action happened on client

    # Sync status
    synced: bool = Field(default=False)
    synced_at: Optional[datetime] = None
    sync_error: Optional[str] = None
    retry_count: int = Field(default=0)

    # Conflict handling
    has_conflict: bool = Field(default=False)
    conflict_resolved: bool = Field(default=False)
    conflict_resolution: Optional[ConflictResolution] = None
    server_version_json: Optional[str] = None  # Server state at conflict

    created_at: datetime = Field(default_factory=utc_now)


class EntityVersion(SQLModel, table=True):
    """Version tracking for entities to enable delta sync."""
    __tablename__ = "entity_versions"

    id: Optional[int] = Field(default=None, primary_key=True)

    entity_type: SyncEntityType
    entity_id: int
    version: int = Field(default=1)

    # Change info
    last_modified_at: datetime = Field(default_factory=utc_now)
    last_modified_by: Optional[int] = Field(default=None, foreign_key="users.id")
    change_type: str = Field(default="update")  # create, update, delete

    # For efficient queries
    is_deleted: bool = Field(default=False)

    class Config:
        # Unique constraint on entity_type + entity_id
        pass


class OfflineContent(SQLModel, table=True):
    """Content marked for offline availability."""
    __tablename__ = "offline_content"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    device_id: str = Field(max_length=255, index=True)

    # Content reference
    entity_type: SyncEntityType
    entity_id: int

    # Download status
    is_downloaded: bool = Field(default=False)
    download_size_bytes: Optional[int] = None
    downloaded_at: Optional[datetime] = None
    last_accessed_at: Optional[datetime] = None

    # Cache management
    expires_at: Optional[datetime] = None
    priority: int = Field(default=0)  # Higher = keep longer

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class SyncConflict(SQLModel, table=True):
    """Record of sync conflicts for review."""
    __tablename__ = "sync_conflicts"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    offline_action_id: int = Field(foreign_key="offline_actions.id")

    entity_type: SyncEntityType
    entity_id: int

    # Conflict details
    client_data_json: str
    server_data_json: str
    client_timestamp: datetime
    server_timestamp: datetime

    # Resolution
    resolved: bool = Field(default=False)
    resolution: Optional[ConflictResolution] = None
    resolved_data_json: Optional[str] = None
    resolved_at: Optional[datetime] = None
    resolved_by: Optional[str] = None  # 'auto' or user_id

    created_at: datetime = Field(default_factory=utc_now)


class DeviceRegistration(SQLModel, table=True):
    """Registered devices for sync."""
    __tablename__ = "device_registrations"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    device_id: str = Field(max_length=255, unique=True)

    # Device info
    device_name: Optional[str] = None
    device_model: Optional[str] = None
    os_name: Optional[str] = None
    os_version: Optional[str] = None
    app_version: Optional[str] = None

    # Status
    is_active: bool = Field(default=True)
    last_active_at: datetime = Field(default_factory=utc_now)

    # Storage
    storage_used_bytes: int = Field(default=0)
    storage_limit_bytes: int = Field(default=500_000_000)  # 500MB default

    # Push token (for sync notifications)
    push_token: Optional[str] = None
    push_token_updated_at: Optional[datetime] = None

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
