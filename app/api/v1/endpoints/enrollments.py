"""
Enrollment endpoints.
"""

from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from typing import Optional, List

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.learning_path import LearningPath, Enrollment, EnrollmentStatus
from app.services.learning_path_service import EnrollmentService
from app.schemas.learning_path import (
    EnrollmentCreate,
    BulkEnrollmentCreate,
    EnrollmentRead,
    EnrollmentDetail,
    MyEnrollmentRead,
)
from app.schemas.common import PaginatedResponse, MessageResponse
from app.utils.datetime_utils import utc_now

router = APIRouter()


def get_enrollment_service(session: AsyncSession = Depends(get_session)) -> EnrollmentService:
    return EnrollmentService(session)


@router.post("/assign", response_model=EnrollmentRead, status_code=status.HTTP_201_CREATED)
async def assign_enrollment(
    data: EnrollmentCreate,
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN, SystemRoles.STORE_ADMIN
    )),
):
    """Assign user to learning path."""
    try:
        enrollment, is_new = await enrollment_service.enroll_user(
            user_id=data.user_id,
            learning_path_id=data.learning_path_id,
            deadline_at=data.deadline_at,
            assigned_by=current_user.id,
            assignment_type="manual"
        )

        if not is_new:
            raise HTTPException(
                status_code=400,
                detail="Пользователь уже назначен на эту траекторию"
            )

        return EnrollmentRead.model_validate(enrollment)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/bulk-assign", response_model=dict)
async def bulk_assign(
    data: BulkEnrollmentCreate,
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
    )),
):
    """Bulk assign users to learning path."""
    enrolled, skipped = await enrollment_service.bulk_enroll(
        learning_path_id=data.learning_path_id,
        user_ids=data.user_ids,
        role_id=data.role_id,
        store_id=data.store_id,
        deadline_at=data.deadline_at,
        deadline_days=data.deadline_days,
        assigned_by=current_user.id,
        send_notification=data.send_notification
    )

    return {
        "success": True,
        "enrolled_count": enrolled,
        "skipped": skipped,
        "message": f"Назначено: {enrolled}, пропущено: {skipped}"
    }


@router.get("/my", response_model=List[MyEnrollmentRead])
async def get_my_enrollments(
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session),
    status_filter: Optional[EnrollmentStatus] = None,
):
    """Get current user's enrollments."""
    enrollments = await enrollment_service.get_user_enrollments(
        user_id=current_user.id,
        status=status_filter
    )

    result = []
    for e in enrollments:
        # Get learning path info
        path_result = await session.execute(
            select(LearningPath).where(LearningPath.id == e.learning_path_id)
        )
        path = path_result.scalar_one_or_none()

        days_remaining = None
        is_overdue = False
        if e.deadline_at:
            delta = e.deadline_at - utc_now()
            days_remaining = max(0, delta.days)
            is_overdue = delta.total_seconds() < 0

        # Find next incomplete course in learning path
        next_course_id = None
        next_course_title = None
        if path and e.status != EnrollmentStatus.COMPLETED:
            next_course_info = await enrollment_service.get_next_course(
                user_id=current_user.id,
                learning_path_id=e.learning_path_id
            )
            if next_course_info:
                next_course_id = next_course_info.get("course_id")
                next_course_title = next_course_info.get("title")

        result.append(MyEnrollmentRead(
            id=e.id,
            learning_path_id=e.learning_path_id,
            learning_path_title_ru=path.title_ru if path else "",
            learning_path_title_tj=path.title_tj if path else "",
            learning_path_cover_url=path.cover_url if path else None,
            status=e.status,
            progress_percent=e.progress_percent,
            completed_courses=e.completed_courses,
            total_courses=e.total_courses,
            deadline_at=e.deadline_at,
            days_remaining=days_remaining,
            is_overdue=is_overdue,
            next_course_id=next_course_id,
            next_course_title=next_course_title
        ))

    return result


@router.get("", response_model=PaginatedResponse[EnrollmentDetail])
async def list_enrollments(
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN, SystemRoles.STORE_ADMIN, SystemRoles.DIRECTOR
    )),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    learning_path_id: Optional[int] = None,
    user_id: Optional[int] = None,
    status_filter: Optional[EnrollmentStatus] = None,
    overdue_only: bool = False,
):
    """List enrollments (admin view)."""
    # Store admin/director only sees their store
    store_id = None
    if current_user.system_role in [SystemRoles.STORE_ADMIN, SystemRoles.DIRECTOR]:
        store_id = current_user.store_id

    enrollments, total = await enrollment_service.list_enrollments(
        learning_path_id=learning_path_id,
        user_id=user_id,
        status=status_filter,
        store_id=store_id,
        overdue_only=overdue_only,
        limit=page_size,
        offset=(page - 1) * page_size
    )

    items = []
    for e in enrollments:
        # Get user name
        user_result = await session.execute(
            select(User).where(User.id == e.user_id)
        )
        user = user_result.scalar_one_or_none()

        # Get path title
        path_result = await session.execute(
            select(LearningPath).where(LearningPath.id == e.learning_path_id)
        )
        path = path_result.scalar_one_or_none()

        days_remaining = None
        is_overdue = False
        if e.deadline_at:
            delta = e.deadline_at - utc_now()
            days_remaining = max(0, delta.days)
            is_overdue = delta.total_seconds() < 0

        items.append(EnrollmentDetail(
            id=e.id,
            user_id=e.user_id,
            learning_path_id=e.learning_path_id,
            status=e.status,
            progress_percent=e.progress_percent,
            completed_courses=e.completed_courses,
            total_courses=e.total_courses,
            assigned_at=e.assigned_at,
            started_at=e.started_at,
            deadline_at=e.deadline_at,
            completed_at=e.completed_at,
            assigned_by=e.assigned_by,
            assignment_type=e.assignment_type,
            user_name=user.full_name if user else None,
            learning_path_title=path.title_ru if path else None,
            days_remaining=days_remaining,
            is_overdue=is_overdue
        ))

    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.get("/{enrollment_id}", response_model=EnrollmentDetail)
async def get_enrollment(
    enrollment_id: int,
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get enrollment details."""
    enrollment = await enrollment_service.get_enrollment(enrollment_id)
    if not enrollment:
        raise HTTPException(status_code=404, detail="Назначение не найдено")

    # Check access
    if enrollment.user_id != current_user.id:
        if current_user.system_role not in [
            SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN, SystemRoles.STORE_ADMIN
        ]:
            raise HTTPException(status_code=403, detail="Нет доступа")

    # Get user name
    user_result = await session.execute(
        select(User).where(User.id == enrollment.user_id)
    )
    user = user_result.scalar_one_or_none()

    # Get path title
    path_result = await session.execute(
        select(LearningPath).where(LearningPath.id == enrollment.learning_path_id)
    )
    path = path_result.scalar_one_or_none()

    days_remaining = None
    is_overdue = False
    if enrollment.deadline_at:
        delta = enrollment.deadline_at - utc_now()
        days_remaining = max(0, delta.days)
        is_overdue = delta.total_seconds() < 0

    return EnrollmentDetail(
        id=enrollment.id,
        user_id=enrollment.user_id,
        learning_path_id=enrollment.learning_path_id,
        status=enrollment.status,
        progress_percent=enrollment.progress_percent,
        completed_courses=enrollment.completed_courses,
        total_courses=enrollment.total_courses,
        assigned_at=enrollment.assigned_at,
        started_at=enrollment.started_at,
        deadline_at=enrollment.deadline_at,
        completed_at=enrollment.completed_at,
        assigned_by=enrollment.assigned_by,
        assignment_type=enrollment.assignment_type,
        user_name=user.full_name if user else None,
        learning_path_title=path.title_ru if path else None,
        days_remaining=days_remaining,
        is_overdue=is_overdue
    )


@router.post("/{enrollment_id}/cancel", response_model=MessageResponse)
async def cancel_enrollment(
    enrollment_id: int,
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN, SystemRoles.STORE_ADMIN
    )),
):
    """Cancel enrollment."""
    success = await enrollment_service.cancel_enrollment(
        enrollment_id=enrollment_id,
        cancelled_by=current_user.id
    )

    if not success:
        raise HTTPException(status_code=404, detail="Назначение не найдено")

    return MessageResponse(success=True, message="Назначение отменено")


# ============ Bulk Operations ============

MAX_BULK_SIZE = 100


@router.post("/bulk-cancel", response_model=dict)
async def bulk_cancel_enrollments(
    enrollment_ids: list[int],
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
    )),
):
    """
    Bulk cancel multiple enrollments.
    Max 100 at a time.
    """
    if len(enrollment_ids) > MAX_BULK_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Максимум {MAX_BULK_SIZE} назначений за раз"
        )

    if len(enrollment_ids) == 0:
        raise HTTPException(status_code=400, detail="Список назначений пуст")

    cancelled_count = 0
    for enrollment_id in enrollment_ids:
        success = await enrollment_service.cancel_enrollment(
            enrollment_id=enrollment_id,
            cancelled_by=current_user.id
        )
        if success:
            cancelled_count += 1

    return {
        "success": True,
        "cancelled_count": cancelled_count,
        "message": f"Отменено {cancelled_count} назначений"
    }


@router.post("/bulk-extend", response_model=dict)
async def bulk_extend_deadline(
    enrollment_ids: list[int],
    extend_days: int = Query(..., ge=1, le=365, description="Количество дней для продления"),
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
    )),
):
    """
    Bulk extend deadline for multiple enrollments.
    Max 100 at a time.
    """
    if len(enrollment_ids) > MAX_BULK_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Максимум {MAX_BULK_SIZE} назначений за раз"
        )

    if len(enrollment_ids) == 0:
        raise HTTPException(status_code=400, detail="Список назначений пуст")

    extended_count = 0
    for enrollment_id in enrollment_ids:
        success = await enrollment_service.extend_deadline(
            enrollment_id=enrollment_id,
            extend_days=extend_days,
            extended_by=current_user.id
        )
        if success:
            extended_count += 1

    return {
        "success": True,
        "extended_count": extended_count,
        "extend_days": extend_days,
        "message": f"Продлено {extended_count} назначений на {extend_days} дней"
    }


@router.post("/bulk-reassign", response_model=dict)
async def bulk_reassign_path(
    enrollment_ids: list[int],
    new_learning_path_id: int,
    keep_deadline: bool = True,
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    )),
):
    """
    Bulk reassign enrollments to a different learning path.
    Max 100 at a time. Cancels old enrollments and creates new ones.
    """
    if len(enrollment_ids) > MAX_BULK_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Максимум {MAX_BULK_SIZE} назначений за раз"
        )

    if len(enrollment_ids) == 0:
        raise HTTPException(status_code=400, detail="Список назначений пуст")

    # Check new learning path exists
    path_result = await session.execute(
        select(LearningPath).where(LearningPath.id == new_learning_path_id)
    )
    new_path = path_result.scalar_one_or_none()
    if not new_path:
        raise HTTPException(status_code=404, detail="Траектория не найдена")

    reassigned_count = 0
    for enrollment_id in enrollment_ids:
        enrollment = await enrollment_service.get_enrollment(enrollment_id)
        if not enrollment:
            continue

        # Cancel old enrollment
        await enrollment_service.cancel_enrollment(
            enrollment_id=enrollment_id,
            cancelled_by=current_user.id
        )

        # Create new enrollment
        deadline = enrollment.deadline_at if keep_deadline else None
        new_enrollment, _ = await enrollment_service.enroll_user(
            user_id=enrollment.user_id,
            learning_path_id=new_learning_path_id,
            deadline_at=deadline,
            assigned_by=current_user.id,
            assignment_type="reassigned"
        )
        if new_enrollment:
            reassigned_count += 1

    return {
        "success": True,
        "reassigned_count": reassigned_count,
        "new_learning_path_title": new_path.title_ru,
        "message": f"Переназначено {reassigned_count} на '{new_path.title_ru}'"
    }
