"""
Feedback & Reviews models - course reviews, instructor ratings, NPS.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship, Column
from sqlalchemy import String
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class ReviewStatus(str, Enum):
    """Review moderation status."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    HIDDEN = "hidden"


class FeedbackType(str, Enum):
    """Platform feedback type."""
    BUG = "bug"
    FEATURE = "feature"
    IMPROVEMENT = "improvement"
    COMPLAINT = "complaint"
    PRAISE = "praise"
    OTHER = "other"


class FeedbackStatus(str, Enum):
    """Feedback status."""
    NEW = "new"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


class NPSCategory(str, Enum):
    """NPS response category."""
    DETRACTOR = "detractor"      # 0-6
    PASSIVE = "passive"          # 7-8
    PROMOTER = "promoter"        # 9-10


class CourseReview(SQLModel, table=True):
    """Course review/rating."""

    __tablename__ = "course_reviews"

    id: Optional[int] = Field(default=None, primary_key=True)
    course_id: int = Field(foreign_key="courses.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Rating (1-5 stars)
    overall_rating: int = Field(ge=1, le=5)
    content_rating: Optional[int] = Field(default=None, ge=1, le=5)
    difficulty_rating: Optional[int] = Field(default=None, ge=1, le=5, description="1=too easy, 5=too hard, 3=just right")
    usefulness_rating: Optional[int] = Field(default=None, ge=1, le=5)

    # Review text
    title: Optional[str] = Field(default=None, max_length=100)
    review_text: Optional[str] = Field(default=None, max_length=2000)
    pros: Optional[str] = Field(default=None, max_length=500)
    cons: Optional[str] = Field(default=None, max_length=500)

    # Completion context
    completion_percent: Optional[int] = Field(default=None)
    time_spent_minutes: Optional[int] = Field(default=None)

    # Moderation
    status: str = Field(default="pending", sa_column=Column(String(20), index=True, default="pending"))
    moderated_by: Optional[int] = Field(default=None, foreign_key="users.id")
    moderated_at: Optional[datetime] = Field(default=None)
    rejection_reason: Optional[str] = Field(default=None, max_length=500)

    # Visibility
    is_anonymous: bool = Field(default=False)

    # Engagement
    helpful_count: int = Field(default=0)
    reported_count: int = Field(default=0)

    # Response from instructor/admin
    response_text: Optional[str] = Field(default=None, max_length=1000)
    response_by: Optional[int] = Field(default=None, foreign_key="users.id")
    response_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ReviewHelpful(SQLModel, table=True):
    """Track helpful votes on reviews."""

    __tablename__ = "review_helpful"

    id: Optional[int] = Field(default=None, primary_key=True)
    review_id: int = Field(foreign_key="course_reviews.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    is_helpful: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)


class ReviewReport(SQLModel, table=True):
    """Report inappropriate review."""

    __tablename__ = "review_reports"

    id: Optional[int] = Field(default=None, primary_key=True)
    review_id: int = Field(foreign_key="course_reviews.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    reason: str = Field(max_length=50)  # spam, inappropriate, offensive, other
    description: Optional[str] = Field(default=None, max_length=500)

    # Resolution
    resolved: bool = Field(default=False)
    resolved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    resolved_at: Optional[datetime] = Field(default=None)
    action_taken: Optional[str] = Field(default=None, max_length=100)

    created_at: datetime = Field(default_factory=utc_now)


class InstructorRating(SQLModel, table=True):
    """Instructor/presenter rating."""

    __tablename__ = "instructor_ratings"

    id: Optional[int] = Field(default=None, primary_key=True)
    instructor_id: int = Field(foreign_key="users.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id")

    # Ratings
    overall_rating: int = Field(ge=1, le=5)
    knowledge_rating: Optional[int] = Field(default=None, ge=1, le=5)
    presentation_rating: Optional[int] = Field(default=None, ge=1, le=5)
    engagement_rating: Optional[int] = Field(default=None, ge=1, le=5)
    responsiveness_rating: Optional[int] = Field(default=None, ge=1, le=5)

    # Comment
    comment: Optional[str] = Field(default=None, max_length=1000)

    # Anonymous
    is_anonymous: bool = Field(default=False)

    created_at: datetime = Field(default_factory=utc_now)


class PlatformFeedback(SQLModel, table=True):
    """General platform feedback."""

    __tablename__ = "platform_feedback"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Type and category
    feedback_type: str = Field(default="other", sa_column=Column(String(20), index=True, default="other"))
    category: Optional[str] = Field(default=None, max_length=50)  # ui, content, performance, etc.

    # Content
    subject: str = Field(max_length=200)
    description: str = Field(max_length=2000)
    screenshot_url: Optional[str] = Field(default=None, max_length=500)

    # Context
    page_url: Optional[str] = Field(default=None, max_length=500)
    browser_info: Optional[str] = Field(default=None, max_length=200)
    device_info: Optional[str] = Field(default=None, max_length=200)

    # Status
    status: str = Field(default="new", sa_column=Column(String(20), index=True, default="new"))
    priority: int = Field(default=0)  # 0=low, 1=medium, 2=high, 3=critical

    # Assignment
    assigned_to: Optional[int] = Field(default=None, foreign_key="users.id")
    assigned_at: Optional[datetime] = Field(default=None)

    # Resolution
    resolution_note: Optional[str] = Field(default=None, max_length=1000)
    resolved_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class NPSSurvey(SQLModel, table=True):
    """Net Promoter Score survey."""

    __tablename__ = "nps_surveys"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Survey info
    name: str = Field(max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    question_ru: str = Field(max_length=500, default="Насколько вероятно, что вы порекомендуете нашу платформу коллегам?")
    question_tj: Optional[str] = Field(default=None, max_length=500)

    # Targeting
    target_roles_json: Optional[str] = Field(default=None)
    target_stores_json: Optional[str] = Field(default=None)
    min_courses_completed: int = Field(default=1)
    min_days_active: int = Field(default=30)

    # Schedule
    is_active: bool = Field(default=True)
    start_date: Optional[datetime] = Field(default=None)
    end_date: Optional[datetime] = Field(default=None)

    # Stats
    total_responses: int = Field(default=0)
    promoters_count: int = Field(default=0)
    passives_count: int = Field(default=0)
    detractors_count: int = Field(default=0)
    nps_score: Optional[float] = Field(default=None)

    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class NPSResponse(SQLModel, table=True):
    """NPS survey response."""

    __tablename__ = "nps_responses"

    id: Optional[int] = Field(default=None, primary_key=True)
    survey_id: int = Field(foreign_key="nps_surveys.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Score 0-10
    score: int = Field(ge=0, le=10)
    category: str = Field(sa_column=Column(String(20), index=True))

    # Follow-up
    reason: Optional[str] = Field(default=None, max_length=1000)
    suggestions: Optional[str] = Field(default=None, max_length=1000)

    # Context
    store_id: Optional[int] = Field(default=None, foreign_key="stores.id")
    role_id: Optional[int] = Field(default=None, foreign_key="roles.id")
    courses_completed: int = Field(default=0)
    days_active: int = Field(default=0)

    created_at: datetime = Field(default_factory=utc_now)


class SatisfactionPulse(SQLModel, table=True):
    """Quick satisfaction pulse check."""

    __tablename__ = "satisfaction_pulses"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Context
    context_type: str = Field(max_length=50)  # course, module, quiz, platform
    context_id: Optional[int] = Field(default=None)

    # Simple rating
    rating: int = Field(ge=1, le=5)  # emoji scale
    emoji: Optional[str] = Field(default=None, max_length=10)

    # Optional comment
    comment: Optional[str] = Field(default=None, max_length=500)

    created_at: datetime = Field(default_factory=utc_now)
