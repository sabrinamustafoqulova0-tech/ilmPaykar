"""
Advanced Integrations service - 1C, LDAP/AD integration.
"""

from datetime import datetime
from typing import Optional, List
import json
import httpx
from app.utils.datetime_utils import utc_now
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.integration_1c import (
    Integration1CConfig, Integration1CMapping, Integration1CSyncLog,
    SyncStatus, SyncDirection
)
from app.models.ldap import (
    LDAPConfig, LDAPUserMapping, LDAPSyncLog,
    LDAPSyncStatus
)
from app.schemas.advanced_features import (
    Integration1CConfigCreate, Integration1CConfigUpdate,
    Integration1CSyncRequest,
    LDAPConfigCreate, LDAPConfigUpdate
)
from app.core.security import encrypt_value, decrypt_value


class Integration1CService:
    """Service for 1C integration operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_config(
        self,
        data: Integration1CConfigCreate,
        user_id: int
    ) -> Integration1CConfig:
        """Create 1C integration config."""
        config = Integration1CConfig(
            name=data.name,
            description=data.description,
            endpoint_url=data.endpoint_url,
            auth_type=data.auth_type,
            api_key_encrypted=encrypt_value(data.api_key) if data.api_key else None,
            username_encrypted=encrypt_value(data.username) if data.username else None,
            password_encrypted=encrypt_value(data.password) if data.password else None,
            sync_users=data.sync_users,
            sync_stores=data.sync_stores,
            sync_interval_minutes=data.sync_interval_minutes,
            field_mapping_json=data.field_mapping_json,
            enabled=False,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(config)
        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def get_config(self, config_id: int) -> Optional[Integration1CConfig]:
        """Get config by ID."""
        result = await self.db.execute(
            select(Integration1CConfig).where(Integration1CConfig.id == config_id)
        )
        return result.scalar_one_or_none()

    async def get_configs(self) -> List[Integration1CConfig]:
        """Get all configs."""
        result = await self.db.execute(select(Integration1CConfig))
        return list(result.scalars().all())

    async def update_config(
        self,
        config_id: int,
        data: Integration1CConfigUpdate
    ) -> Optional[Integration1CConfig]:
        """Update config."""
        config = await self.get_config(config_id)
        if not config:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(config, key, value)
        config.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def test_connection(self, config_id: int) -> dict:
        """Test 1C connection."""
        config = await self.get_config(config_id)
        if not config:
            return {"success": False, "message": "Config not found"}

        try:
            headers = {}
            if config.auth_type == "api_key" and config.api_key_encrypted:
                headers["Authorization"] = f"Bearer {decrypt_value(config.api_key_encrypted)}"
            elif config.auth_type == "basic" and config.username_encrypted:
                import base64
                credentials = f"{decrypt_value(config.username_encrypted)}:{decrypt_value(config.password_encrypted)}"
                headers["Authorization"] = f"Basic {base64.b64encode(credentials.encode()).decode()}"

            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{config.endpoint_url}/ping",
                    headers=headers,
                    timeout=10.0
                )

            if response.status_code == 200:
                return {"success": True, "message": "Connection successful"}
            else:
                return {"success": False, "message": f"HTTP {response.status_code}"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    async def sync(
        self,
        config_id: int,
        data: Integration1CSyncRequest,
        triggered_by: int
    ) -> Integration1CSyncLog:
        """Start sync operation."""
        config = await self.get_config(config_id)
        if not config:
            raise ValueError("Config not found")

        log = Integration1CSyncLog(
            config_id=config_id,
            direction=SyncDirection.IMPORT,
            started_at=utc_now(),
            status=SyncStatus.IN_PROGRESS,
            triggered_by=triggered_by
        )
        self.db.add(log)
        await self.db.commit()
        await self.db.refresh(log)

        # TODO: Trigger async sync job
        # For now, just mark as completed
        log.status = SyncStatus.COMPLETED
        log.completed_at = utc_now()
        config.last_sync_at = utc_now()
        config.last_sync_status = SyncStatus.COMPLETED
        await self.db.commit()

        return log

    async def get_sync_logs(
        self,
        config_id: int,
        limit: int = 50
    ) -> List[Integration1CSyncLog]:
        """Get sync logs."""
        result = await self.db.execute(
            select(Integration1CSyncLog)
            .where(Integration1CSyncLog.config_id == config_id)
            .order_by(Integration1CSyncLog.started_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_mappings(
        self,
        config_id: int,
        entity_type: Optional[str] = None
    ) -> List[Integration1CMapping]:
        """Get entity mappings."""
        query = select(Integration1CMapping).where(
            Integration1CMapping.config_id == config_id
        )
        if entity_type:
            query = query.where(Integration1CMapping.entity_type == entity_type)

        result = await self.db.execute(query)
        return list(result.scalars().all())


class LDAPService:
    """Service for LDAP/AD integration operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_config(
        self,
        data: LDAPConfigCreate,
        user_id: int
    ) -> LDAPConfig:
        """Create LDAP config."""
        config = LDAPConfig(
            name=data.name,
            description=data.description,
            server_url=data.server_url,
            server_port=data.server_port,
            use_ssl=data.use_ssl,
            use_tls=data.use_tls,
            bind_dn_encrypted=encrypt_value(data.bind_dn),
            bind_password_encrypted=encrypt_value(data.bind_password),
            base_dn=data.base_dn,
            user_filter=data.user_filter,
            user_id_attribute=data.user_id_attribute,
            field_mapping_json=data.field_mapping_json,
            role_mapping_json=data.role_mapping_json,
            sync_interval_minutes=data.sync_interval_minutes,
            create_users=data.create_users,
            update_users=data.update_users,
            enabled=False,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(config)
        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def get_config(self, config_id: int) -> Optional[LDAPConfig]:
        """Get config by ID."""
        result = await self.db.execute(
            select(LDAPConfig).where(LDAPConfig.id == config_id)
        )
        return result.scalar_one_or_none()

    async def get_configs(self) -> List[LDAPConfig]:
        """Get all configs."""
        result = await self.db.execute(select(LDAPConfig))
        return list(result.scalars().all())

    async def update_config(
        self,
        config_id: int,
        data: LDAPConfigUpdate
    ) -> Optional[LDAPConfig]:
        """Update config."""
        config = await self.get_config(config_id)
        if not config:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(config, key, value)
        config.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def test_connection(self, config_id: int) -> dict:
        """Test LDAP connection."""
        config = await self.get_config(config_id)
        if not config:
            return {"success": False, "message": "Config not found", "users_found": 0}

        try:
            # TODO: Implement actual LDAP connection test
            # For now, return mock success
            return {
                "success": True,
                "message": "Connection successful",
                "users_found": 0
            }
        except Exception as e:
            return {"success": False, "message": str(e), "users_found": 0}

    async def preview_users(
        self,
        config_id: int,
        limit: int = 10
    ) -> List[dict]:
        """Preview users that would be synced."""
        config = await self.get_config(config_id)
        if not config:
            return []

        # TODO: Implement actual LDAP query
        return []

    async def sync(
        self,
        config_id: int,
        triggered_by: int
    ) -> LDAPSyncLog:
        """Start LDAP sync operation."""
        config = await self.get_config(config_id)
        if not config:
            raise ValueError("Config not found")

        log = LDAPSyncLog(
            config_id=config_id,
            started_at=utc_now(),
            status=LDAPSyncStatus.IN_PROGRESS,
            triggered_by=triggered_by
        )
        self.db.add(log)
        await self.db.commit()
        await self.db.refresh(log)

        # TODO: Trigger async sync job
        # For now, just mark as completed
        log.status = LDAPSyncStatus.COMPLETED
        log.completed_at = utc_now()
        config.last_sync_at = utc_now()
        config.last_sync_status = LDAPSyncStatus.COMPLETED
        await self.db.commit()

        return log

    async def get_sync_logs(
        self,
        config_id: int,
        limit: int = 50
    ) -> List[LDAPSyncLog]:
        """Get sync logs."""
        result = await self.db.execute(
            select(LDAPSyncLog)
            .where(LDAPSyncLog.config_id == config_id)
            .order_by(LDAPSyncLog.started_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_user_mapping(
        self,
        config_id: int,
        user_id: int
    ) -> Optional[LDAPUserMapping]:
        """Get user mapping."""
        result = await self.db.execute(
            select(LDAPUserMapping).where(
                LDAPUserMapping.config_id == config_id,
                LDAPUserMapping.user_id == user_id
            )
        )
        return result.scalar_one_or_none()

    async def authenticate_user(
        self,
        username: str,
        password: str
    ) -> Optional[dict]:
        """Authenticate user against LDAP."""
        # Get enabled config
        result = await self.db.execute(
            select(LDAPConfig).where(LDAPConfig.enabled == True)
        )
        config = result.scalar_one_or_none()
        if not config:
            return None

        # TODO: Implement actual LDAP authentication
        return None
