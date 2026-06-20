"""
Enrollment Rules - automatic course assignment based on conditions.
"""

from datetime import datetime
from typing import Optional, List
from enum import Enum
from sqlmodel import SQLModel, Field, Relationship

from app.utils.datetime_utils import utc_now


class RuleConditionType(str, Enum):
    """Types of rule conditions."""
    NEW_EMPLOYEE = "new_employee"        # Hired within X days
    STORE = "store"                      # Belongs to store(s)
    POSITION = "position"                # Has position
    ROLE = "role"                        # Has role
    DEPARTMENT = "department"            # In department
    HIRE_DATE_RANGE = "hire_date_range"  # Hired between dates
    ANNIVERSARY = "anniversary"          # Work anniversary
    COMPLETED_COURSE = "completed_course" # Completed specific course
    NOT_COMPLETED = "not_completed"      # Has NOT completed course
    SKILL_LEVEL = "skill_level"          # Has skill at level
    CUSTOM_FIELD = "custom_field"        # Custom user field match


class RuleActionType(str, Enum):
    """Types of rule actions."""
    ENROLL_COURSE = "enroll_course"      # Enroll in course
    ENROLL_PATH = "enroll_path"          # Enroll in learning path
    ASSIGN_BADGE = "assign_badge"        # Assign badge
    SEND_NOTIFICATION = "send_notification"  # Send notification
    ADD_TO_GROUP = "add_to_group"        # Add to user group


class RuleTriggerType(str, Enum):
    """When the rule should be evaluated."""
    ON_USER_CREATE = "on_user_create"    # When user is created
    ON_USER_UPDATE = "on_user_update"    # When user is updated
    SCHEDULED = "scheduled"              # Run on schedule
    MANUAL = "manual"                    # Manual trigger only
    ON_COURSE_COMPLETE = "on_course_complete"  # When course completed
    ON_DATE = "on_date"                  # On specific date


class EnrollmentRule(SQLModel, table=True):
    """Rule for automatic enrollment."""
    __tablename__ = "enrollment_rules"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Rule info
    name_ru: str = Field(max_length=255)
    name_tj: Optional[str] = Field(default=None, max_length=255)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None

    # Trigger settings
    trigger_type: RuleTriggerType = Field(default=RuleTriggerType.ON_USER_CREATE)
    schedule_cron: Optional[str] = None  # For scheduled rules (cron expression)
    trigger_date: Optional[datetime] = None  # For ON_DATE trigger

    # Rule logic
    match_all_conditions: bool = Field(default=True)  # AND vs OR

    # Enrollment settings
    deadline_days: Optional[int] = None  # Days from enrollment to deadline
    priority: int = Field(default=0)     # Higher = runs first
    is_retroactive: bool = Field(default=False)  # Apply to existing users

    # Status
    is_active: bool = Field(default=True)
    last_run_at: Optional[datetime] = None
    last_run_affected: int = Field(default=0)  # Users affected in last run

    # Audit
    created_by: int = Field(foreign_key="users.id")
    updated_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    conditions: List["EnrollmentRuleCondition"] = Relationship(back_populates="rule")
    actions: List["EnrollmentRuleAction"] = Relationship(back_populates="rule")
    executions: List["EnrollmentRuleExecution"] = Relationship(back_populates="rule")


class EnrollmentRuleCondition(SQLModel, table=True):
    """Condition for enrollment rule."""
    __tablename__ = "enrollment_rule_conditions"

    id: Optional[int] = Field(default=None, primary_key=True)
    rule_id: int = Field(foreign_key="enrollment_rules.id", index=True)

    condition_type: RuleConditionType
    operator: str = Field(default="equals")  # equals, not_equals, contains, gt, lt, in, not_in

    # Value storage (flexible)
    value_string: Optional[str] = None       # Single string value
    value_int: Optional[int] = None          # Single int value
    value_json: Optional[str] = None         # JSON array or object for complex values

    # For date ranges
    value_date_from: Optional[datetime] = None
    value_date_to: Optional[datetime] = None

    sort_order: int = Field(default=0)
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    rule: EnrollmentRule = Relationship(back_populates="conditions")


class EnrollmentRuleAction(SQLModel, table=True):
    """Action to perform when rule matches."""
    __tablename__ = "enrollment_rule_actions"

    id: Optional[int] = Field(default=None, primary_key=True)
    rule_id: int = Field(foreign_key="enrollment_rules.id", index=True)

    action_type: RuleActionType

    # Target based on action type
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    learning_path_id: Optional[int] = Field(default=None, foreign_key="learning_paths.id")
    badge_id: Optional[int] = None
    notification_template_id: Optional[int] = None
    group_id: Optional[int] = None

    # Action settings
    action_config_json: Optional[str] = None  # Additional config as JSON

    sort_order: int = Field(default=0)
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    rule: EnrollmentRule = Relationship(back_populates="actions")


class EnrollmentRuleExecution(SQLModel, table=True):
    """History of rule executions."""
    __tablename__ = "enrollment_rule_executions"

    id: Optional[int] = Field(default=None, primary_key=True)
    rule_id: int = Field(foreign_key="enrollment_rules.id", index=True)

    # Execution info
    trigger_type: str  # What triggered this execution
    started_at: datetime = Field(default_factory=utc_now)
    finished_at: Optional[datetime] = None

    # Results
    status: str = Field(default="running")  # running, completed, failed
    users_evaluated: int = Field(default=0)
    users_matched: int = Field(default=0)
    users_enrolled: int = Field(default=0)
    errors_count: int = Field(default=0)

    # Details
    error_message: Optional[str] = None
    details_json: Optional[str] = None  # Detailed results as JSON

    triggered_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Relationships
    rule: EnrollmentRule = Relationship(back_populates="executions")


class EnrollmentRuleUserLog(SQLModel, table=True):
    """Log of users affected by rules."""
    __tablename__ = "enrollment_rule_user_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    execution_id: int = Field(foreign_key="enrollment_rule_executions.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    action_taken: str  # enrolled, notified, badge_assigned, etc.
    target_id: Optional[int] = None  # course_id, path_id, etc.
    target_type: Optional[str] = None  # course, learning_path, badge

    success: bool = Field(default=True)
    error_message: Optional[str] = None

    created_at: datetime = Field(default_factory=utc_now)
