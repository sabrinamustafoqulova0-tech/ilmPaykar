"""
Multi-tenancy service - tenant management.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
import json
import secrets
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tenants import (
    Tenant, TenantAdmin, TenantAPIKey,
    TenantStatus
)
from app.schemas.advanced_features import (
    TenantCreate, TenantUpdate
)


class TenantService:
    """Service for multi-tenant operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_tenant(
        self,
        data: TenantCreate,
        user_id: int
    ) -> Tenant:
        """Create a new tenant."""
        # Generate unique slug
        slug = data.slug or data.name.lower().replace(" ", "-")

        tenant = Tenant(
            name=data.name,
            slug=slug,
            domain=data.domain,
            description=data.description,
            logo_url=data.logo_url,
            primary_color=data.primary_color,
            settings_json=json.dumps(data.settings) if data.settings else None,
            max_users=data.max_users,
            max_storage_gb=data.max_storage_gb,
            features_json=json.dumps(data.features) if data.features else None,
            status=TenantStatus.ACTIVE,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(tenant)
        await self.db.commit()
        await self.db.refresh(tenant)

        # Add creator as admin
        admin = TenantAdmin(
            tenant_id=tenant.id,
            user_id=user_id,
            role="owner",
            created_at=utc_now()
        )
        self.db.add(admin)
        await self.db.commit()

        return tenant

    async def get_tenant(self, tenant_id: int) -> Optional[Tenant]:
        """Get tenant by ID."""
        result = await self.db.execute(
            select(Tenant).where(Tenant.id == tenant_id)
        )
        return result.scalar_one_or_none()

    async def get_tenant_by_slug(self, slug: str) -> Optional[Tenant]:
        """Get tenant by slug."""
        result = await self.db.execute(
            select(Tenant).where(Tenant.slug == slug)
        )
        return result.scalar_one_or_none()

    async def get_tenant_by_domain(self, domain: str) -> Optional[Tenant]:
        """Get tenant by domain."""
        result = await self.db.execute(
            select(Tenant).where(Tenant.domain == domain)
        )
        return result.scalar_one_or_none()

    async def get_tenants(
        self,
        status: Optional[TenantStatus] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[Tenant]:
        """Get tenants."""
        query = select(Tenant)

        if status:
            query = query.where(Tenant.status == status)

        query = query.order_by(Tenant.created_at.desc()).offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def update_tenant(
        self,
        tenant_id: int,
        data: TenantUpdate
    ) -> Optional[Tenant]:
        """Update tenant."""
        tenant = await self.get_tenant(tenant_id)
        if not tenant:
            return None

        update_data = data.model_dump(exclude_unset=True)

        # Handle JSON fields
        if "settings" in update_data:
            update_data["settings_json"] = json.dumps(update_data.pop("settings"))
        if "features" in update_data:
            update_data["features_json"] = json.dumps(update_data.pop("features"))

        for key, value in update_data.items():
            setattr(tenant, key, value)
        tenant.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(tenant)
        return tenant

    async def suspend_tenant(self, tenant_id: int) -> Optional[Tenant]:
        """Suspend tenant."""
        tenant = await self.get_tenant(tenant_id)
        if not tenant:
            return None

        tenant.status = TenantStatus.SUSPENDED
        tenant.updated_at = utc_now()
        await self.db.commit()
        await self.db.refresh(tenant)
        return tenant

    async def activate_tenant(self, tenant_id: int) -> Optional[Tenant]:
        """Activate tenant."""
        tenant = await self.get_tenant(tenant_id)
        if not tenant:
            return None

        tenant.status = TenantStatus.ACTIVE
        tenant.updated_at = utc_now()
        await self.db.commit()
        await self.db.refresh(tenant)
        return tenant

    async def delete_tenant(self, tenant_id: int) -> bool:
        """Delete tenant (soft delete via status)."""
        tenant = await self.get_tenant(tenant_id)
        if not tenant:
            return False

        tenant.status = TenantStatus.DELETED
        tenant.updated_at = utc_now()
        await self.db.commit()
        return True

    # Tenant Admins

    async def add_admin(
        self,
        tenant_id: int,
        user_id: int,
        role: str = "admin"
    ) -> TenantAdmin:
        """Add admin to tenant."""
        admin = TenantAdmin(
            tenant_id=tenant_id,
            user_id=user_id,
            role=role,
            created_at=utc_now()
        )
        self.db.add(admin)
        await self.db.commit()
        await self.db.refresh(admin)
        return admin

    async def remove_admin(
        self,
        tenant_id: int,
        user_id: int
    ) -> bool:
        """Remove admin from tenant."""
        result = await self.db.execute(
            select(TenantAdmin).where(
                TenantAdmin.tenant_id == tenant_id,
                TenantAdmin.user_id == user_id
            )
        )
        admin = result.scalar_one_or_none()
        if not admin:
            return False

        await self.db.delete(admin)
        await self.db.commit()
        return True

    async def get_admins(self, tenant_id: int) -> List[TenantAdmin]:
        """Get tenant admins."""
        result = await self.db.execute(
            select(TenantAdmin).where(TenantAdmin.tenant_id == tenant_id)
        )
        return list(result.scalars().all())

    async def is_admin(
        self,
        tenant_id: int,
        user_id: int
    ) -> bool:
        """Check if user is tenant admin."""
        result = await self.db.execute(
            select(TenantAdmin).where(
                TenantAdmin.tenant_id == tenant_id,
                TenantAdmin.user_id == user_id
            )
        )
        return result.scalar_one_or_none() is not None

    async def get_user_tenants(
        self,
        user_id: int
    ) -> List[Tenant]:
        """Get tenants where user is admin."""
        result = await self.db.execute(
            select(Tenant)
            .join(TenantAdmin)
            .where(TenantAdmin.user_id == user_id)
        )
        return list(result.scalars().all())

    # API Keys

    async def create_api_key(
        self,
        tenant_id: int,
        name: str,
        permissions: Optional[List[str]] = None,
        user_id: int = 0
    ) -> TenantAPIKey:
        """Create API key for tenant."""
        key = secrets.token_urlsafe(32)
        key_prefix = key[:8]

        api_key = TenantAPIKey(
            tenant_id=tenant_id,
            name=name,
            key_hash=key,  # TODO: Hash the key
            key_prefix=key_prefix,
            permissions_json=json.dumps(permissions) if permissions else None,
            is_active=True,
            created_by=user_id,
            created_at=utc_now()
        )
        self.db.add(api_key)
        await self.db.commit()
        await self.db.refresh(api_key)

        # Return with full key (only time it's available)
        api_key.full_key = key
        return api_key

    async def get_api_key(self, key_id: int) -> Optional[TenantAPIKey]:
        """Get API key by ID."""
        result = await self.db.execute(
            select(TenantAPIKey).where(TenantAPIKey.id == key_id)
        )
        return result.scalar_one_or_none()

    async def validate_api_key(
        self,
        key: str
    ) -> Optional[TenantAPIKey]:
        """Validate API key and return if valid."""
        # TODO: Hash the key and compare
        result = await self.db.execute(
            select(TenantAPIKey).where(
                TenantAPIKey.key_hash == key,
                TenantAPIKey.is_active == True
            )
        )
        api_key = result.scalar_one_or_none()

        if api_key:
            api_key.last_used_at = utc_now()
            await self.db.commit()

        return api_key

    async def get_api_keys(self, tenant_id: int) -> List[TenantAPIKey]:
        """Get API keys for tenant."""
        result = await self.db.execute(
            select(TenantAPIKey).where(TenantAPIKey.tenant_id == tenant_id)
        )
        return list(result.scalars().all())

    async def revoke_api_key(self, key_id: int) -> bool:
        """Revoke API key."""
        api_key = await self.get_api_key(key_id)
        if not api_key:
            return False

        api_key.is_active = False
        api_key.revoked_at = utc_now()
        await self.db.commit()
        return True

    # Usage & Limits

    async def get_usage(self, tenant_id: int) -> Dict[str, Any]:
        """Get tenant usage statistics."""
        tenant = await self.get_tenant(tenant_id)
        if not tenant:
            return {}

        # TODO: Implement actual usage calculations
        # This would query users, storage, etc.

        return {
            "tenant_id": tenant_id,
            "users": {
                "current": 0,
                "max": tenant.max_users
            },
            "storage_gb": {
                "current": 0,
                "max": tenant.max_storage_gb
            },
            "features": json.loads(tenant.features_json) if tenant.features_json else []
        }

    async def check_limit(
        self,
        tenant_id: int,
        resource: str
    ) -> bool:
        """Check if tenant is within resource limits."""
        usage = await self.get_usage(tenant_id)

        if resource == "users":
            return usage["users"]["current"] < usage["users"]["max"]
        elif resource == "storage":
            return usage["storage_gb"]["current"] < usage["storage_gb"]["max"]

        return True

    async def has_feature(
        self,
        tenant_id: int,
        feature: str
    ) -> bool:
        """Check if tenant has feature enabled."""
        tenant = await self.get_tenant(tenant_id)
        if not tenant:
            return False

        features = json.loads(tenant.features_json) if tenant.features_json else []
        return feature in features

    # Statistics

    async def get_stats(self) -> Dict[str, Any]:
        """Get multi-tenant statistics."""
        # Total tenants
        total_result = await self.db.execute(
            select(func.count(Tenant.id))
        )
        total_tenants = total_result.scalar() or 0

        # By status
        status_result = await self.db.execute(
            select(
                Tenant.status,
                func.count(Tenant.id)
            ).group_by(Tenant.status)
        )
        status_counts = {row[0]: row[1] for row in status_result.fetchall()}

        # Total admins
        admins_result = await self.db.execute(
            select(func.count(TenantAdmin.id))
        )
        total_admins = admins_result.scalar() or 0

        # Active API keys
        keys_result = await self.db.execute(
            select(func.count(TenantAPIKey.id))
            .where(TenantAPIKey.is_active == True)
        )
        active_keys = keys_result.scalar() or 0

        return {
            "total_tenants": total_tenants,
            "status_counts": status_counts,
            "total_admins": total_admins,
            "active_api_keys": active_keys
        }
