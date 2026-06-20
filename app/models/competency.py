"""
Competency Framework models - structured competencies and learning plans.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.course import Course


class CompetencyStatus(str, Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    WAITING_REVIEW = "waiting_review"
    PROFICIENT = "proficient"


class LearningPlanStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    IN_REVIEW = "in_review"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class EvidenceType(str, Enum):
    COURSE = "course"
    ASSESSMENT = "assessment"
    MANUAL = "manual"
    PRIOR = "prior"
    OBSERVATION = "observation"


class CompetencyFramework(SQLModel, table=True):
    """Competency framework - collection of competencies."""

    __tablename__ = "competency_frameworks"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    short_name: Optional[str] = Field(default=None, max_length=50)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    id_number: Optional[str] = Field(default=None, max_length=100)

    # Structure
    taxonomy_json: Optional[str] = Field(default=None, description='["Level 1", "Level 2", "Level 3"]')
    scale_id: Optional[int] = Field(default=None, foreign_key="competency_scales.id")

    # Visibility
    visible: bool = Field(default=True)
    version: Optional[str] = Field(default=None, max_length=50)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    competencies: List["Competency"] = Relationship(back_populates="framework")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class CompetencyScale(SQLModel, table=True):
    """Scale for rating competencies."""

    __tablename__ = "competency_scales"

    id: Optional[int] = Field(default=None, primary_key=True)

    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    # Scale values as JSON array
    scale_values_json: str = Field(description='[{"value": 1, "name_ru": "Начинающий", "name_tj": "...", "color": "#red"}]')
    default_value: Optional[int] = Field(default=None)
    proficient_value: Optional[int] = Field(default=None, description="Minimum value considered proficient")

    created_at: datetime = Field(default_factory=utc_now)

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class CompetencyScaleLevel(SQLModel, table=True):
    """Individual level within a competency scale."""

    __tablename__ = "competency_scale_levels"

    id: Optional[int] = Field(default=None, primary_key=True)
    scale_id: int = Field(foreign_key="competency_scales.id", index=True)
    level: int = Field(description="Level number (1, 2, 3...)")
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    color: Optional[str] = Field(default=None, max_length=50, description="Color code for UI")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class Competency(SQLModel, table=True):
    """Individual competency within a framework."""

    __tablename__ = "competencies"

    id: Optional[int] = Field(default=None, primary_key=True)
    framework_id: int = Field(foreign_key="competency_frameworks.id", index=True)
    parent_id: Optional[int] = Field(default=None, foreign_key="competencies.id", index=True)

    # Basic info
    short_name: str = Field(max_length=100)
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    id_number: Optional[str] = Field(default=None, max_length=100)

    # Hierarchy
    sort_order: int = Field(default=0)
    path: Optional[str] = Field(default=None, max_length=255, description="Materialized path: /1/2/3/")

    # Rules for completion
    rule_type: Optional[str] = Field(default=None, max_length=50, description="all, any, percentage")
    rule_outcome: Optional[str] = Field(default=None, max_length=50, description="evidence, complete, recommend")
    rule_config_json: Optional[str] = Field(default=None)

    # Scale override
    scale_id: Optional[int] = Field(default=None, foreign_key="competency_scales.id")
    proficiency_levels_json: Optional[str] = Field(default=None)

    # Related competencies
    related_competencies_json: Optional[str] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    framework: Optional[CompetencyFramework] = Relationship(back_populates="competencies")
    user_competencies: List["UserCompetency"] = Relationship(back_populates="competency")
    course_competencies: List["CourseCompetency"] = Relationship(back_populates="competency")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class UserCompetency(SQLModel, table=True):
    """User's competency status."""

    __tablename__ = "user_competencies"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    competency_id: int = Field(foreign_key="competencies.id")

    # Status
    proficiency: Optional[int] = Field(default=None)
    status: str = Field(default=CompetencyStatus.NOT_STARTED)

    # Review
    reviewer_id: Optional[int] = Field(default=None, foreign_key="users.id")
    reviewed_at: Optional[datetime] = Field(default=None)
    grade: Optional[float] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    competency: Optional[Competency] = Relationship(back_populates="user_competencies")
    evidences: List["CompetencyEvidence"] = Relationship(back_populates="user_competency")


class CompetencyEvidence(SQLModel, table=True):
    """Evidence supporting a user's competency."""

    __tablename__ = "competency_evidences"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_competency_id: int = Field(foreign_key="user_competencies.id", index=True)

    evidence_type: str = Field(max_length=50)
    source_type: Optional[str] = Field(default=None, max_length=50)
    source_id: Optional[int] = Field(default=None)

    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    url: Optional[str] = Field(default=None, max_length=500)
    grade: Optional[float] = Field(default=None)
    note: Optional[str] = Field(default=None)

    created_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    user_competency: Optional[UserCompetency] = Relationship(back_populates="evidences")


class CourseCompetency(SQLModel, table=True):
    """Link between course and competency."""

    __tablename__ = "course_competencies"

    id: Optional[int] = Field(default=None, primary_key=True)
    course_id: int = Field(foreign_key="courses.id")
    competency_id: int = Field(foreign_key="competencies.id")

    rule_type: str = Field(default="on_complete", max_length=50)
    rule_outcome: str = Field(default="evidence", max_length=50)

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    competency: Optional[Competency] = Relationship(back_populates="course_competencies")


class LearningPlan(SQLModel, table=True):
    """Individual learning plan based on competencies."""

    __tablename__ = "learning_plans"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    status: str = Field(default=LearningPlanStatus.DRAFT)
    due_date: Optional[datetime] = Field(default=None)
    template_id: Optional[int] = Field(default=None)

    # Review
    reviewer_id: Optional[int] = Field(default=None, foreign_key="users.id")
    reviewed_at: Optional[datetime] = Field(default=None)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    plan_competencies: List["LearningPlanCompetency"] = Relationship(back_populates="plan")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class LearningPlanCompetency(SQLModel, table=True):
    """Competency within a learning plan."""

    __tablename__ = "learning_plan_competencies"

    id: Optional[int] = Field(default=None, primary_key=True)
    plan_id: int = Field(foreign_key="learning_plans.id")
    competency_id: int = Field(foreign_key="competencies.id")

    sort_order: int = Field(default=0)
    due_date: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    plan: Optional[LearningPlan] = Relationship(back_populates="plan_competencies")
