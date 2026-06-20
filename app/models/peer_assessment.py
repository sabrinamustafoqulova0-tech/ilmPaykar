"""
Peer Assessment models - peer review of assignments.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.quiz import Assignment, AssignmentSubmission


class PeerReviewStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    EXPIRED = "expired"


class GradingStrategy(str, Enum):
    AVERAGE = "average"
    MEDIAN = "median"
    HIGHEST = "highest"
    LOWEST = "lowest"
    WEIGHTED = "weighted"


class AppealStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class PeerAssessmentConfig(SQLModel, table=True):
    """Configuration for peer assessment on an assignment."""

    __tablename__ = "peer_assessment_configs"

    id: Optional[int] = Field(default=None, primary_key=True)
    assignment_id: int = Field(foreign_key="assignments.id", unique=True)

    # Settings
    enabled: bool = Field(default=True)
    anonymous: bool = Field(default=True)
    min_reviews_per_submission: int = Field(default=3)
    max_reviews_per_reviewer: int = Field(default=5)
    review_deadline_days: Optional[int] = Field(default=None)
    self_assessment_enabled: bool = Field(default=False)

    # Rubric
    rubric_json: Optional[str] = Field(default=None, description="JSON rubric for peer review")

    # Grading
    grading_strategy: str = Field(default=GradingStrategy.AVERAGE)
    peer_weight_percent: int = Field(default=50, description="Weight of peer grade vs instructor grade")

    # Instructions
    instructions_ru: Optional[str] = Field(default=None)
    instructions_tj: Optional[str] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    reviews: list["PeerReview"] = Relationship(back_populates="config")

    def get_instructions(self, lang: str = "ru") -> str:
        if lang == "tj" and self.instructions_tj:
            return self.instructions_tj
        return self.instructions_ru or ""


class PeerReview(SQLModel, table=True):
    """Individual peer review."""

    __tablename__ = "peer_reviews"

    id: Optional[int] = Field(default=None, primary_key=True)
    config_id: int = Field(foreign_key="peer_assessment_configs.id", index=True)
    submission_id: int = Field(foreign_key="assignment_submissions.id", index=True)
    reviewer_user_id: int = Field(foreign_key="users.id", index=True)

    # Status
    status: str = Field(default=PeerReviewStatus.PENDING)
    assigned_at: datetime = Field(default_factory=utc_now)
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)

    # Scores
    scores_json: Optional[str] = Field(default=None, description="JSON scores per rubric criteria")
    total_score: Optional[float] = Field(default=None)

    # Feedback
    feedback_text: Optional[str] = Field(default=None)
    feedback_private: Optional[str] = Field(default=None, description="Notes only visible to instructor")

    # Flags
    is_self_review: bool = Field(default=False)
    review_quality_score: Optional[float] = Field(default=None, description="Quality rating of this review")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    config: Optional[PeerAssessmentConfig] = Relationship(back_populates="reviews")
    appeals: list["PeerReviewAppeal"] = Relationship(back_populates="peer_review")


class PeerReviewAppeal(SQLModel, table=True):
    """Appeal against a peer review."""

    __tablename__ = "peer_review_appeals"

    id: Optional[int] = Field(default=None, primary_key=True)
    peer_review_id: int = Field(foreign_key="peer_reviews.id")
    appellant_user_id: int = Field(foreign_key="users.id")

    reason: str = Field(max_length=2000)
    status: str = Field(default=AppealStatus.PENDING)
    resolution: Optional[str] = Field(default=None)
    resolved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    resolved_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    peer_review: Optional[PeerReview] = Relationship(back_populates="appeals")
