"""
Audit logs API endpoints.
View audit trail of system actions.
"""

import json
from datetime import datetime
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func
from typing import Optional
from pydantic import BaseModel

from app.core.database import get_session
from app.core.security import require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.audit_log import AuditLog, AuditActionType
from app.services.audit_service import AuditService
from app.schemas.common import PaginatedResponse

router = APIRouter()


class AuditLogRead(BaseModel):
    """Audit log response schema."""
    id: int
    action_type: str
    entity_type: str
    entity_id: Optional[str]
    actor_user_id: Optional[int]
    actor_user_name: Optional[str] = None
    actor_ip: Optional[str]
    payload: Optional[dict] = None
    success: bool
    error_message: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class AuditStats(BaseModel):
    """Audit statistics response."""
    total_logs: int
    actions_by_type: dict
    actions_by_entity: dict
    recent_failures: int
    top_actors: list


@router.get("", response_model=PaginatedResponse[AuditLogRead])
async def list_audit_logs(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    entity_type: Optional[str] = Query(None, description="Фильтр по типу сущности"),
    entity_id: Optional[str] = Query(None, description="Фильтр по ID сущности"),
    actor_user_id: Optional[int] = Query(None, description="Фильтр по пользователю"),
    action_type: Optional[str] = Query(None, description="Фильтр по типу действия"),
    success_only: Optional[bool] = Query(None, description="Только успешные"),
    from_date: Optional[datetime] = Query(None, description="От даты"),
    to_date: Optional[datetime] = Query(None, description="До даты"),
):
    """
    List audit logs with filters.
    Admin only.
    """
    # Build query
    query = select(AuditLog)

    if entity_type:
        query = query.where(AuditLog.entity_type == entity_type)
    if entity_id:
        query = query.where(AuditLog.entity_id == entity_id)
    if actor_user_id:
        query = query.where(AuditLog.actor_user_id == actor_user_id)
    if action_type:
        try:
            action = AuditActionType(action_type)
            query = query.where(AuditLog.action_type == action)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Неизвестный тип действия: {action_type}")
    if success_only is not None:
        query = query.where(AuditLog.success == success_only)
    if from_date:
        query = query.where(AuditLog.created_at >= from_date)
    if to_date:
        query = query.where(AuditLog.created_at <= to_date)

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total = (await session.execute(count_query)).scalar() or 0

    # Get page
    query = query.order_by(AuditLog.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(query)
    logs = result.scalars().all()

    # Get user names
    user_ids = {log.actor_user_id for log in logs if log.actor_user_id}
    user_names = {}
    if user_ids:
        users_result = await session.execute(
            select(User).where(User.id.in_(user_ids))
        )
        for user in users_result.scalars():
            user_names[user.id] = user.full_name

    # Build response
    items = []
    for log in logs:
        payload = None
        if log.payload_json:
            try:
                payload = json.loads(log.payload_json)
            except json.JSONDecodeError:
                payload = {"raw": log.payload_json}

        items.append(AuditLogRead(
            id=log.id,
            action_type=log.action_type.value,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            actor_user_id=log.actor_user_id,
            actor_user_name=user_names.get(log.actor_user_id),
            actor_ip=log.actor_ip,
            payload=payload,
            success=log.success,
            error_message=log.error_message,
            created_at=log.created_at,
        ))

    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.get("/entity/{entity_type}/{entity_id}", response_model=list[AuditLogRead])
async def get_entity_audit_log(
    entity_type: str,
    entity_id: str,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
    limit: int = Query(100, ge=1, le=500),
):
    """
    Get audit log for a specific entity.
    Shows all actions performed on this entity.
    """
    service = AuditService(session)
    logs = await service.get_logs(
        entity_type=entity_type,
        entity_id=entity_id,
        limit=limit
    )

    # Get user names
    user_ids = {log.actor_user_id for log in logs if log.actor_user_id}
    user_names = {}
    if user_ids:
        users_result = await session.execute(
            select(User).where(User.id.in_(user_ids))
        )
        for user in users_result.scalars():
            user_names[user.id] = user.full_name

    items = []
    for log in logs:
        payload = None
        if log.payload_json:
            try:
                payload = json.loads(log.payload_json)
            except json.JSONDecodeError:
                payload = {"raw": log.payload_json}

        items.append(AuditLogRead(
            id=log.id,
            action_type=log.action_type.value,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            actor_user_id=log.actor_user_id,
            actor_user_name=user_names.get(log.actor_user_id),
            actor_ip=log.actor_ip,
            payload=payload,
            success=log.success,
            error_message=log.error_message,
            created_at=log.created_at,
        ))

    return items


@router.get("/user/{user_id}", response_model=list[AuditLogRead])
async def get_user_audit_log(
    user_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN
    )),
    limit: int = Query(100, ge=1, le=500),
):
    """
    Get audit log of actions BY a specific user.
    Shows what this user has done.
    """
    service = AuditService(session)
    logs = await service.get_logs(
        actor_user_id=user_id,
        limit=limit
    )

    items = []
    for log in logs:
        payload = None
        if log.payload_json:
            try:
                payload = json.loads(log.payload_json)
            except json.JSONDecodeError:
                payload = {"raw": log.payload_json}

        items.append(AuditLogRead(
            id=log.id,
            action_type=log.action_type.value,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            actor_user_id=log.actor_user_id,
            actor_user_name=None,
            actor_ip=log.actor_ip,
            payload=payload,
            success=log.success,
            error_message=log.error_message,
            created_at=log.created_at,
        ))

    return items


@router.get("/stats", response_model=AuditStats)
async def get_audit_stats(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
    days: int = Query(7, ge=1, le=90, description="Период в днях"),
):
    """
    Get audit statistics for dashboard.
    Admin only.
    """
    from datetime import timedelta
    from app.utils.datetime_utils import utc_now

    start_date = utc_now() - timedelta(days=days)

    # Total logs
    total_result = await session.execute(
        select(func.count(AuditLog.id)).where(AuditLog.created_at >= start_date)
    )
    total_logs = total_result.scalar() or 0

    # Actions by type
    type_result = await session.execute(
        select(AuditLog.action_type, func.count(AuditLog.id))
        .where(AuditLog.created_at >= start_date)
        .group_by(AuditLog.action_type)
    )
    actions_by_type = {row[0].value: row[1] for row in type_result}

    # Actions by entity
    entity_result = await session.execute(
        select(AuditLog.entity_type, func.count(AuditLog.id))
        .where(AuditLog.created_at >= start_date)
        .group_by(AuditLog.entity_type)
    )
    actions_by_entity = {row[0]: row[1] for row in entity_result}

    # Recent failures
    failures_result = await session.execute(
        select(func.count(AuditLog.id))
        .where(AuditLog.created_at >= start_date, AuditLog.success == False)
    )
    recent_failures = failures_result.scalar() or 0

    # Top actors
    top_actors_result = await session.execute(
        select(AuditLog.actor_user_id, func.count(AuditLog.id).label("count"))
        .where(AuditLog.created_at >= start_date, AuditLog.actor_user_id.isnot(None))
        .group_by(AuditLog.actor_user_id)
        .order_by(func.count(AuditLog.id).desc())
        .limit(10)
    )
    top_actor_ids = [(row[0], row[1]) for row in top_actors_result]

    # Get user names
    user_ids = [uid for uid, _ in top_actor_ids]
    user_names = {}
    if user_ids:
        users_result = await session.execute(
            select(User).where(User.id.in_(user_ids))
        )
        for user in users_result.scalars():
            user_names[user.id] = user.full_name

    top_actors = [
        {"user_id": uid, "user_name": user_names.get(uid, "Unknown"), "count": count}
        for uid, count in top_actor_ids
    ]

    return AuditStats(
        total_logs=total_logs,
        actions_by_type=actions_by_type,
        actions_by_entity=actions_by_entity,
        recent_failures=recent_failures,
        top_actors=top_actors,
    )


@router.get("/action-types")
async def list_action_types(
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """
    List all available action types.
    For UI filter dropdowns.
    """
    return {
        "action_types": [
            {"value": action.value, "label": action.value.replace("_", " ").title()}
            for action in AuditActionType
        ]
    }
