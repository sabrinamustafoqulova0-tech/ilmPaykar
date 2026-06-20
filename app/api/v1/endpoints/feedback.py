"""
Feedback & Reviews API endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.feedback import ReviewStatus, FeedbackStatus
from app.services.feedback_service import FeedbackService
from app.schemas.feedback import (
    CourseReviewCreate, CourseReviewUpdate, CourseReviewRead, CourseReviewSummary,
    ReviewModeration, ReviewResponse, ReviewReport,
    InstructorRatingCreate, InstructorRatingRead, InstructorRatingSummary,
    PlatformFeedbackCreate, PlatformFeedbackUpdate, PlatformFeedbackRead, FeedbackStats,
    NPSSurveyCreate, NPSSurveyUpdate, NPSSurveyRead, NPSSurveyDetail,
    NPSResponseCreate, NPSResponseRead, NPSAnalytics,
    SatisfactionPulseCreate, SatisfactionPulseRead
)

router = APIRouter()


# ============ Course Reviews ============

@router.post("/reviews", response_model=CourseReviewRead)
async def create_review(
    data: CourseReviewCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Create course review."""
    service = FeedbackService(db)
    try:
        review = await service.create_review(current_user.id, data)
        return {**review.__dict__, "user_name": None, "course_title": None}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/reviews/course/{course_id}", response_model=List[CourseReviewRead])
async def get_course_reviews(
    course_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db)
):
    """Get approved reviews for a course."""
    service = FeedbackService(db)
    return await service.get_course_reviews(course_id, skip=skip, limit=limit)


@router.get("/reviews/course/{course_id}/summary", response_model=CourseReviewSummary)
async def get_course_review_summary(
    course_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Get review summary for a course."""
    service = FeedbackService(db)
    return await service.get_course_review_summary(course_id)


@router.get("/reviews/pending", response_model=List[CourseReviewRead])
async def get_pending_reviews(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get pending reviews for moderation (admin)."""
    service = FeedbackService(db)
    # Get all courses pending reviews
    from sqlmodel import select
    from app.models.feedback import CourseReview

    result = await db.execute(
        select(CourseReview)
        .where(CourseReview.status == "pending")
        .order_by(CourseReview.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    reviews = result.scalars().all()
    return [
        {**r.__dict__, "user_name": None, "course_title": None}
        for r in reviews
    ]


@router.patch("/reviews/{review_id}", response_model=CourseReviewRead)
async def update_review(
    review_id: int,
    data: CourseReviewUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Update own review."""
    service = FeedbackService(db)
    try:
        review = await service.update_review(review_id, current_user.id, data)
        return {**review.__dict__, "user_name": None, "course_title": None}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete("/reviews/{review_id}")
async def delete_review(
    review_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Delete own review."""
    service = FeedbackService(db)
    await service.delete_review(review_id, current_user.id)
    return {"message": "Review deleted"}


@router.post("/reviews/{review_id}/moderate")
async def moderate_review(
    review_id: int,
    data: ReviewModeration,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Moderate review (admin)."""
    service = FeedbackService(db)
    try:
        await service.moderate_review(review_id, current_user.id, data)
        return {"message": "Review moderated"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/reviews/{review_id}/respond")
async def respond_to_review(
    review_id: int,
    data: ReviewResponse,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Respond to review (admin)."""
    service = FeedbackService(db)
    try:
        await service.respond_to_review(review_id, current_user.id, data)
        return {"message": "Response added"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/reviews/{review_id}/helpful")
async def mark_review_helpful(
    review_id: int,
    is_helpful: bool = True,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Mark review as helpful/not helpful."""
    service = FeedbackService(db)
    try:
        await service.mark_helpful(review_id, current_user.id, is_helpful)
        return {"message": "Vote recorded"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/reviews/{review_id}/report")
async def report_review(
    review_id: int,
    data: ReviewReport,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Report inappropriate review."""
    service = FeedbackService(db)
    try:
        await service.report_review(review_id, current_user.id, data)
        return {"message": "Report submitted"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ============ Instructor Ratings ============

@router.post("/instructors/rate", response_model=InstructorRatingRead)
async def rate_instructor(
    data: InstructorRatingCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Rate an instructor."""
    service = FeedbackService(db)
    rating = await service.create_instructor_rating(current_user.id, data)
    return {**rating.__dict__, "instructor_name": None, "user_name": None}


@router.get("/instructors/{instructor_id}/summary", response_model=InstructorRatingSummary)
async def get_instructor_summary(
    instructor_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Get instructor rating summary."""
    service = FeedbackService(db)
    return await service.get_instructor_summary(instructor_id)


# ============ Platform Feedback ============

@router.post("/platform", response_model=PlatformFeedbackRead)
async def submit_platform_feedback(
    data: PlatformFeedbackCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Submit platform feedback."""
    service = FeedbackService(db)
    feedback = await service.create_feedback(current_user.id, data)
    return PlatformFeedbackRead(
        id=feedback.id,
        user_id=feedback.user_id,
        user_name=None,
        feedback_type=feedback.feedback_type,
        category=feedback.category,
        subject=feedback.subject,
        description=feedback.description,
        screenshot_url=feedback.screenshot_url,
        status=feedback.status,
        priority=feedback.priority,
        assigned_to=feedback.assigned_to,
        assignee_name=None,
        resolution_note=feedback.resolution_note,
        resolved_at=feedback.resolved_at,
        created_at=feedback.created_at,
    )


@router.get("/platform", response_model=List[PlatformFeedbackRead])
async def get_platform_feedback(
    status: Optional[FeedbackStatus] = None,
    feedback_type: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get platform feedback list (admin)."""
    service = FeedbackService(db)
    feedback_list = await service.get_feedback_list(status, feedback_type, skip, limit)
    return [
        PlatformFeedbackRead(
            id=f.id, user_id=f.user_id, user_name=None,
            feedback_type=f.feedback_type, category=f.category,
            subject=f.subject, description=f.description,
            screenshot_url=f.screenshot_url, status=f.status,
            priority=f.priority, assigned_to=f.assigned_to,
            assignee_name=None, resolution_note=f.resolution_note,
            resolved_at=f.resolved_at, created_at=f.created_at,
        )
        for f in feedback_list
    ]


@router.patch("/platform/{feedback_id}", response_model=PlatformFeedbackRead)
async def update_platform_feedback(
    feedback_id: int,
    data: PlatformFeedbackUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Update platform feedback (admin)."""
    service = FeedbackService(db)
    try:
        feedback = await service.update_feedback(feedback_id, data)
        return PlatformFeedbackRead(
            id=feedback.id, user_id=feedback.user_id, user_name=None,
            feedback_type=feedback.feedback_type, category=feedback.category,
            subject=feedback.subject, description=feedback.description,
            screenshot_url=feedback.screenshot_url, status=feedback.status,
            priority=feedback.priority, assigned_to=feedback.assigned_to,
            assignee_name=None, resolution_note=feedback.resolution_note,
            resolved_at=feedback.resolved_at, created_at=feedback.created_at,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/platform/stats", response_model=FeedbackStats)
async def get_feedback_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get platform feedback statistics (admin)."""
    service = FeedbackService(db)
    return await service.get_feedback_stats()


# ============ NPS Surveys ============

@router.post("/nps/surveys", response_model=NPSSurveyRead)
async def create_nps_survey(
    data: NPSSurveyCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Create NPS survey (admin)."""
    service = FeedbackService(db)
    survey = await service.create_nps_survey(current_user.id, data)
    return {**survey.__dict__, "question": survey.question_ru}


@router.get("/nps/surveys", response_model=List[NPSSurveyRead])
async def get_nps_surveys(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get NPS surveys (admin)."""
    from sqlmodel import select
    from app.models.feedback import NPSSurvey

    result = await db.execute(
        select(NPSSurvey)
        .order_by(NPSSurvey.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    surveys = result.scalars().all()
    return [
        {**s.__dict__, "question": s.question_ru}
        for s in surveys
    ]


@router.get("/nps/surveys/{survey_id}", response_model=NPSSurveyDetail)
async def get_nps_survey(
    survey_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get NPS survey details (admin)."""
    from sqlmodel import select
    from app.models.feedback import NPSSurvey

    result = await db.execute(
        select(NPSSurvey).where(NPSSurvey.id == survey_id)
    )
    survey = result.scalar_one_or_none()
    if not survey:
        raise HTTPException(status_code=404, detail="Survey not found")

    total = survey.total_responses or 1
    return {
        **survey.__dict__,
        "question": survey.question_ru,
        "promoters_percent": round((survey.promoters_count / total) * 100, 1) if total > 0 else 0,
        "passives_percent": round((survey.passives_count / total) * 100, 1) if total > 0 else 0,
        "detractors_percent": round((survey.detractors_count / total) * 100, 1) if total > 0 else 0
    }


@router.get("/nps/surveys/{survey_id}/analytics", response_model=NPSAnalytics)
async def get_nps_analytics(
    survey_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get NPS analytics (admin)."""
    service = FeedbackService(db)
    try:
        return await service.get_nps_analytics(survey_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/nps/active")
async def get_active_nps_survey(
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get active NPS survey for current user."""
    service = FeedbackService(db)
    survey = await service.get_active_survey_for_user(current_user.id, language)
    if not survey:
        return {"survey": None}
    return {"survey": survey}


@router.post("/nps/surveys/{survey_id}/respond", response_model=NPSResponseRead)
async def submit_nps_response(
    survey_id: int,
    data: NPSResponseCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Submit NPS response."""
    service = FeedbackService(db)
    response = await service.submit_nps_response(survey_id, current_user.id, data)
    return {**response.__dict__, "store_name": None}


@router.get("/nps/surveys/{survey_id}/responses", response_model=List[NPSResponseRead])
async def get_nps_responses(
    survey_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get NPS responses (admin)."""
    from sqlmodel import select
    from app.models.feedback import NPSResponse

    result = await db.execute(
        select(NPSResponse)
        .where(NPSResponse.survey_id == survey_id)
        .order_by(NPSResponse.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    responses = result.scalars().all()
    return [
        {**r.__dict__, "store_name": None}
        for r in responses
    ]


# ============ Satisfaction Pulse ============

@router.post("/pulse", response_model=SatisfactionPulseRead)
async def submit_pulse(
    data: SatisfactionPulseCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Submit quick satisfaction pulse."""
    service = FeedbackService(db)
    pulse = await service.create_pulse(current_user.id, data)
    return pulse
