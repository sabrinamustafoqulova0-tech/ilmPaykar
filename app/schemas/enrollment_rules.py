"""
Enrollment Rules Schemas - automatic enrollment rules DTOs.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

from app.models.enrollment_rules import (
    RuleConditionType, RuleActionType, RuleTriggerType
)


# ============ Condition Schemas ============

class ConditionCreate(BaseModel):
    """Create condition request."""
    condition_type: RuleConditionType
    operator: str = "equals"
    value_string: Optional[str] = None
    value_int: Optional[int] = None
    value_json: Optional[str] = None
    value_date_from: Optional[datetime] = None
    value_date_to: Optional[datetime] = None
    sort_order: int = 0


class ConditionResponse(BaseModel):
    """Condition response."""
    id: int
    rule_id: int
    condition_type: RuleConditionType
    operator: str
    value_string: Optional[str] = None
    value_int: Optional[int] = None
    value_json: Optional[str] = None
    value_date_from: Optional[datetime] = None
    value_date_to: Optional[datetime] = None
    sort_order: int

    class Config:
        from_attributes = True


# ============ Action Schemas ============

class ActionCreate(BaseModel):
    """Create action request."""
    action_type: RuleActionType
    course_id: Optional[int] = None
    learning_path_id: Optional[int] = None
    badge_id: Optional[int] = None
    notification_template_id: Optional[int] = None
    group_id: Optional[int] = None
    action_config_json: Optional[str] = None
    sort_order: int = 0


class ActionResponse(BaseModel):
    """Action response."""
    id: int
    rule_id: int
    action_type: RuleActionType
    course_id: Optional[int] = None
    learning_path_id: Optional[int] = None
    badge_id: Optional[int] = None
    notification_template_id: Optional[int] = None
    group_id: Optional[int] = None
    action_config_json: Optional[str] = None
    sort_order: int

    class Config:
        from_attributes = True


# ============ Rule Schemas ============

class RuleCreate(BaseModel):
    """Create enrollment rule request."""
    name_ru: str = Field(..., max_length=255)
    name_tj: Optional[str] = Field(None, max_length=255)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    trigger_type: RuleTriggerType = RuleTriggerType.ON_USER_CREATE
    schedule_cron: Optional[str] = None
    trigger_date: Optional[datetime] = None
    match_all_conditions: bool = True
    deadline_days: Optional[int] = None
    priority: int = 0
    is_retroactive: bool = False
    is_active: bool = True
    conditions: Optional[List[ConditionCreate]] = None
    actions: Optional[List[ActionCreate]] = None


class RuleUpdate(BaseModel):
    """Update enrollment rule request."""
    name_ru: Optional[str] = Field(None, max_length=255)
    name_tj: Optional[str] = Field(None, max_length=255)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    trigger_type: Optional[RuleTriggerType] = None
    schedule_cron: Optional[str] = None
    trigger_date: Optional[datetime] = None
    match_all_conditions: Optional[bool] = None
    deadline_days: Optional[int] = None
    priority: Optional[int] = None
    is_retroactive: Optional[bool] = None
    is_active: Optional[bool] = None


class RuleResponse(BaseModel):
    """Enrollment rule response."""
    id: int
    name_ru: str
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    trigger_type: RuleTriggerType
    schedule_cron: Optional[str] = None
    trigger_date: Optional[datetime] = None
    match_all_conditions: bool
    deadline_days: Optional[int] = None
    priority: int
    is_retroactive: bool
    is_active: bool
    last_run_at: Optional[datetime] = None
    last_run_affected: int
    created_by: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class RuleDetailResponse(BaseModel):
    """Enrollment rule with conditions and actions."""
    rule: RuleResponse
    conditions: List[ConditionResponse]
    actions: List[ActionResponse]


# ============ Execution Schemas ============

class ExecutionResponse(BaseModel):
    """Rule execution response."""
    id: int
    rule_id: int
    trigger_type: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    status: str
    users_evaluated: int
    users_matched: int
    users_enrolled: int
    errors_count: int
    error_message: Optional[str] = None
    triggered_by: Optional[int] = None

    class Config:
        from_attributes = True


class UserLogResponse(BaseModel):
    """User log response."""
    id: int
    execution_id: int
    user_id: int
    action_taken: str
    target_id: Optional[int] = None
    target_type: Optional[str] = None
    success: bool
    error_message: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Stats ============

class RulesStatsResponse(BaseModel):
    """Enrollment rules statistics."""
    total_rules: int
    active_rules: int
    executions_today: int
    total_enrolled_by_rules: int
