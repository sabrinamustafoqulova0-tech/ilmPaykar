"""
ML Analytics endpoints - recommendations and predictive analytics.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.services.ml_recommendations_service import MLRecommendationsService
from app.schemas.ml_analytics import (
    InteractionRecord, InteractionResponse,
    RecommendationResponse, RecommendationsListResponse,
    RecommendationAction, RecommendationActionResponse,
    CompletionPredictionRequest, CompletionPredictionResponse,
    DropoutRiskResponse, DropoutAlertResponse, DropoutAlertDetail, AlertResolve,
    AnalyticsSummaryResponse,
    ComputeSimilaritiesResponse, MLModelResponse, MLStatsResponse
)
from app.schemas.common import MessageResponse
from app.utils.datetime_utils import utc_now

router = APIRouter()


def get_service(session: AsyncSession = Depends(get_session)) -> MLRecommendationsService:
    return MLRecommendationsService(session)


# ============ User Interactions ============

@router.post("/interactions", response_model=InteractionResponse)
async def record_interaction(
    data: InteractionRecord,
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Record user interaction with course."""
    interaction = await service.record_interaction(
        user_id=current_user.id,
        course_id=data.course_id,
        interaction_type=data.interaction_type,
        progress=data.progress,
        time_spent_minutes=data.time_spent_minutes,
        rating=data.rating,
        score=data.score
    )
    return InteractionResponse.model_validate(interaction)


# ============ Recommendations ============

@router.get("/recommendations/me", response_model=RecommendationsListResponse)
async def get_my_recommendations(
    limit: int = Query(10, ge=1, le=50),
    include_reasons: bool = True,
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get personalized course recommendations."""
    recommendations = await service.get_recommendations(
        user_id=current_user.id,
        limit=limit,
        include_reasons=include_reasons
    )
    return RecommendationsListResponse(
        recommendations=[RecommendationResponse(**r) for r in recommendations],
        generated_at=utc_now()
    )


@router.post("/recommendations/{recommendation_id}/action", response_model=RecommendationActionResponse)
async def record_recommendation_action(
    recommendation_id: int,
    data: RecommendationAction,
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Record user action on recommendation."""
    rec = await service.record_recommendation_action(
        recommendation_id=recommendation_id,
        action=data.action,
        feedback=data.feedback
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Рекомендация не найдена")

    return RecommendationActionResponse(
        recommendation_id=recommendation_id,
        action=data.action,
        recorded_at=utc_now()
    )


# ============ Predictions ============

@router.post("/predictions/completion", response_model=CompletionPredictionResponse)
async def predict_completion(
    data: CompletionPredictionRequest,
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Predict probability of completing a course."""
    prediction = await service.predict_completion_probability(
        user_id=current_user.id,
        course_id=data.course_id
    )
    return CompletionPredictionResponse(**prediction)


@router.get("/predictions/dropout-risk/me", response_model=DropoutRiskResponse)
async def get_my_dropout_risk(
    enrollment_id: Optional[int] = None,
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get dropout risk assessment for current user."""
    risk = await service.assess_dropout_risk(
        user_id=current_user.id,
        enrollment_id=enrollment_id
    )
    return DropoutRiskResponse(**risk)


# ============ Analytics ============

@router.get("/analytics/me", response_model=AnalyticsSummaryResponse)
async def get_my_analytics(
    period: str = Query("weekly", regex="^(daily|weekly|monthly)$"),
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get learning analytics summary for current user."""
    summary = await service.compute_user_analytics(
        user_id=current_user.id,
        period=period
    )
    return AnalyticsSummaryResponse.model_validate(summary)


# ============ Admin: Dropout Alerts ============

@router.get("/admin/alerts/dropout", response_model=List[DropoutAlertResponse])
async def list_dropout_alerts(
    risk_level: Optional[str] = None,
    status: str = Query("active", regex="^(active|resolved|ignored)$"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """List dropout risk alerts (admin)."""
    alerts = await service.get_dropout_alerts(
        risk_level=risk_level,
        status=status,
        skip=skip,
        limit=limit
    )
    return [DropoutAlertResponse.model_validate(a) for a in alerts]


@router.post("/admin/alerts/dropout/{alert_id}/resolve", response_model=DropoutAlertDetail)
async def resolve_dropout_alert(
    alert_id: int,
    data: AlertResolve,
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Resolve dropout risk alert."""
    alert = await service.resolve_alert(
        alert_id=alert_id,
        resolved_by=current_user.id,
        notes=data.notes
    )
    if not alert:
        raise HTTPException(status_code=404, detail="Алерт не найден")
    return DropoutAlertDetail.model_validate(alert)


@router.get("/admin/users/{user_id}/dropout-risk", response_model=DropoutRiskResponse)
async def get_user_dropout_risk(
    user_id: int,
    enrollment_id: Optional[int] = None,
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Get dropout risk for specific user (admin)."""
    risk = await service.assess_dropout_risk(
        user_id=user_id,
        enrollment_id=enrollment_id
    )
    return DropoutRiskResponse(**risk)


@router.get("/admin/users/{user_id}/analytics", response_model=AnalyticsSummaryResponse)
async def get_user_analytics(
    user_id: int,
    period: str = Query("weekly", regex="^(daily|weekly|monthly)$"),
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Get learning analytics for specific user (admin)."""
    summary = await service.compute_user_analytics(
        user_id=user_id,
        period=period
    )
    return AnalyticsSummaryResponse.model_validate(summary)


# ============ Admin: Similarity Computation ============

@router.post("/admin/compute/course-similarities", response_model=ComputeSimilaritiesResponse)
async def compute_course_similarities(
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Compute course similarities (batch job)."""
    count = await service.compute_course_similarities()
    return ComputeSimilaritiesResponse(
        type="courses",
        similarities_added=count,
        computed_at=utc_now()
    )


@router.post("/admin/compute/user-similarities", response_model=ComputeSimilaritiesResponse)
async def compute_user_similarities(
    limit_users: int = Query(1000, ge=100, le=10000),
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Compute user similarities (batch job)."""
    count = await service.compute_user_similarities(limit_users=limit_users)
    return ComputeSimilaritiesResponse(
        type="users",
        similarities_added=count,
        computed_at=utc_now()
    )


# ============ Admin: Model Management ============

@router.get("/admin/models", response_model=List[MLModelResponse])
async def list_models(
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """List active ML models."""
    models = await service.get_active_models()
    return [MLModelResponse.model_validate(m) for m in models]


# ============ Statistics ============

@router.get("/admin/stats", response_model=MLStatsResponse)
async def get_stats(
    service: MLRecommendationsService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Get ML service statistics."""
    stats = await service.get_stats()
    return MLStatsResponse(**stats)
