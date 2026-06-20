"""
Feedback & Reviews schemas.
"""

from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List
from app.models.feedback import (
    ReviewStatus, FeedbackType, FeedbackStatus, NPSCategory
)


# ============ Course Review Schemas ============

class CourseReviewCreate(BaseModel):
    """Create course review."""
    course_id: int
    overall_rating: int = Field(ge=1, le=5)
    content_rating: Optional[int] = Field(default=None, ge=1, le=5)
    difficulty_rating: Optional[int] = Field(default=None, ge=1, le=5)
    usefulness_rating: Optional[int] = Field(default=None, ge=1, le=5)
    title: Optional[str] = Field(default=None, max_length=100)
    review_text: Optional[str] = Field(default=None, max_length=2000)
    pros: Optional[str] = Field(default=None, max_length=500)
    cons: Optional[str] = Field(default=None, max_length=500)
    is_anonymous: bool = False


class CourseReviewUpdate(BaseModel):
    """Update course review."""
    overall_rating: Optional[int] = Field(default=None, ge=1, le=5)
    content_rating: Optional[int] = Field(default=None, ge=1, le=5)
    difficulty_rating: Optional[int] = Field(default=None, ge=1, le=5)
    usefulness_rating: Optional[int] = Field(default=None, ge=1, le=5)
    title: Optional[str] = Field(default=None, max_length=100)
    review_text: Optional[str] = Field(default=None, max_length=2000)
    pros: Optional[str] = Field(default=None, max_length=500)
    cons: Optional[str] = Field(default=None, max_length=500)


class CourseReviewRead(BaseModel):
    """Course review response."""
    id: int
    course_id: int
    course_title: Optional[str] = None
    user_id: int
    user_name: Optional[str] = None  # None if anonymous
    overall_rating: int
    content_rating: Optional[int] = None
    difficulty_rating: Optional[int] = None
    usefulness_rating: Optional[int] = None
    title: Optional[str] = None
    review_text: Optional[str] = None
    pros: Optional[str] = None
    cons: Optional[str] = None
    is_anonymous: bool
    status: ReviewStatus
    helpful_count: int
    response_text: Optional[str] = None
    response_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ReviewModeration(BaseModel):
    """Moderate review."""
    status: ReviewStatus
    rejection_reason: Optional[str] = Field(default=None, max_length=500)


class ReviewResponse(BaseModel):
    """Respond to review."""
    response_text: str = Field(max_length=1000)


class ReviewReport(BaseModel):
    """Report review."""
    reason: str = Field(max_length=50)
    description: Optional[str] = Field(default=None, max_length=500)


# ============ Instructor Rating Schemas ============

class InstructorRatingCreate(BaseModel):
    """Create instructor rating."""
    instructor_id: int
    course_id: Optional[int] = None
    overall_rating: int = Field(ge=1, le=5)
    knowledge_rating: Optional[int] = Field(default=None, ge=1, le=5)
    presentation_rating: Optional[int] = Field(default=None, ge=1, le=5)
    engagement_rating: Optional[int] = Field(default=None, ge=1, le=5)
    responsiveness_rating: Optional[int] = Field(default=None, ge=1, le=5)
    comment: Optional[str] = Field(default=None, max_length=1000)
    is_anonymous: bool = False


class InstructorRatingRead(BaseModel):
    """Instructor rating response."""
    id: int
    instructor_id: int
    instructor_name: Optional[str] = None
    user_name: Optional[str] = None
    course_id: Optional[int] = None
    overall_rating: int
    knowledge_rating: Optional[int] = None
    presentation_rating: Optional[int] = None
    engagement_rating: Optional[int] = None
    responsiveness_rating: Optional[int] = None
    comment: Optional[str] = None
    is_anonymous: bool
    created_at: datetime

    class Config:
        from_attributes = True


class InstructorRatingSummary(BaseModel):
    """Instructor rating summary."""
    instructor_id: int
    instructor_name: str
    total_ratings: int
    avg_overall: float
    avg_knowledge: Optional[float] = None
    avg_presentation: Optional[float] = None
    avg_engagement: Optional[float] = None
    avg_responsiveness: Optional[float] = None
    rating_distribution: dict  # {1: count, 2: count, ...}


# ============ Platform Feedback Schemas ============

class PlatformFeedbackCreate(BaseModel):
    """Create platform feedback."""
    feedback_type: FeedbackType = FeedbackType.OTHER
    category: Optional[str] = Field(default=None, max_length=50)
    subject: str = Field(max_length=200)
    description: str = Field(max_length=2000)
    screenshot_url: Optional[str] = Field(default=None, max_length=500)
    page_url: Optional[str] = Field(default=None, max_length=500)


class PlatformFeedbackUpdate(BaseModel):
    """Update platform feedback (admin)."""
    status: Optional[FeedbackStatus] = None
    priority: Optional[int] = Field(default=None, ge=0, le=3)
    assigned_to: Optional[int] = None
    resolution_note: Optional[str] = Field(default=None, max_length=1000)


class PlatformFeedbackRead(BaseModel):
    """Platform feedback response."""
    id: int
    user_id: int
    user_name: Optional[str] = None
    feedback_type: FeedbackType
    category: Optional[str] = None
    subject: str
    description: str
    screenshot_url: Optional[str] = None
    status: FeedbackStatus
    priority: int
    assigned_to: Optional[int] = None
    assignee_name: Optional[str] = None
    resolution_note: Optional[str] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ============ NPS Schemas ============

class NPSSurveyCreate(BaseModel):
    """Create NPS survey."""
    name: str = Field(max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    question_ru: str = Field(max_length=500)
    question_tj: Optional[str] = Field(default=None, max_length=500)
    target_roles: Optional[List[int]] = None
    target_stores: Optional[List[int]] = None
    min_courses_completed: int = Field(default=1, ge=0)
    min_days_active: int = Field(default=30, ge=0)
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None


class NPSSurveyUpdate(BaseModel):
    """Update NPS survey."""
    name: Optional[str] = Field(default=None, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    question_ru: Optional[str] = Field(default=None, max_length=500)
    question_tj: Optional[str] = Field(default=None, max_length=500)
    is_active: Optional[bool] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None


class NPSSurveyRead(BaseModel):
    """NPS survey response."""
    id: int
    name: str
    description: Optional[str] = None
    question: str
    is_active: bool
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    total_responses: int
    nps_score: Optional[float] = None
    created_at: datetime

    class Config:
        from_attributes = True


class NPSSurveyDetail(NPSSurveyRead):
    """NPS survey with details."""
    promoters_count: int
    passives_count: int
    detractors_count: int
    promoters_percent: Optional[float] = None
    passives_percent: Optional[float] = None
    detractors_percent: Optional[float] = None


class NPSResponseCreate(BaseModel):
    """Submit NPS response."""
    score: int = Field(ge=0, le=10)
    reason: Optional[str] = Field(default=None, max_length=1000)
    suggestions: Optional[str] = Field(default=None, max_length=1000)


class NPSResponseRead(BaseModel):
    """NPS response."""
    id: int
    survey_id: int
    user_id: int
    score: int
    category: NPSCategory
    reason: Optional[str] = None
    suggestions: Optional[str] = None
    store_name: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class NPSAnalytics(BaseModel):
    """NPS analytics."""
    survey_id: int
    survey_name: str
    total_responses: int
    nps_score: float
    promoters: int
    passives: int
    detractors: int
    score_distribution: dict  # {0: count, 1: count, ...}
    by_store: Optional[List[dict]] = None
    by_role: Optional[List[dict]] = None
    trend: Optional[List[dict]] = None  # [{date, nps_score}, ...]


# ============ Satisfaction Pulse Schemas ============

class SatisfactionPulseCreate(BaseModel):
    """Create satisfaction pulse."""
    context_type: str = Field(max_length=50)
    context_id: Optional[int] = None
    rating: int = Field(ge=1, le=5)
    emoji: Optional[str] = Field(default=None, max_length=10)
    comment: Optional[str] = Field(default=None, max_length=500)


class SatisfactionPulseRead(BaseModel):
    """Satisfaction pulse response."""
    id: int
    context_type: str
    context_id: Optional[int] = None
    rating: int
    emoji: Optional[str] = None
    comment: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Summary Schemas ============

class CourseReviewSummary(BaseModel):
    """Course review summary."""
    course_id: int
    total_reviews: int
    avg_overall: float
    avg_content: Optional[float] = None
    avg_difficulty: Optional[float] = None
    avg_usefulness: Optional[float] = None
    rating_distribution: dict
    recent_reviews: List[CourseReviewRead] = []


class FeedbackStats(BaseModel):
    """Platform feedback statistics."""
    total_feedback: int
    by_type: dict
    by_status: dict
    avg_resolution_hours: Optional[float] = None
    pending_count: int
    resolved_today: int
