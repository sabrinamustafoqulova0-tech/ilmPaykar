"""
Offline Sync Service - mobile offline support with delta updates.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, and_, or_

from app.models.offline_sync import (
    SyncCheckpoint, OfflineAction, EntityVersion, OfflineContent,
    SyncConflict, DeviceRegistration,
    SyncEntityType, SyncActionType, ConflictResolution
)
from app.models.user import User
from app.models.course import Course, CourseModule
from app.models.learning_path import Enrollment
from app.models.quiz import Quiz, Question
from app.models.microlearning import FlashcardDeck, Flashcard
from app.models.notifications import Notification
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)

# Maximum entities per sync batch
MAX_SYNC_BATCH = 100


class OfflineSyncService:
    """Service for mobile offline synchronization."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Device Registration ============

    async def register_device(
        self,
        user_id: int,
        device_id: str,
        device_name: Optional[str] = None,
        device_model: Optional[str] = None,
        os_name: Optional[str] = None,
        os_version: Optional[str] = None,
        app_version: Optional[str] = None,
        push_token: Optional[str] = None
    ) -> DeviceRegistration:
        """Register a device for sync."""
        # Check if already registered
        result = await self.session.execute(
            select(DeviceRegistration)
            .where(DeviceRegistration.device_id == device_id)
        )
        device = result.scalar_one_or_none()

        now = utc_now()

        if device:
            # Update existing
            device.user_id = user_id
            device.device_name = device_name
            device.device_model = device_model
            device.os_name = os_name
            device.os_version = os_version
            device.app_version = app_version
            device.last_active_at = now
            device.is_active = True
            device.updated_at = now

            if push_token:
                device.push_token = push_token
                device.push_token_updated_at = now
        else:
            # Create new
            device = DeviceRegistration(
                user_id=user_id,
                device_id=device_id,
                device_name=device_name,
                device_model=device_model,
                os_name=os_name,
                os_version=os_version,
                app_version=app_version,
                push_token=push_token,
                push_token_updated_at=now if push_token else None
            )
            self.session.add(device)

        await self.session.commit()
        await self.session.refresh(device)
        return device

    async def get_user_devices(self, user_id: int) -> List[DeviceRegistration]:
        """Get all registered devices for user."""
        result = await self.session.execute(
            select(DeviceRegistration)
            .where(
                DeviceRegistration.user_id == user_id,
                DeviceRegistration.is_active == True
            )
            .order_by(DeviceRegistration.last_active_at.desc())
        )
        return list(result.scalars().all())

    async def deactivate_device(
        self,
        user_id: int,
        device_id: str
    ) -> bool:
        """Deactivate a device."""
        result = await self.session.execute(
            select(DeviceRegistration)
            .where(
                DeviceRegistration.user_id == user_id,
                DeviceRegistration.device_id == device_id
            )
        )
        device = result.scalar_one_or_none()
        if not device:
            return False

        device.is_active = False
        device.updated_at = utc_now()
        await self.session.commit()
        return True

    async def update_push_token(
        self,
        device_id: str,
        push_token: str
    ) -> Optional[DeviceRegistration]:
        """Update push token for device."""
        result = await self.session.execute(
            select(DeviceRegistration)
            .where(DeviceRegistration.device_id == device_id)
        )
        device = result.scalar_one_or_none()
        if not device:
            return None

        device.push_token = push_token
        device.push_token_updated_at = utc_now()
        device.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(device)
        return device

    # ============ Sync Checkpoints ============

    async def get_checkpoint(
        self,
        user_id: int,
        device_id: str,
        entity_type: SyncEntityType
    ) -> Optional[SyncCheckpoint]:
        """Get sync checkpoint for entity type."""
        result = await self.session.execute(
            select(SyncCheckpoint)
            .where(
                SyncCheckpoint.user_id == user_id,
                SyncCheckpoint.device_id == device_id,
                SyncCheckpoint.entity_type == entity_type
            )
        )
        return result.scalar_one_or_none()

    async def update_checkpoint(
        self,
        user_id: int,
        device_id: str,
        entity_type: SyncEntityType,
        last_sync_version: int,
        items_synced: int,
        duration_ms: int
    ) -> SyncCheckpoint:
        """Update sync checkpoint after successful sync."""
        checkpoint = await self.get_checkpoint(user_id, device_id, entity_type)

        now = utc_now()

        if checkpoint:
            checkpoint.last_sync_at = now
            checkpoint.last_sync_version = last_sync_version
            checkpoint.total_syncs += 1
            checkpoint.last_sync_items = items_synced
            checkpoint.last_sync_duration_ms = duration_ms
            checkpoint.updated_at = now
        else:
            checkpoint = SyncCheckpoint(
                user_id=user_id,
                device_id=device_id,
                entity_type=entity_type,
                last_sync_at=now,
                last_sync_version=last_sync_version,
                total_syncs=1,
                last_sync_items=items_synced,
                last_sync_duration_ms=duration_ms
            )
            self.session.add(checkpoint)

        await self.session.commit()
        await self.session.refresh(checkpoint)
        return checkpoint

    # ============ Delta Sync ============

    async def get_delta_updates(
        self,
        user_id: int,
        device_id: str,
        entity_type: SyncEntityType,
        since_version: int = 0
    ) -> Dict:
        """Get changes since last sync (delta updates)."""
        start_time = utc_now()

        # Get entity versions changed since last sync
        versions = await self.session.execute(
            select(EntityVersion)
            .where(
                EntityVersion.entity_type == entity_type,
                EntityVersion.version > since_version
            )
            .order_by(EntityVersion.version)
            .limit(MAX_SYNC_BATCH)
        )
        changed_versions = list(versions.scalars().all())

        if not changed_versions:
            return {
                "has_more": False,
                "latest_version": since_version,
                "created": [],
                "updated": [],
                "deleted": []
            }

        # Categorize changes
        created = []
        updated = []
        deleted = []

        entity_ids = [v.entity_id for v in changed_versions]
        entity_data = await self._fetch_entities(entity_type, entity_ids, user_id)

        for version in changed_versions:
            if version.is_deleted:
                deleted.append(version.entity_id)
            elif version.change_type == "create":
                if version.entity_id in entity_data:
                    created.append(entity_data[version.entity_id])
            else:
                if version.entity_id in entity_data:
                    updated.append(entity_data[version.entity_id])

        latest_version = max(v.version for v in changed_versions)

        # Check if there are more changes
        more_check = await self.session.execute(
            select(func.count(EntityVersion.id))
            .where(
                EntityVersion.entity_type == entity_type,
                EntityVersion.version > latest_version
            )
        )
        has_more = (more_check.scalar() or 0) > 0

        # Update checkpoint
        duration_ms = int((utc_now() - start_time).total_seconds() * 1000)
        await self.update_checkpoint(
            user_id, device_id, entity_type,
            latest_version, len(changed_versions), duration_ms
        )

        return {
            "has_more": has_more,
            "latest_version": latest_version,
            "created": created,
            "updated": updated,
            "deleted": deleted
        }

    async def _fetch_entities(
        self,
        entity_type: SyncEntityType,
        entity_ids: List[int],
        user_id: int
    ) -> Dict[int, Dict]:
        """Fetch entity data for sync."""
        if not entity_ids:
            return {}

        entities = {}

        if entity_type == SyncEntityType.COURSE:
            result = await self.session.execute(
                select(Course).where(Course.id.in_(entity_ids))
            )
            for course in result.scalars().all():
                entities[course.id] = {
                    "id": course.id,
                    "title_ru": course.title_ru,
                    "title_tj": course.title_tj,
                    "description_ru": course.description_ru,
                    "description_tj": course.description_tj,
                    "thumbnail_url": course.thumbnail_url,
                    "is_active": course.is_active,
                    "updated_at": course.updated_at.isoformat() if course.updated_at else None
                }

        elif entity_type == SyncEntityType.LESSON:
            result = await self.session.execute(
                select(CourseModule).where(CourseModule.id.in_(entity_ids))
            )
            for lesson in result.scalars().all():
                entities[lesson.id] = {
                    "id": lesson.id,
                    "module_id": lesson.module_id,
                    "title_ru": lesson.title_ru,
                    "title_tj": lesson.title_tj,
                    "content_ru": lesson.content_ru,
                    "content_tj": lesson.content_tj,
                    "sort_order": lesson.sort_order,
                    "updated_at": lesson.updated_at.isoformat() if lesson.updated_at else None
                }

        elif entity_type == SyncEntityType.FLASHCARD:
            result = await self.session.execute(
                select(Flashcard).where(Flashcard.id.in_(entity_ids))
            )
            for card in result.scalars().all():
                entities[card.id] = {
                    "id": card.id,
                    "deck_id": card.deck_id,
                    "front_ru": card.front_ru,
                    "front_tj": card.front_tj,
                    "back_ru": card.back_ru,
                    "back_tj": card.back_tj,
                    "updated_at": card.updated_at.isoformat() if card.updated_at else None
                }

        elif entity_type == SyncEntityType.NOTIFICATION:
            result = await self.session.execute(
                select(Notification)
                .where(
                    Notification.id.in_(entity_ids),
                    Notification.user_id == user_id
                )
            )
            for notif in result.scalars().all():
                entities[notif.id] = {
                    "id": notif.id,
                    "type": notif.notification_type.value if hasattr(notif.notification_type, 'value') else notif.notification_type,
                    "title_ru": notif.title_ru,
                    "title_tj": notif.title_tj,
                    "body_ru": notif.body_ru,
                    "body_tj": notif.body_tj,
                    "is_read": notif.is_read,
                    "created_at": notif.created_at.isoformat() if notif.created_at else None
                }

        elif entity_type == SyncEntityType.PROGRESS:
            result = await self.session.execute(
                select(Enrollment)
                .where(
                    Enrollment.id.in_(entity_ids),
                    Enrollment.user_id == user_id
                )
            )
            for enrollment in result.scalars().all():
                entities[enrollment.id] = {
                    "id": enrollment.id,
                    "course_id": enrollment.course_id,
                    "status": enrollment.status,
                    "progress": enrollment.progress,
                    "updated_at": enrollment.updated_at.isoformat() if enrollment.updated_at else None
                }

        return entities

    # ============ Offline Actions ============

    async def submit_offline_actions(
        self,
        user_id: int,
        device_id: str,
        actions: List[Dict]
    ) -> Dict:
        """Process actions performed while offline."""
        processed = 0
        conflicts = 0
        errors = []

        for action_data in actions:
            try:
                result = await self._process_offline_action(
                    user_id, device_id, action_data
                )
                if result.get("conflict"):
                    conflicts += 1
                else:
                    processed += 1
            except Exception as e:
                logger.exception(f"Error processing offline action: {e}")
                errors.append({
                    "local_id": action_data.get("local_id"),
                    "error": str(e)
                })

        return {
            "processed": processed,
            "conflicts": conflicts,
            "errors": errors
        }

    async def _process_offline_action(
        self,
        user_id: int,
        device_id: str,
        action_data: Dict
    ) -> Dict:
        """Process single offline action."""
        action_type = SyncActionType(action_data.get("action_type", "update"))
        entity_type = SyncEntityType(action_data.get("entity_type"))
        entity_id = action_data.get("entity_id")
        local_id = action_data.get("local_id")
        client_timestamp = datetime.fromisoformat(action_data.get("client_timestamp"))
        data = action_data.get("data", {})

        # Create action record
        offline_action = OfflineAction(
            user_id=user_id,
            device_id=device_id,
            action_type=action_type,
            entity_type=entity_type,
            entity_id=entity_id,
            local_id=local_id,
            action_data_json=json.dumps(data),
            client_timestamp=client_timestamp
        )
        self.session.add(offline_action)

        # Check for conflicts
        conflict = await self._check_conflict(
            entity_type, entity_id, client_timestamp
        )

        if conflict:
            offline_action.has_conflict = True
            offline_action.server_version_json = json.dumps(conflict["server_data"])

            # Create conflict record
            sync_conflict = SyncConflict(
                user_id=user_id,
                offline_action_id=offline_action.id,
                entity_type=entity_type,
                entity_id=entity_id,
                client_data_json=json.dumps(data),
                server_data_json=json.dumps(conflict["server_data"]),
                client_timestamp=client_timestamp,
                server_timestamp=conflict["server_timestamp"]
            )
            self.session.add(sync_conflict)
            await self.session.commit()

            return {"conflict": True, "conflict_id": sync_conflict.id}

        # Apply the action
        await self._apply_action(
            action_type, entity_type, entity_id, data, user_id
        )

        offline_action.synced = True
        offline_action.synced_at = utc_now()
        await self.session.commit()

        return {"conflict": False, "synced": True}

    async def _check_conflict(
        self,
        entity_type: SyncEntityType,
        entity_id: Optional[int],
        client_timestamp: datetime
    ) -> Optional[Dict]:
        """Check if there's a conflict with server version."""
        if not entity_id:
            return None  # New entity, no conflict possible

        # Get entity version
        version = await self.session.execute(
            select(EntityVersion)
            .where(
                EntityVersion.entity_type == entity_type,
                EntityVersion.entity_id == entity_id
            )
        )
        entity_version = version.scalar_one_or_none()

        if not entity_version:
            return None

        # If server was modified after client made changes
        if entity_version.last_modified_at > client_timestamp:
            server_data = await self._fetch_entities(
                entity_type, [entity_id], 0  # 0 for admin access
            )
            return {
                "server_data": server_data.get(entity_id, {}),
                "server_timestamp": entity_version.last_modified_at
            }

        return None

    async def _apply_action(
        self,
        action_type: SyncActionType,
        entity_type: SyncEntityType,
        entity_id: Optional[int],
        data: Dict,
        user_id: int
    ):
        """Apply offline action to database."""
        # Implementation depends on entity type
        # This is a simplified version
        if entity_type == SyncEntityType.PROGRESS:
            if entity_id:
                result = await self.session.execute(
                    select(Enrollment).where(Enrollment.id == entity_id)
                )
                enrollment = result.scalar_one_or_none()
                if enrollment and enrollment.user_id == user_id:
                    if "progress" in data:
                        enrollment.progress = data["progress"]
                    if "status" in data:
                        enrollment.status = data["status"]
                    enrollment.updated_at = utc_now()

        # Track entity version
        await self._update_entity_version(
            entity_type, entity_id, action_type.value, user_id
        )

    async def _update_entity_version(
        self,
        entity_type: SyncEntityType,
        entity_id: int,
        change_type: str,
        modified_by: int
    ):
        """Update entity version for delta sync."""
        result = await self.session.execute(
            select(EntityVersion)
            .where(
                EntityVersion.entity_type == entity_type,
                EntityVersion.entity_id == entity_id
            )
        )
        version = result.scalar_one_or_none()

        now = utc_now()

        if version:
            version.version += 1
            version.last_modified_at = now
            version.last_modified_by = modified_by
            version.change_type = change_type
            version.is_deleted = change_type == "delete"
        else:
            version = EntityVersion(
                entity_type=entity_type,
                entity_id=entity_id,
                version=1,
                last_modified_at=now,
                last_modified_by=modified_by,
                change_type=change_type
            )
            self.session.add(version)

    # ============ Conflict Resolution ============

    async def get_conflicts(
        self,
        user_id: int,
        resolved: Optional[bool] = None,
        skip: int = 0,
        limit: int = 50
    ) -> List[SyncConflict]:
        """Get sync conflicts for user."""
        query = select(SyncConflict).where(SyncConflict.user_id == user_id)

        if resolved is not None:
            query = query.where(SyncConflict.resolved == resolved)

        query = query.order_by(SyncConflict.created_at.desc())
        query = query.offset(skip).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def resolve_conflict(
        self,
        conflict_id: int,
        resolution: ConflictResolution,
        resolved_data: Optional[Dict] = None,
        resolved_by: str = "user"
    ) -> Optional[SyncConflict]:
        """Resolve a sync conflict."""
        result = await self.session.execute(
            select(SyncConflict).where(SyncConflict.id == conflict_id)
        )
        conflict = result.scalar_one_or_none()
        if not conflict:
            return None

        # Apply resolution
        if resolution == ConflictResolution.SERVER_WINS:
            # Keep server data (no action needed)
            pass
        elif resolution == ConflictResolution.CLIENT_WINS:
            # Apply client data
            client_data = json.loads(conflict.client_data_json)
            await self._apply_action(
                SyncActionType.UPDATE,
                conflict.entity_type,
                conflict.entity_id,
                client_data,
                conflict.user_id
            )
        elif resolution == ConflictResolution.MERGE:
            # Apply merged data
            if resolved_data:
                await self._apply_action(
                    SyncActionType.UPDATE,
                    conflict.entity_type,
                    conflict.entity_id,
                    resolved_data,
                    conflict.user_id
                )
        elif resolution == ConflictResolution.LATEST_WINS:
            # Compare timestamps and use latest
            if conflict.client_timestamp > conflict.server_timestamp:
                client_data = json.loads(conflict.client_data_json)
                await self._apply_action(
                    SyncActionType.UPDATE,
                    conflict.entity_type,
                    conflict.entity_id,
                    client_data,
                    conflict.user_id
                )

        conflict.resolved = True
        conflict.resolution = resolution
        conflict.resolved_data_json = json.dumps(resolved_data) if resolved_data else None
        conflict.resolved_at = utc_now()
        conflict.resolved_by = resolved_by

        # Update offline action
        action_result = await self.session.execute(
            select(OfflineAction)
            .where(OfflineAction.id == conflict.offline_action_id)
        )
        action = action_result.scalar_one_or_none()
        if action:
            action.conflict_resolved = True
            action.conflict_resolution = resolution
            action.synced = True
            action.synced_at = utc_now()

        await self.session.commit()
        await self.session.refresh(conflict)
        return conflict

    # ============ Offline Content Management ============

    async def mark_for_offline(
        self,
        user_id: int,
        device_id: str,
        entity_type: SyncEntityType,
        entity_id: int,
        priority: int = 0
    ) -> OfflineContent:
        """Mark content for offline availability."""
        # Check if already marked
        result = await self.session.execute(
            select(OfflineContent)
            .where(
                OfflineContent.user_id == user_id,
                OfflineContent.device_id == device_id,
                OfflineContent.entity_type == entity_type,
                OfflineContent.entity_id == entity_id
            )
        )
        content = result.scalar_one_or_none()

        if content:
            content.priority = priority
            content.updated_at = utc_now()
        else:
            content = OfflineContent(
                user_id=user_id,
                device_id=device_id,
                entity_type=entity_type,
                entity_id=entity_id,
                priority=priority
            )
            self.session.add(content)

        await self.session.commit()
        await self.session.refresh(content)
        return content

    async def mark_downloaded(
        self,
        user_id: int,
        device_id: str,
        entity_type: SyncEntityType,
        entity_id: int,
        size_bytes: int
    ) -> Optional[OfflineContent]:
        """Mark content as downloaded."""
        result = await self.session.execute(
            select(OfflineContent)
            .where(
                OfflineContent.user_id == user_id,
                OfflineContent.device_id == device_id,
                OfflineContent.entity_type == entity_type,
                OfflineContent.entity_id == entity_id
            )
        )
        content = result.scalar_one_or_none()
        if not content:
            return None

        now = utc_now()
        content.is_downloaded = True
        content.download_size_bytes = size_bytes
        content.downloaded_at = now
        content.last_accessed_at = now
        content.updated_at = now

        # Update device storage
        device_result = await self.session.execute(
            select(DeviceRegistration)
            .where(DeviceRegistration.device_id == device_id)
        )
        device = device_result.scalar_one_or_none()
        if device:
            device.storage_used_bytes += size_bytes

        await self.session.commit()
        await self.session.refresh(content)
        return content

    async def get_offline_content(
        self,
        user_id: int,
        device_id: str,
        downloaded_only: bool = False
    ) -> List[OfflineContent]:
        """Get offline content for device."""
        query = select(OfflineContent).where(
            OfflineContent.user_id == user_id,
            OfflineContent.device_id == device_id
        )

        if downloaded_only:
            query = query.where(OfflineContent.is_downloaded == True)

        query = query.order_by(
            OfflineContent.priority.desc(),
            OfflineContent.created_at
        )

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def remove_offline_content(
        self,
        user_id: int,
        device_id: str,
        entity_type: SyncEntityType,
        entity_id: int
    ) -> bool:
        """Remove content from offline storage."""
        result = await self.session.execute(
            select(OfflineContent)
            .where(
                OfflineContent.user_id == user_id,
                OfflineContent.device_id == device_id,
                OfflineContent.entity_type == entity_type,
                OfflineContent.entity_id == entity_id
            )
        )
        content = result.scalar_one_or_none()
        if not content:
            return False

        # Update device storage
        if content.is_downloaded and content.download_size_bytes:
            device_result = await self.session.execute(
                select(DeviceRegistration)
                .where(DeviceRegistration.device_id == device_id)
            )
            device = device_result.scalar_one_or_none()
            if device:
                device.storage_used_bytes = max(
                    0,
                    device.storage_used_bytes - content.download_size_bytes
                )

        await self.session.delete(content)
        await self.session.commit()
        return True

    # ============ Statistics ============

    async def get_sync_status(
        self,
        user_id: int,
        device_id: str
    ) -> Dict:
        """Get sync status for device."""
        # Get checkpoints
        checkpoints = await self.session.execute(
            select(SyncCheckpoint)
            .where(
                SyncCheckpoint.user_id == user_id,
                SyncCheckpoint.device_id == device_id
            )
        )

        checkpoint_data = {}
        for cp in checkpoints.scalars().all():
            checkpoint_data[cp.entity_type.value] = {
                "last_sync_at": cp.last_sync_at.isoformat() if cp.last_sync_at else None,
                "last_sync_version": cp.last_sync_version,
                "total_syncs": cp.total_syncs
            }

        # Get pending actions
        pending = await self.session.execute(
            select(func.count(OfflineAction.id))
            .where(
                OfflineAction.user_id == user_id,
                OfflineAction.device_id == device_id,
                OfflineAction.synced == False
            )
        )

        # Get unresolved conflicts
        conflicts = await self.session.execute(
            select(func.count(SyncConflict.id))
            .where(
                SyncConflict.user_id == user_id,
                SyncConflict.resolved == False
            )
        )

        # Get offline content stats
        offline = await self.session.execute(
            select(
                func.count(OfflineContent.id).label("total"),
                func.sum(OfflineContent.download_size_bytes).label("size")
            )
            .where(
                OfflineContent.user_id == user_id,
                OfflineContent.device_id == device_id,
                OfflineContent.is_downloaded == True
            )
        )
        offline_data = offline.first()

        return {
            "checkpoints": checkpoint_data,
            "pending_actions": pending.scalar() or 0,
            "unresolved_conflicts": conflicts.scalar() or 0,
            "offline_content_count": offline_data[0] or 0,
            "offline_content_size_bytes": offline_data[1] or 0
        }

    async def get_admin_stats(self) -> Dict:
        """Get overall sync statistics for admin."""
        # Active devices
        active_devices = await self.session.execute(
            select(func.count(DeviceRegistration.id))
            .where(
                DeviceRegistration.is_active == True,
                DeviceRegistration.last_active_at > utc_now() - timedelta(days=30)
            )
        )

        # Total syncs today
        today = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
        syncs_today = await self.session.execute(
            select(func.count(SyncCheckpoint.id))
            .where(SyncCheckpoint.last_sync_at >= today)
        )

        # Pending conflicts
        conflicts = await self.session.execute(
            select(func.count(SyncConflict.id))
            .where(SyncConflict.resolved == False)
        )

        # Total offline content size
        total_size = await self.session.execute(
            select(func.sum(OfflineContent.download_size_bytes))
            .where(OfflineContent.is_downloaded == True)
        )

        return {
            "active_devices_30d": active_devices.scalar() or 0,
            "syncs_today": syncs_today.scalar() or 0,
            "pending_conflicts": conflicts.scalar() or 0,
            "total_offline_content_bytes": total_size.scalar() or 0
        }
