"""
Audit Service - logging actions for compliance.
"""

import json
import logging
from datetime import datetime
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.audit_log import AuditLog, AuditActionType

logger = logging.getLogger(__name__)


class AuditService:
    """Service for audit logging."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def log(
        self,
        action_type: AuditActionType,
        entity_type: str,
        entity_id: Optional[str] = None,
        actor_user_id: Optional[int] = None,
        payload: Optional[dict] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        success: bool = True,
        error_message: Optional[str] = None
    ) -> AuditLog:
        """
        Create audit log entry.

        Args:
            action_type: Type of action performed
            entity_type: Type of entity affected (user, course, etc.)
            entity_id: ID of affected entity
            actor_user_id: ID of user performing action
            payload: Additional data as dict
            ip_address: Client IP address
            user_agent: Client user agent
            success: Whether action succeeded
            error_message: Error message if failed

        Returns:
            Created AuditLog entry
        """
        audit = AuditLog(
            action_type=action_type,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_user_id=actor_user_id,
            payload_json=json.dumps(payload, ensure_ascii=False) if payload else None,
            actor_ip=ip_address,
            actor_user_agent=user_agent,
            success=success,
            error_message=error_message
        )

        self.session.add(audit)
        await self.session.commit()

        logger.info(
            f"Audit: {action_type.value} on {entity_type}:{entity_id} "
            f"by user:{actor_user_id} success:{success}"
        )

        return audit

    async def get_logs(
        self,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
        actor_user_id: Optional[int] = None,
        action_type: Optional[AuditActionType] = None,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0
    ) -> list[AuditLog]:
        """
        Query audit logs with filters.
        """
        query = select(AuditLog)

        if entity_type:
            query = query.where(AuditLog.entity_type == entity_type)
        if entity_id:
            query = query.where(AuditLog.entity_id == entity_id)
        if actor_user_id:
            query = query.where(AuditLog.actor_user_id == actor_user_id)
        if action_type:
            query = query.where(AuditLog.action_type == action_type)
        if from_date:
            query = query.where(AuditLog.created_at >= from_date)
        if to_date:
            query = query.where(AuditLog.created_at <= to_date)

        query = query.order_by(AuditLog.created_at.desc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())
