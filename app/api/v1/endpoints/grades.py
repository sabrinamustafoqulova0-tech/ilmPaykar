"""
Gradebook endpoints.
"""

import json
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.course import Course
from app.models.role import SystemRoles
from app.models.user import User
from app.schemas.grades import (
    AcademicLeaderboardEntry,
    AcademicLeaderboardResponse,
    CourseGradeParticipantRead,
    DailyGradeCreate,
    DailyGradeRead,
    GradebookEntryRead,
    ManualGradeCreate,
    ManualGradeUpdate,
    UserDailyGradesResponse,
    UserCourseGradeRead,
    UserGradebookResponse,
    UserGradeSummaryRead,
)
from app.services.gradebook_service import GradebookService
from app.utils.datetime_utils import utc_now

router = APIRouter()


def get_gradebook_service(session: AsyncSession = Depends(get_session)) -> GradebookService:
    return GradebookService(session)


def _serialize_entry(entry: Any) -> GradebookEntryRead:
    return GradebookEntryRead(
        id=entry.id,
        user_id=entry.user_id,
        course_id=entry.course_id,
        course_module_id=entry.course_module_id,
        source_type=entry.source_type,
        source_id=entry.source_id,
        attempt_id=entry.attempt_id,
        submission_id=entry.submission_id,
        earned_points=entry.earned_points,
        max_points=entry.max_points,
        score_percent=entry.score_percent,
        weight=entry.weight,
        passed=entry.passed,
        is_final=entry.is_final,
        graded_by=entry.graded_by,
        graded_at=entry.graded_at,
        metadata=json.loads(entry.metadata_json) if entry.metadata_json else None,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


def _serialize_daily_entry(
    entry: Any,
    *,
    course_title_ru: Optional[str] = None,
    course_title_tj: Optional[str] = None,
) -> DailyGradeRead:
    return DailyGradeRead(
        id=entry.id,
        user_id=entry.user_id,
        course_id=entry.course_id,
        course_title_ru=course_title_ru,
        course_title_tj=course_title_tj,
        grade_value=entry.grade_value,
        grade_date=entry.grade_date,
        note=entry.note,
        graded_by=entry.graded_by,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


def _parse_csv_positive_ints(raw_value: str, field_name: str) -> list[int]:
    values: list[int] = []
    seen: set[int] = set()

    for chunk in raw_value.split(","):
        item = chunk.strip()
        if not item:
            continue
        try:
            value = int(item)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field_name} must contain only integers",
            ) from exc
        if value <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field_name} must contain only positive integers",
            )
        if value not in seen:
            seen.add(value)
            values.append(value)

    if not values:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{field_name} is required",
        )

    return values


@router.get("/me", response_model=UserGradebookResponse)
async def get_my_grades(
    course_id: Optional[int] = None,
    final_only: bool = Query(False),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's academic grades."""
    summary = await gradebook_service.get_user_grade_summary(
        user_id=current_user.id,
        course_id=course_id,
    )
    entries = await gradebook_service.get_user_gradebook(
        user_id=current_user.id,
        course_id=course_id,
        final_only=final_only,
        limit=limit,
        offset=offset,
    )
    return UserGradebookResponse(
        user_id=current_user.id,
        entries=[_serialize_entry(entry) for entry in entries],
        **summary,
    )


@router.get("/me/courses", response_model=list[UserCourseGradeRead])
async def get_my_course_grades(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's per-course grade summaries."""
    items = await gradebook_service.get_user_course_grades(
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    return [UserCourseGradeRead(**item) for item in items]


@router.get("/me/daily", response_model=UserDailyGradesResponse)
async def get_my_daily_grades(
    date_value: date = Query(..., alias="date"),
    course_id: Optional[int] = None,
    only_days_with_activity: bool = Query(False),
    only_days_with_grades: bool = Query(False),
    available_dates_limit: int = Query(90, ge=1, le=365),
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's daily grades and course activity for a day."""
    report = await gradebook_service.get_user_daily_grade_report(
        user_id=current_user.id,
        target_date=date_value,
        course_id=course_id,
        only_days_with_activity=only_days_with_activity,
        only_days_with_grades=only_days_with_grades,
        available_dates_limit=available_dates_limit,
    )
    return UserDailyGradesResponse(**report)


@router.get("/summaries", response_model=list[UserGradeSummaryRead])
async def get_user_grade_summaries(
    user_ids: str = Query(..., min_length=1),
    course_id: Optional[int] = None,
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
            SystemRoles.STORE_ADMIN,
            SystemRoles.DIRECTOR,
        )
    ),
):
    """Get aggregated academic summaries for multiple learners."""
    parsed_user_ids = _parse_csv_positive_ints(user_ids, "user_ids")
    items = await gradebook_service.get_user_grade_summaries(
        user_ids=parsed_user_ids,
        course_id=course_id,
    )
    return [UserGradeSummaryRead(**item) for item in items]


@router.get("/users/{user_id}", response_model=UserGradebookResponse)
async def get_user_grades(
    user_id: int,
    course_id: Optional[int] = None,
    final_only: bool = Query(False),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
            SystemRoles.STORE_ADMIN,
            SystemRoles.DIRECTOR,
        )
    ),
):
    """Get gradebook for a specific user (admin roles)."""
    summary = await gradebook_service.get_user_grade_summary(
        user_id=user_id,
        course_id=course_id,
    )
    entries = await gradebook_service.get_user_gradebook(
        user_id=user_id,
        course_id=course_id,
        final_only=final_only,
        limit=limit,
        offset=offset,
    )
    return UserGradebookResponse(
        user_id=user_id,
        entries=[_serialize_entry(entry) for entry in entries],
        **summary,
    )


@router.get("/users/{user_id}/daily", response_model=UserDailyGradesResponse)
async def get_user_daily_grades(
    user_id: int,
    date_value: date = Query(..., alias="date"),
    course_id: Optional[int] = None,
    only_days_with_activity: bool = Query(False),
    only_days_with_grades: bool = Query(False),
    available_dates_limit: int = Query(90, ge=1, le=365),
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
            SystemRoles.STORE_ADMIN,
            SystemRoles.DIRECTOR,
        )
    ),
):
    """Get one learner's daily grades and activity for a day."""
    report = await gradebook_service.get_user_daily_grade_report(
        user_id=user_id,
        target_date=date_value,
        course_id=course_id,
        only_days_with_activity=only_days_with_activity,
        only_days_with_grades=only_days_with_grades,
        available_dates_limit=available_dates_limit,
    )
    return UserDailyGradesResponse(**report)


@router.get("/leaderboard", response_model=AcademicLeaderboardResponse)
async def get_academic_leaderboard(
    period: str = Query("all_time", pattern="^(daily|weekly|monthly|all_time)$"),
    scope: str = Query("global", pattern="^(global|store)$"),
    limit: int = Query(50, ge=1, le=100),
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get academic leaderboard based on course scores."""
    scope_id = current_user.store_id if scope == "store" else None
    entries = await gradebook_service.get_academic_leaderboard(
        scope=scope,
        scope_id=scope_id,
        period=period,
        limit=limit,
    )
    return AcademicLeaderboardResponse(
        period=period,
        scope=scope,
        scope_id=scope_id,
        entries=[AcademicLeaderboardEntry(**entry) for entry in entries],
        computed_at=utc_now(),
    )


@router.get("/courses/{course_id}", response_model=list[CourseGradeParticipantRead])
async def get_course_gradebook(
    course_id: int,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
            SystemRoles.STORE_ADMIN,
            SystemRoles.DIRECTOR,
        )
    ),
):
    """Get per-user gradebook summary for a course."""
    items = await gradebook_service.get_course_gradebook(
        course_id=course_id,
        limit=limit,
        offset=offset,
        sort_by="recent",
    )
    return [CourseGradeParticipantRead(**item) for item in items]


@router.get("/courses/{course_id}/users/{user_id}", response_model=UserGradebookResponse)
async def get_course_user_grades(
    course_id: int,
    user_id: int,
    final_only: bool = Query(False),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
            SystemRoles.STORE_ADMIN,
            SystemRoles.DIRECTOR,
        )
    ),
):
    """Get one learner's gradebook within a course."""
    summary = await gradebook_service.get_user_grade_summary(
        user_id=user_id,
        course_id=course_id,
    )
    entries = await gradebook_service.get_user_gradebook(
        user_id=user_id,
        course_id=course_id,
        final_only=final_only,
        limit=limit,
        offset=offset,
    )
    return UserGradebookResponse(
        user_id=user_id,
        entries=[_serialize_entry(entry) for entry in entries],
        **summary,
    )


@router.get("/courses/{course_id}/leaderboard", response_model=AcademicLeaderboardResponse)
async def get_course_leaderboard(
    course_id: int,
    period: str = Query("all_time", pattern="^(daily|weekly|monthly|all_time)$"),
    scope: str = Query("global", pattern="^(global|store)$"),
    limit: int = Query(50, ge=1, le=100),
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get academic leaderboard for a specific course."""
    scope_id = current_user.store_id if scope == "store" else None
    entries = await gradebook_service.get_academic_leaderboard(
        scope=scope,
        scope_id=scope_id,
        period=period,
        course_id=course_id,
        limit=limit,
    )
    return AcademicLeaderboardResponse(
        period=period,
        scope=scope,
        scope_id=scope_id,
        entries=[AcademicLeaderboardEntry(**entry) for entry in entries],
        computed_at=utc_now(),
    )


@router.post(
    "/manual",
    response_model=GradebookEntryRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_manual_grade(
    payload: ManualGradeCreate,
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
            SystemRoles.STORE_ADMIN,
            SystemRoles.DIRECTOR,
        )
    ),
):
    """Create a manual academic grade."""
    try:
        entry = await gradebook_service.set_manual_grade(
            user_id=payload.user_id,
            course_id=payload.course_id,
            course_module_id=payload.course_module_id,
            score_percent=payload.score_percent,
            graded_by=current_user.id,
            source_id=payload.source_id,
            passed=payload.passed,
            weight=payload.weight,
            metadata=payload.metadata,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return _serialize_entry(entry)


@router.patch(
    "/manual/{entry_id}",
    response_model=GradebookEntryRead,
)
async def update_manual_grade(
    entry_id: int,
    payload: ManualGradeUpdate,
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
            SystemRoles.STORE_ADMIN,
            SystemRoles.DIRECTOR,
        )
    ),
):
    """Update an existing manual academic grade."""
    try:
        entry = await gradebook_service.update_manual_grade(
            entry_id,
            course_id=payload.course_id,
            course_module_id=payload.course_module_id,
            score_percent=payload.score_percent,
            graded_by=current_user.id,
            source_id=payload.source_id,
            passed=payload.passed,
            weight=payload.weight,
            metadata=payload.metadata,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return _serialize_entry(entry)


@router.post(
    "/daily",
    response_model=DailyGradeRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_daily_grade(
    payload: DailyGradeCreate,
    gradebook_service: GradebookService = Depends(get_gradebook_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
            SystemRoles.STORE_ADMIN,
            SystemRoles.DIRECTOR,
        )
    ),
):
    """Create or update a learner's daily 1-5 grade."""
    try:
        entry = await gradebook_service.set_daily_grade(
            user_id=payload.user_id,
            course_id=payload.course_id,
            grade_value=payload.grade_value,
            grade_date=payload.grade_date,
            graded_by=current_user.id,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    course_result = await gradebook_service.session.execute(
        select(Course).where(Course.id == entry.course_id)
    )
    course = course_result.scalar_one_or_none()
    return _serialize_daily_entry(
        entry,
        course_title_ru=course.title_ru if course else None,
        course_title_tj=course.title_tj if course else None,
    )
