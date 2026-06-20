"""
ML Analytics - recommendations and predictive analytics.
"""

from datetime import datetime
from typing import Optional, List
from enum import Enum
from sqlmodel import SQLModel, Field

from app.utils.datetime_utils import utc_now


class RecommendationType(str, Enum):
    """Types of recommendations."""
    COURSE = "course"
    LEARNING_PATH = "learning_path"
    SKILL = "skill"
    CONTENT = "content"


class RecommendationSource(str, Enum):
    """Source/algorithm of recommendation."""
    COLLABORATIVE = "collaborative"      # Based on similar users
    CONTENT_BASED = "content_based"      # Based on content similarity
    SKILL_GAP = "skill_gap"              # Based on skill gaps
    CAREER_PATH = "career_path"          # Based on career goals
    POPULARITY = "popularity"            # Based on popularity
    TRENDING = "trending"                # Currently trending
    REQUIRED = "required"                # Required by role/position
    HYBRID = "hybrid"                    # Combined approach


class PredictionType(str, Enum):
    """Types of predictions."""
    COMPLETION_PROBABILITY = "completion_probability"
    DROPOUT_RISK = "dropout_risk"
    QUIZ_SCORE = "quiz_score"
    TIME_TO_COMPLETE = "time_to_complete"
    ENGAGEMENT_SCORE = "engagement_score"
    SKILL_MASTERY = "skill_mastery"


# ============ User Interactions for ML ============

class UserCourseInteraction(SQLModel, table=True):
    """User interactions with courses for ML training."""
    __tablename__ = "user_course_interactions"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    course_id: int = Field(foreign_key="courses.id", index=True)

    # Interaction types
    viewed: bool = Field(default=False)
    enrolled: bool = Field(default=False)
    started: bool = Field(default=False)
    completed: bool = Field(default=False)
    rated: bool = Field(default=False)
    bookmarked: bool = Field(default=False)

    # Engagement metrics
    view_count: int = Field(default=0)
    time_spent_minutes: float = Field(default=0)
    progress_percent: float = Field(default=0)
    quiz_score: Optional[float] = None
    rating_given: Optional[int] = None

    # Timestamps
    first_viewed_at: Optional[datetime] = None
    enrolled_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    last_accessed_at: Optional[datetime] = None

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class CourseSimilarity(SQLModel, table=True):
    """Pre-computed course similarity matrix."""
    __tablename__ = "course_similarities"

    id: Optional[int] = Field(default=None, primary_key=True)
    course_id: int = Field(foreign_key="courses.id", index=True)
    similar_course_id: int = Field(foreign_key="courses.id", index=True)

    # Similarity scores (0-1)
    content_similarity: float = Field(default=0)  # Based on content/tags
    user_similarity: float = Field(default=0)     # Based on user behavior
    combined_similarity: float = Field(default=0)  # Weighted combination

    computed_at: datetime = Field(default_factory=utc_now)


class UserSimilarity(SQLModel, table=True):
    """Pre-computed user similarity for collaborative filtering."""
    __tablename__ = "user_similarities"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    similar_user_id: int = Field(foreign_key="users.id", index=True)

    similarity_score: float = Field(default=0)  # 0-1

    # Basis for similarity
    courses_in_common: int = Field(default=0)
    skills_in_common: int = Field(default=0)
    same_store: bool = Field(default=False)
    same_role: bool = Field(default=False)

    computed_at: datetime = Field(default_factory=utc_now)


# ============ Recommendations ============

class CourseRecommendation(SQLModel, table=True):
    """Personalized course recommendations."""
    __tablename__ = "course_recommendations"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    course_id: int = Field(foreign_key="courses.id", index=True)

    recommendation_type: RecommendationType = Field(default=RecommendationType.COURSE)
    source: RecommendationSource

    # Scores
    relevance_score: float = Field(default=0)  # 0-1, how relevant
    confidence_score: float = Field(default=0)  # 0-1, how confident
    priority_rank: int = Field(default=0)  # Lower = higher priority

    # Explanation
    reason_ru: Optional[str] = None
    reason_tj: Optional[str] = None
    reason_code: Optional[str] = None  # Machine-readable reason

    # User interaction
    shown_at: Optional[datetime] = None
    clicked_at: Optional[datetime] = None
    enrolled_at: Optional[datetime] = None
    dismissed_at: Optional[datetime] = None
    feedback: Optional[str] = None  # helpful, not_helpful, not_interested

    # Validity
    valid_until: Optional[datetime] = None
    is_active: bool = Field(default=True)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


# ============ Predictive Analytics ============

class UserPrediction(SQLModel, table=True):
    """Predictions about user behavior/performance."""
    __tablename__ = "user_predictions"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    prediction_type: PredictionType
    target_id: Optional[int] = None  # course_id, skill_id, etc.
    target_type: Optional[str] = None

    # Prediction values
    predicted_value: float  # The prediction (probability, score, days, etc.)
    confidence: float = Field(default=0)  # 0-1 confidence level
    lower_bound: Optional[float] = None  # Confidence interval
    upper_bound: Optional[float] = None

    # Model info
    model_version: str = Field(default="1.0")
    features_used_json: Optional[str] = None  # Features used for prediction

    # Outcome tracking
    actual_value: Optional[float] = None  # Actual outcome for model validation
    outcome_recorded_at: Optional[datetime] = None

    valid_until: datetime
    created_at: datetime = Field(default_factory=utc_now)


class DropoutRiskAlert(SQLModel, table=True):
    """Alerts for users at risk of dropping out."""
    __tablename__ = "dropout_risk_alerts"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    enrollment_id: Optional[int] = Field(default=None, foreign_key="enrollments.id")
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id")

    # Risk assessment
    risk_score: float  # 0-1, higher = more at risk
    risk_level: str  # low, medium, high, critical
    risk_factors_json: str  # JSON array of risk factors

    # Recommended actions
    recommended_actions_json: Optional[str] = None

    # Status
    status: str = Field(default="active")  # active, resolved, ignored
    resolved_at: Optional[datetime] = None
    resolved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    resolution_notes: Optional[str] = None

    # Notifications
    manager_notified: bool = Field(default=False)
    user_notified: bool = Field(default=False)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class LearningAnalyticsSummary(SQLModel, table=True):
    """Aggregated learning analytics for predictions."""
    __tablename__ = "learning_analytics_summaries"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    period: str  # daily, weekly, monthly

    # Period boundaries
    period_start: datetime
    period_end: datetime

    # Engagement metrics
    active_days: int = Field(default=0)
    total_sessions: int = Field(default=0)
    total_time_minutes: float = Field(default=0)
    avg_session_minutes: float = Field(default=0)

    # Learning metrics
    courses_started: int = Field(default=0)
    courses_completed: int = Field(default=0)
    modules_completed: int = Field(default=0)
    quizzes_taken: int = Field(default=0)
    avg_quiz_score: Optional[float] = None

    # Progress
    total_progress_gained: float = Field(default=0)  # Percentage points

    # Engagement score (computed)
    engagement_score: float = Field(default=0)  # 0-100

    # Trends
    trend_direction: Optional[str] = None  # improving, stable, declining
    trend_strength: Optional[float] = None

    computed_at: datetime = Field(default_factory=utc_now)


class MLModelMetadata(SQLModel, table=True):
    """Metadata about ML models used."""
    __tablename__ = "ml_model_metadata"

    id: Optional[int] = Field(default=None, primary_key=True)

    model_name: str = Field(max_length=100)
    model_type: str  # recommendation, prediction, classification
    version: str = Field(max_length=50)

    # Model details
    algorithm: str  # collaborative_filtering, random_forest, etc.
    features_json: Optional[str] = None
    hyperparameters_json: Optional[str] = None

    # Performance metrics
    accuracy: Optional[float] = None
    precision: Optional[float] = None
    recall: Optional[float] = None
    f1_score: Optional[float] = None
    rmse: Optional[float] = None
    mae: Optional[float] = None

    # Training info
    training_samples: int = Field(default=0)
    training_date: datetime
    validation_samples: Optional[int] = None

    # Status
    is_active: bool = Field(default=True)
    deployed_at: Optional[datetime] = None
    retired_at: Optional[datetime] = None

    created_at: datetime = Field(default_factory=utc_now)
