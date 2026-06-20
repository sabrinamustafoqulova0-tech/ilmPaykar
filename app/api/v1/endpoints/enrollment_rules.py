"""
Enrollment Rules endpoints - automatic enrollment rules management.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.enrollment_rules import RuleTriggerType
from app.services.enrollment_rules_service import EnrollmentRulesService
from app.schemas.enrollment_rules import (
    RuleCreate, RuleUpdate, RuleResponse, RuleDetailResponse,
    ConditionCreate, ConditionResponse,
    ActionCreate, ActionResponse,
    ExecutionResponse, UserLogResponse,
    RulesStatsResponse
)
from app.schemas.common import MessageResponse

router = APIRouter()


def get_service(session: AsyncSession = Depends(get_session)) -> EnrollmentRulesService:
    return EnrollmentRulesService(session)


# ============ Rule CRUD ============

@router.get("/rules", response_model=List[RuleResponse])
async def list_rules(
    is_active: Optional[bool] = None,
    trigger_type: Optional[RuleTriggerType] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """List enrollment rules (admin only)."""
    rules = await service.get_rules(
        is_active=is_active,
        trigger_type=trigger_type,
        skip=skip,
        limit=limit
    )
    return [RuleResponse.model_validate(r) for r in rules]


@router.get("/rules/{rule_id}", response_model=RuleDetailResponse)
async def get_rule(
    rule_id: int,
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Get rule with conditions and actions."""
    details = await service.get_rule_with_details(rule_id)
    if not details:
        raise HTTPException(status_code=404, detail="Правило не найдено")

    return RuleDetailResponse(
        rule=RuleResponse.model_validate(details["rule"]),
        conditions=[ConditionResponse.model_validate(c) for c in details["conditions"]],
        actions=[ActionResponse.model_validate(a) for a in details["actions"]]
    )


@router.post("/rules", response_model=RuleResponse, status_code=status.HTTP_201_CREATED)
async def create_rule(
    data: RuleCreate,
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Create enrollment rule."""
    rule = await service.create_rule(
        created_by=current_user.id,
        **data.model_dump(exclude={"conditions", "actions"})
    )

    # Add conditions
    if data.conditions:
        for cond in data.conditions:
            await service.add_condition(rule.id, **cond.model_dump())

    # Add actions
    if data.actions:
        for act in data.actions:
            await service.add_action(rule.id, **act.model_dump())

    return RuleResponse.model_validate(rule)


@router.patch("/rules/{rule_id}", response_model=RuleResponse)
async def update_rule(
    rule_id: int,
    data: RuleUpdate,
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Update enrollment rule."""
    rule = await service.update_rule(
        rule_id,
        updated_by=current_user.id,
        **data.model_dump(exclude_unset=True)
    )
    if not rule:
        raise HTTPException(status_code=404, detail="Правило не найдено")
    return RuleResponse.model_validate(rule)


@router.delete("/rules/{rule_id}", response_model=MessageResponse)
async def delete_rule(
    rule_id: int,
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Delete enrollment rule."""
    success = await service.delete_rule(rule_id)
    if not success:
        raise HTTPException(status_code=404, detail="Правило не найдено")
    return MessageResponse(message="Правило удалено")


# ============ Conditions ============

@router.post("/rules/{rule_id}/conditions", response_model=ConditionResponse, status_code=status.HTTP_201_CREATED)
async def add_condition(
    rule_id: int,
    data: ConditionCreate,
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Add condition to rule."""
    # Verify rule exists
    rule = await service.get_rule(rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Правило не найдено")

    condition = await service.add_condition(rule_id, **data.model_dump())
    return ConditionResponse.model_validate(condition)


@router.delete("/conditions/{condition_id}", response_model=MessageResponse)
async def remove_condition(
    condition_id: int,
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Remove condition from rule."""
    success = await service.remove_condition(condition_id)
    if not success:
        raise HTTPException(status_code=404, detail="Условие не найдено")
    return MessageResponse(message="Условие удалено")


# ============ Actions ============

@router.post("/rules/{rule_id}/actions", response_model=ActionResponse, status_code=status.HTTP_201_CREATED)
async def add_action(
    rule_id: int,
    data: ActionCreate,
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Add action to rule."""
    rule = await service.get_rule(rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Правило не найдено")

    action = await service.add_action(rule_id, **data.model_dump())
    return ActionResponse.model_validate(action)


@router.delete("/actions/{action_id}", response_model=MessageResponse)
async def remove_action(
    action_id: int,
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Remove action from rule."""
    success = await service.remove_action(action_id)
    if not success:
        raise HTTPException(status_code=404, detail="Действие не найдено")
    return MessageResponse(message="Действие удалено")


# ============ Rule Execution ============

@router.post("/rules/{rule_id}/execute", response_model=ExecutionResponse)
async def execute_rule(
    rule_id: int,
    target_user_ids: Optional[List[int]] = None,
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Execute enrollment rule manually."""
    try:
        execution = await service.execute_rule(
            rule_id,
            triggered_by=current_user.id,
            target_user_ids=target_user_ids
        )
        return ExecutionResponse.model_validate(execution)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка выполнения: {str(e)}")


@router.get("/rules/{rule_id}/executions", response_model=List[ExecutionResponse])
async def list_executions(
    rule_id: int,
    status: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Get execution history for rule."""
    executions = await service.get_executions(
        rule_id=rule_id,
        status=status,
        skip=skip,
        limit=limit
    )
    return [ExecutionResponse.model_validate(e) for e in executions]


@router.get("/executions/{execution_id}/logs", response_model=List[UserLogResponse])
async def get_execution_logs(
    execution_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Get user logs for execution."""
    logs = await service.get_user_logs(execution_id, skip=skip, limit=limit)
    return [UserLogResponse.model_validate(log) for log in logs]


# ============ Statistics ============

@router.get("/stats", response_model=RulesStatsResponse)
async def get_stats(
    service: EnrollmentRulesService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Get enrollment rules statistics."""
    stats = await service.get_stats()
    return RulesStatsResponse(**stats)
