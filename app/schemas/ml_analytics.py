"""
ML Analytics Schemas - recommendations and predictions DTOs.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

from app.models.ml_analytics import (
    RecommendationType, RecommendationSource, PredictionType
)


# ============ Interaction Schemas ============

class InteractionRecord(BaseModel):
    """Record user interaction."""
    course_id: int
    interaction_type: str = Field(..., description="view, enroll, start, progress, complete, rate, bookmark, quiz")
    progress: Optional[float] = None
    time_spent_minutes: Optional[float] = None
    rating: Optional[int] = Field(None, ge=1, le=5)
    score: Optional[float] = None


class InteractionResponse(BaseModel):
    """Interaction response."""
    id: int
    user_id: int
    course_id: int
    viewed: bool
    enrolled: bool
    started: bool
    completed: bool
    rated: bool
    bookmarked: bool
    view_count: int
    time_spent_minutes: float
    progress_percent: float
    quiz_score: Optional[float] = None
    rating_given: Optional[int] = None
    last_accessed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ============ Recommendation Schemas ============

class RecommendationResponse(BaseModel):
    """Course recommendation."""
    recommendation_id: int
    course_id: int
    course_title_ru: str
    course_title_tj: Optional[str] = None
    relevance_score: float
    source: str
    reason_ru: Optional[str] = None
    reason_tj: Optional[str] = None


class RecommendationsListResponse(BaseModel):
    """List of recommendations."""
    recommendations: List[RecommendationResponse]
    generated_at: datetime


class RecommendationAction(BaseModel):
    """User action on recommendation."""
    action: str = Field(..., description="clicked, enrolled, dismissed")
    feedback: Optional[str] = Field(None, description="helpful, not_helpful, not_interested")


class RecommendationActionResponse(BaseModel):
    """Recommendation action result."""
    recommendation_id: int
    action: str
    recorded_at: datetime


# ============ Prediction Schemas ============

class CompletionPredictionRequest(BaseModel):
    """Request completion probability prediction."""
    course_id: int


class CompletionPredictionResponse(BaseModel):
    """Completion probability prediction."""
    probability: float
    confidence: float
    factors: Dict[str, float]


class DropoutRiskResponse(BaseModel):
    """Dropout risk assessment."""
    risk_score: float
    risk_level: str
    risk_factors: List[Dict[str, Any]]
    recommended_actions: List[str]


class DropoutAlertResponse(BaseModel):
    """Dropout risk alert."""
    id: int
    user_id: int
    enrollment_id: Optional[int] = None
    course_id: Optional[int] = None
    risk_score: float
    risk_level: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class DropoutAlertDetail(DropoutAlertResponse):
    """Detailed dropout alert."""
    risk_factors_json: str
    recommended_actions_json: Optional[str] = None
    manager_notified: bool
    user_notified: bool
    resolved_at: Optional[datetime] = None
    resolved_by: Optional[int] = None
    resolution_notes: Optional[str] = None


class AlertResolve(BaseModel):
    """Resolve dropout alert."""
    notes: Optional[str] = None


# ============ Analytics Summary ============

class AnalyticsSummaryResponse(BaseModel):
    """Learning analytics summary."""
    id: int
    user_id: int
    period: str
    period_start: datetime
    period_end: datetime
    active_days: int
    total_sessions: int
    total_time_minutes: float
    avg_session_minutes: float
    courses_started: int
    courses_completed: int
    modules_completed: int
    quizzes_taken: int
    avg_quiz_score: Optional[float] = None
    engagement_score: float
    trend_direction: Optional[str] = None
    computed_at: datetime

    class Config:
        from_attributes = True


# ============ Similarity Computation ============

class ComputeSimilaritiesResponse(BaseModel):
    """Similarity computation result."""
    type: str  # "courses" or "users"
    similarities_added: int
    computed_at: datetime


# ============ Model Metadata ============

class MLModelResponse(BaseModel):
    """ML model metadata."""
    id: int
    model_name: str
    model_type: str
    version: str
    algorithm: str
    accuracy: Optional[float] = None
    precision: Optional[float] = None
    recall: Optional[float] = None
    f1_score: Optional[float] = None
    is_active: bool
    training_date: datetime
    deployed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ============ Statistics ============

class MLStatsResponse(BaseModel):
    """ML service statistics."""
    total_recommendations: int
    click_rate: float
    conversion_rate: float
    active_dropout_alerts: int
