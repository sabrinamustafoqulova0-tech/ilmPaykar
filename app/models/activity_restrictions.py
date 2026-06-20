"""
Activity Restrictions models - conditional access to course modules.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.course import CourseModule


class RestrictionSetOp(str, Enum):
    AND = "and"
    OR = "or"


class RestrictionRuleType(str, Enum):
    COMPLETION = "completion"
    GRADE = "grade"
    DATE = "date"
    GROUP = "group"
    PROFILE = "profile"
    ROLE = "role"
    ENROLLMENT = "enrollment"


# Alias for backward compatibility
RestrictionType = RestrictionRuleType


class RestrictionOperator(str, Enum):
    """Comparison operators for restriction rules."""
    EQUAL = "equal"
    NOT_EQUAL = "not_equal"
    GREATER_THAN = "greater_than"
    GREATER_EQUAL = "greater_equal"
    LESS_THAN = "less_than"
    LESS_EQUAL = "less_equal"
    CONTAINS = "contains"
    NOT_CONTAINS = "not_contains"


class ActivityRestriction(SQLModel, table=True):
    """Restriction configuration for a course module."""

    __tablename__ = "activity_restrictions"

    id: Optional[int] = Field(default=None, primary_key=True)
    course_module_id: int = Field(foreign_key="course_modules.id", unique=True)

    # Logic operator for combining rules
    restriction_set_op: str = Field(default=RestrictionSetOp.AND)

    # Display settings
    show_when_restricted: bool = Field(default=True, description="Show module but greyed out when restricted")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    rules: List["ActivityRestrictionRule"] = Relationship(back_populates="restriction")


class ActivityRestrictionRule(SQLModel, table=True):
    """Individual restriction rule."""

    __tablename__ = "activity_restriction_rules"

    id: Optional[int] = Field(default=None, primary_key=True)
    restriction_id: int = Field(foreign_key="activity_restrictions.id", index=True)

    # Rule configuration
    rule_type: str = Field(description="Type: completion, grade, date, group, profile, role, enrollment")
    config_json: str = Field(description="JSON configuration specific to rule type")
    sort_order: int = Field(default=0)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    restriction: Optional[ActivityRestriction] = Relationship(back_populates="rules")


"""
Example config_json for different rule types:

COMPLETION:
{
    "module_id": 123,
    "required_status": "completed",  // or "passed", "failed"
    "negate": false  // If true, module must NOT be completed
}

GRADE:
{
    "module_id": 123,
    "min_score": 80,
    "max_score": null,  // Optional max score
    "negate": false
}

DATE:
{
    "from": "2024-01-01T00:00:00Z",
    "until": "2024-12-31T23:59:59Z"
}

GROUP:
{
    "group_ids": [1, 2, 3],
    "negate": false
}

PROFILE:
{
    "field": "store_id",  // or "role_id", custom field
    "operator": "equals",  // equals, not_equals, contains, starts_with, ends_with, is_empty, is_not_empty
    "value": "5",
    "negate": false
}

ROLE:
{
    "role_ids": [1, 2],
    "negate": false
}

ENROLLMENT:
{
    "path_id": 123,
    "status": "enrolled",  // enrolled, completed
    "negate": false
}
"""
