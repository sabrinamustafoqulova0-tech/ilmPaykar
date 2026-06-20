"""
Offline Sync Schemas - mobile offline synchronization DTOs.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

from app.models.offline_sync import SyncEntityType, SyncActionType, ConflictResolution


# ============ Device Registration ============

class DeviceRegister(BaseModel):
    """Register device for sync."""
    device_id: str = Field(..., max_length=255)
    device_name: Optional[str] = None
    device_model: Optional[str] = None
    os_name: Optional[str] = None
    os_version: Optional[str] = None
    app_version: Optional[str] = None
    push_token: Optional[str] = None


class DeviceResponse(BaseModel):
    """Device registration response."""
    id: int
    user_id: int
    device_id: str
    device_name: Optional[str] = None
    device_model: Optional[str] = None
    os_name: Optional[str] = None
    os_version: Optional[str] = None
    app_version: Optional[str] = None
    is_active: bool
    last_active_at: datetime
    storage_used_bytes: int
    storage_limit_bytes: int
    created_at: datetime

    class Config:
        from_attributes = True


class PushTokenUpdate(BaseModel):
    """Update push token."""
    push_token: str


# ============ Sync Checkpoint ============

class CheckpointResponse(BaseModel):
    """Sync checkpoint response."""
    entity_type: SyncEntityType
    last_sync_at: Optional[datetime] = None
    last_sync_version: int
    total_syncs: int

    class Config:
        from_attributes = True


# ============ Delta Sync ============

class DeltaSyncRequest(BaseModel):
    """Request delta updates."""
    device_id: str
    entity_type: SyncEntityType
    since_version: int = 0


class DeltaSyncResponse(BaseModel):
    """Delta sync response."""
    has_more: bool
    latest_version: int
    created: List[Dict[str, Any]]
    updated: List[Dict[str, Any]]
    deleted: List[int]


# ============ Offline Actions ============

class OfflineActionItem(BaseModel):
    """Single offline action."""
    action_type: SyncActionType
    entity_type: SyncEntityType
    entity_id: Optional[int] = None
    local_id: Optional[str] = None
    client_timestamp: str
    data: Dict[str, Any] = {}


class OfflineActionsSubmit(BaseModel):
    """Submit offline actions."""
    device_id: str
    actions: List[OfflineActionItem]


class OfflineActionsResponse(BaseModel):
    """Offline actions result."""
    processed: int
    conflicts: int
    errors: List[Dict[str, Any]]


# ============ Conflict Resolution ============

class ConflictResponse(BaseModel):
    """Sync conflict."""
    id: int
    entity_type: SyncEntityType
    entity_id: int
    client_data_json: str
    server_data_json: str
    client_timestamp: datetime
    server_timestamp: datetime
    resolved: bool
    resolution: Optional[ConflictResolution] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ConflictResolve(BaseModel):
    """Resolve conflict."""
    resolution: ConflictResolution
    resolved_data: Optional[Dict[str, Any]] = None


class ConflictResolveResponse(BaseModel):
    """Conflict resolution result."""
    conflict_id: int
    resolution: ConflictResolution
    resolved_at: datetime


# ============ Offline Content ============

class MarkOfflineRequest(BaseModel):
    """Mark content for offline."""
    device_id: str
    entity_type: SyncEntityType
    entity_id: int
    priority: int = 0


class MarkDownloadedRequest(BaseModel):
    """Mark content as downloaded."""
    device_id: str
    entity_type: SyncEntityType
    entity_id: int
    size_bytes: int


class OfflineContentResponse(BaseModel):
    """Offline content item."""
    id: int
    entity_type: SyncEntityType
    entity_id: int
    is_downloaded: bool
    download_size_bytes: Optional[int] = None
    downloaded_at: Optional[datetime] = None
    last_accessed_at: Optional[datetime] = None
    priority: int
    created_at: datetime

    class Config:
        from_attributes = True


class OfflineContentListResponse(BaseModel):
    """List of offline content."""
    items: List[OfflineContentResponse]
    total_size_bytes: int


class RemoveOfflineRequest(BaseModel):
    """Remove offline content."""
    device_id: str
    entity_type: SyncEntityType
    entity_id: int


# ============ Sync Status ============

class SyncStatusResponse(BaseModel):
    """Sync status for device."""
    checkpoints: Dict[str, Dict[str, Any]]
    pending_actions: int
    unresolved_conflicts: int
    offline_content_count: int
    offline_content_size_bytes: int


# ============ Admin Stats ============

class SyncAdminStatsResponse(BaseModel):
    """Admin sync statistics."""
    active_devices_30d: int
    syncs_today: int
    pending_conflicts: int
    total_offline_content_bytes: int
