"""
Offline Sync endpoints - mobile offline synchronization.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.offline_sync import SyncEntityType, ConflictResolution
from app.services.offline_sync_service import OfflineSyncService
from app.schemas.offline_sync import (
    DeviceRegister, DeviceResponse, PushTokenUpdate,
    CheckpointResponse,
    DeltaSyncRequest, DeltaSyncResponse,
    OfflineActionsSubmit, OfflineActionsResponse,
    ConflictResponse, ConflictResolve, ConflictResolveResponse,
    MarkOfflineRequest, MarkDownloadedRequest, OfflineContentResponse,
    OfflineContentListResponse, RemoveOfflineRequest,
    SyncStatusResponse, SyncAdminStatsResponse
)
from app.schemas.common import MessageResponse

router = APIRouter()


def get_service(session: AsyncSession = Depends(get_session)) -> OfflineSyncService:
    return OfflineSyncService(session)


# ============ Device Registration ============

@router.post("/devices/register", response_model=DeviceResponse)
async def register_device(
    data: DeviceRegister,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Register device for offline sync."""
    device = await service.register_device(
        user_id=current_user.id,
        **data.model_dump()
    )
    return DeviceResponse.model_validate(device)


@router.get("/devices/me", response_model=List[DeviceResponse])
async def get_my_devices(
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get my registered devices."""
    devices = await service.get_user_devices(current_user.id)
    return [DeviceResponse.model_validate(d) for d in devices]


@router.delete("/devices/{device_id}", response_model=MessageResponse)
async def deactivate_device(
    device_id: str,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Deactivate a device."""
    success = await service.deactivate_device(current_user.id, device_id)
    if not success:
        raise HTTPException(status_code=404, detail="Устройство не найдено")
    return MessageResponse(message="Устройство деактивировано")


@router.patch("/devices/{device_id}/push-token", response_model=DeviceResponse)
async def update_push_token(
    device_id: str,
    data: PushTokenUpdate,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Update push token for device."""
    device = await service.update_push_token(device_id, data.push_token)
    if not device:
        raise HTTPException(status_code=404, detail="Устройство не найдено")
    return DeviceResponse.model_validate(device)


# ============ Delta Sync ============

@router.post("/delta", response_model=DeltaSyncResponse)
async def get_delta_updates(
    data: DeltaSyncRequest,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get delta updates since last sync."""
    result = await service.get_delta_updates(
        user_id=current_user.id,
        device_id=data.device_id,
        entity_type=data.entity_type,
        since_version=data.since_version
    )
    return DeltaSyncResponse(**result)


@router.get("/checkpoints/{device_id}", response_model=List[CheckpointResponse])
async def get_checkpoints(
    device_id: str,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get all sync checkpoints for device."""
    checkpoints = []
    for entity_type in SyncEntityType:
        checkpoint = await service.get_checkpoint(
            current_user.id, device_id, entity_type
        )
        if checkpoint:
            checkpoints.append(CheckpointResponse.model_validate(checkpoint))
    return checkpoints


# ============ Offline Actions ============

@router.post("/actions/submit", response_model=OfflineActionsResponse)
async def submit_offline_actions(
    data: OfflineActionsSubmit,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Submit actions performed while offline."""
    result = await service.submit_offline_actions(
        user_id=current_user.id,
        device_id=data.device_id,
        actions=[a.model_dump() for a in data.actions]
    )
    return OfflineActionsResponse(**result)


# ============ Conflict Resolution ============

@router.get("/conflicts", response_model=List[ConflictResponse])
async def get_conflicts(
    resolved: Optional[bool] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get sync conflicts."""
    conflicts = await service.get_conflicts(
        user_id=current_user.id,
        resolved=resolved,
        skip=skip,
        limit=limit
    )
    return [ConflictResponse.model_validate(c) for c in conflicts]


@router.post("/conflicts/{conflict_id}/resolve", response_model=ConflictResolveResponse)
async def resolve_conflict(
    conflict_id: int,
    data: ConflictResolve,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Resolve a sync conflict."""
    conflict = await service.resolve_conflict(
        conflict_id=conflict_id,
        resolution=data.resolution,
        resolved_data=data.resolved_data,
        resolved_by=str(current_user.id)
    )
    if not conflict:
        raise HTTPException(status_code=404, detail="Конфликт не найден")

    return ConflictResolveResponse(
        conflict_id=conflict_id,
        resolution=data.resolution,
        resolved_at=conflict.resolved_at
    )


# ============ Offline Content ============

@router.post("/content/mark-offline", response_model=OfflineContentResponse)
async def mark_for_offline(
    data: MarkOfflineRequest,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Mark content for offline availability."""
    content = await service.mark_for_offline(
        user_id=current_user.id,
        device_id=data.device_id,
        entity_type=data.entity_type,
        entity_id=data.entity_id,
        priority=data.priority
    )
    return OfflineContentResponse.model_validate(content)


@router.post("/content/mark-downloaded", response_model=OfflineContentResponse)
async def mark_downloaded(
    data: MarkDownloadedRequest,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Mark content as downloaded."""
    content = await service.mark_downloaded(
        user_id=current_user.id,
        device_id=data.device_id,
        entity_type=data.entity_type,
        entity_id=data.entity_id,
        size_bytes=data.size_bytes
    )
    if not content:
        raise HTTPException(status_code=404, detail="Контент не найден")
    return OfflineContentResponse.model_validate(content)


@router.get("/content/{device_id}", response_model=OfflineContentListResponse)
async def get_offline_content(
    device_id: str,
    downloaded_only: bool = False,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get offline content for device."""
    items = await service.get_offline_content(
        user_id=current_user.id,
        device_id=device_id,
        downloaded_only=downloaded_only
    )
    total_size = sum(
        (item.download_size_bytes or 0)
        for item in items
        if item.is_downloaded
    )
    return OfflineContentListResponse(
        items=[OfflineContentResponse.model_validate(i) for i in items],
        total_size_bytes=total_size
    )


@router.delete("/content/remove", response_model=MessageResponse)
async def remove_offline_content(
    data: RemoveOfflineRequest,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Remove content from offline storage."""
    success = await service.remove_offline_content(
        user_id=current_user.id,
        device_id=data.device_id,
        entity_type=data.entity_type,
        entity_id=data.entity_id
    )
    if not success:
        raise HTTPException(status_code=404, detail="Контент не найден")
    return MessageResponse(message="Контент удалён из офлайн хранилища")


# ============ Sync Status ============

@router.get("/status/{device_id}", response_model=SyncStatusResponse)
async def get_sync_status(
    device_id: str,
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get sync status for device."""
    status = await service.get_sync_status(
        user_id=current_user.id,
        device_id=device_id
    )
    return SyncStatusResponse(**status)


# ============ Admin Stats ============

@router.get("/admin/stats", response_model=SyncAdminStatsResponse)
async def get_admin_stats(
    service: OfflineSyncService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Get sync statistics (admin)."""
    stats = await service.get_admin_stats()
    return SyncAdminStatsResponse(**stats)
