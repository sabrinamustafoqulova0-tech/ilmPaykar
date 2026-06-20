"""
Analytics and reporting endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional

from app.core.database import get_session
from app.core.security import get_current_user_required, require_permission
from app.models.user import User
from app.models.role import Permissions
from app.services.analytics_service import AnalyticsService, ReportService
from app.schemas.analytics import (
    DashboardStats, DashboardTrends, StoreStats, LeaderboardEntry,
    CourseAnalytics, ReportRequestCreate, ReportRequestRead,
)
from app.schemas.common import MessageResponse

router = APIRouter()


# ============ Dashboard ============

@router.get("/dashboard", response_model=DashboardStats)
async def get_dashboard_stats(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Get main dashboard statistics."""
    service = AnalyticsService(session)
    return await service.get_dashboard_stats()


@router.get("/dashboard/trends", response_model=DashboardTrends)
async def get_dashboard_trends(
    days: int = 30,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Get dashboard trend charts data."""
    if days > 90:
        days = 90
    service = AnalyticsService(session)
    return await service.get_dashboard_trends(days)


@router.get("/stores", response_model=List[StoreStats])
async def get_store_stats(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Get statistics per store."""
    service = AnalyticsService(session)
    return await service.get_store_stats()


@router.get("/leaderboard", response_model=List[LeaderboardEntry])
async def get_leaderboard(
    store_id: int = None,
    limit: int = 10,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get user leaderboard."""
    if limit > 100:
        limit = 100
    service = AnalyticsService(session)
    return await service.get_leaderboard(store_id, limit)


# ============ Course Analytics ============

@router.get("/courses/{course_id}", response_model=CourseAnalytics)
async def get_course_analytics(
    course_id: int,
    store_id: Optional[int] = None,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Get analytics for a specific course."""
    service = AnalyticsService(session)
    try:
        return await service.get_course_analytics(course_id, store_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ============ Reports ============

@router.post("/reports", response_model=ReportRequestRead)
async def request_report(
    data: ReportRequestCreate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Request report generation."""
    service = ReportService(session)
    request = await service.create_report_request(data, current_user.id)

    # Generate report in background
    # Note: In production, use Celery or similar for background tasks
    # background_tasks.add_task(service.generate_report, request.id)

    return ReportRequestRead.model_validate(request)


@router.get("/reports", response_model=List[ReportRequestRead])
async def get_my_reports(
    skip: int = 0,
    limit: int = 20,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Get current user's report requests."""
    service = ReportService(session)
    reports = await service.get_user_reports(current_user.id, skip, limit)
    return [ReportRequestRead.model_validate(r) for r in reports]


@router.get("/reports/{report_id}", response_model=ReportRequestRead)
async def get_report(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Get report request by ID."""
    service = ReportService(session)
    report = await service.get_report_request(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Отчет не найден")
    return ReportRequestRead.model_validate(report)


@router.post("/reports/{report_id}/generate", response_model=ReportRequestRead)
async def generate_report(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Manually trigger report generation."""
    service = ReportService(session)
    try:
        report = await service.generate_report(report_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return ReportRequestRead.model_validate(report)


# ============ Learning Funnel ============

@router.get("/funnel/course/{course_id}")
async def get_course_funnel(
    course_id: int,
    store_id: Optional[int] = None,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """
    Get learning funnel for a specific course.
    Shows drop-off rates at each stage: enrolled -> started -> modules -> completed.
    """
    service = AnalyticsService(session)
    return await service.get_course_funnel(course_id, store_id)


@router.get("/funnel/global")
async def get_global_funnel(
    store_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """
    Get global learning funnel across all courses.
    Shows conversion rates at each stage.
    """
    from datetime import datetime

    parsed_from = None
    parsed_to = None
    if date_from:
        parsed_from = datetime.fromisoformat(date_from)
    if date_to:
        parsed_to = datetime.fromisoformat(date_to)

    service = AnalyticsService(session)
    return await service.get_global_learning_funnel(
        store_id=store_id,
        date_from=parsed_from,
        date_to=parsed_to
    )


@router.get("/funnel/course/{course_id}/drop-off")
async def get_module_drop_off(
    course_id: int,
    store_id: Optional[int] = None,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """
    Get detailed drop-off analysis for each module in a course.
    Identifies problem areas where users abandon the course.
    """
    service = AnalyticsService(session)
    return await service.get_module_drop_off_analysis(course_id, store_id)


@router.get("/cohort")
async def get_cohort_analysis(
    cohort_type: str = "enrollment_month",
    course_id: Optional[int] = None,
    store_id: Optional[int] = None,
    months_back: int = 6,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """
    Get cohort analysis showing retention over time.
    Groups users by enrollment date and tracks completion rates.
    """
    if months_back > 12:
        months_back = 12

    service = AnalyticsService(session)
    return await service.get_cohort_analysis(
        cohort_type=cohort_type,
        course_id=course_id,
        months_back=months_back,
        store_id=store_id,
    )
