"""
Learning Paths endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from typing import Optional, List

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import Role, SystemRoles
from app.models.course import Course
from app.models.learning_path import LearningPathStatus
from app.services.learning_path_service import (
    LearningPathService,
    EnrollmentService,
    ProgressService,
)
from app.schemas.learning_path import (
    LearningPathCreate,
    LearningPathUpdate,
    LearningPathRead,
    LearningPathDetail,
    LearningPathListItem,
    LearningPathItemRead,
    LearningPathItemCreate,
    EnrollmentRead,
)
from app.schemas.common import PaginatedResponse, MessageResponse

router = APIRouter()


def get_path_service(session: AsyncSession = Depends(get_session)) -> LearningPathService:
    return LearningPathService(session)


def get_enrollment_service(
    session: AsyncSession = Depends(get_session),
) -> EnrollmentService:
    return EnrollmentService(session)


def get_progress_service(
    session: AsyncSession = Depends(get_session),
) -> ProgressService:
    return ProgressService(session)


@router.get("", response_model=PaginatedResponse[LearningPathListItem])
async def list_paths(
    path_service: LearningPathService = Depends(get_path_service),
    current_user: User = Depends(get_current_user_required),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: Optional[LearningPathStatus] = None,
    role_id: Optional[int] = None,
    search: Optional[str] = None,
):
    """List learning paths."""
    # Learners only see published paths
    if current_user.system_role not in [
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
    ]:
        status_filter = LearningPathStatus.PUBLISHED

    paths, total, course_counts = await path_service.list_paths(
        status=status_filter,
        role_id=role_id,
        search=search,
        limit=page_size,
        offset=(page - 1) * page_size
    )

    items = [LearningPathListItem(
        id=p.id,
        title_ru=p.title_ru,
        title_tj=p.title_tj,
        cover_url=p.cover_url,
        status=p.status,
        estimated_days=p.estimated_days,
        courses_count=course_counts.get(p.id, 0),
        is_mandatory=p.is_mandatory,
        created_at=p.created_at
    ) for p in paths]

    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.post("", response_model=LearningPathRead, status_code=status.HTTP_201_CREATED)
async def create_path(
    data: LearningPathCreate,
    path_service: LearningPathService = Depends(get_path_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
    )),
):
    """Create learning path."""
    items = [item.model_dump() for item in data.items] if data.items else []

    path = await path_service.create_path(
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        created_by=current_user.id,
        items=items,
        description_ru=data.description_ru,
        description_tj=data.description_tj,
        cover_url=data.cover_url,
        estimated_days=data.estimated_days,
        is_sequential=data.is_sequential,
        target_role_id=data.target_role_id,
        is_mandatory=data.is_mandatory,
        certificate_enabled=data.certificate_enabled
    )

    return LearningPathRead(
        **{k: v for k, v in path.__dict__.items() if not k.startswith('_')},
        courses_count=len(items)
    )


@router.get("/{path_id}", response_model=LearningPathDetail)
async def get_path(
    path_id: int,
    path_service: LearningPathService = Depends(get_path_service),
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session),
):
    """Get learning path details."""
    path = await path_service.get_path_with_items(path_id)
    if not path:
        raise HTTPException(status_code=404, detail="Траектория не найдена")

    # Check access
    if path.status != LearningPathStatus.PUBLISHED:
        if current_user.system_role not in [
            SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
        ]:
            raise HTTPException(status_code=403, detail="Нет доступа")

    # Get role name
    role_name = None
    if path.target_role_id:
        role_result = await session.execute(
            select(Role).where(Role.id == path.target_role_id)
        )
        role = role_result.scalar_one_or_none()
        if role:
            role_name = role.name_ru

    # Build items with course info
    items = []
    for item in path.items:
        course_result = await session.execute(
            select(Course).where(Course.id == item.course_id)
        )
        course = course_result.scalar_one_or_none()

        items.append(LearningPathItemRead(
            id=item.id,
            course_id=item.course_id,
            sort_order=item.sort_order,
            is_required=item.is_required,
            unlock_after_days=item.unlock_after_days,
            deadline_days=item.deadline_days,
            course_title_ru=course.title_ru if course else None,
            course_title_tj=course.title_tj if course else None,
            course_cover_url=course.cover_url if course else None,
            course_estimated_minutes=course.estimated_minutes if course else 0
        ))

    return LearningPathDetail(
        id=path.id,
        title_ru=path.title_ru,
        title_tj=path.title_tj,
        description_ru=path.description_ru,
        description_tj=path.description_tj,
        cover_url=path.cover_url,
        status=path.status,
        estimated_days=path.estimated_days,
        is_sequential=path.is_sequential,
        target_role_id=path.target_role_id,
        is_mandatory=path.is_mandatory,
        certificate_enabled=path.certificate_enabled,
        created_by=path.created_by,
        published_at=path.published_at,
        created_at=path.created_at,
        courses_count=len(items),
        items=items,
        target_role_name=role_name
    )


@router.post("/{path_id}/enroll", response_model=EnrollmentRead)
async def enroll_in_path(
    path_id: int,
    path_service: LearningPathService = Depends(get_path_service),
    enrollment_service: EnrollmentService = Depends(get_enrollment_service),
    current_user: User = Depends(get_current_user_required),
):
    """Self-enroll in a published learning path."""
    path = await path_service.get_path(path_id)
    if not path:
        raise HTTPException(status_code=404, detail="Траектория не найдена")

    if path.status != LearningPathStatus.PUBLISHED and current_user.system_role not in [
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
    ]:
        raise HTTPException(status_code=403, detail="Нет доступа")

    try:
        enrollment, is_new = await enrollment_service.enroll_user(
            user_id=current_user.id,
            learning_path_id=path_id,
            assigned_by=current_user.id,
            assignment_type="self",
            send_notification=False,
        )
        if not is_new:
            enrollment = await enrollment_service.update_enrollment_progress(
                enrollment.id
            )
        return EnrollmentRead.model_validate(enrollment)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{path_id}/courses/{course_id}/complete", response_model=MessageResponse)
async def complete_path_course(
    path_id: int,
    course_id: int,
    path_service: LearningPathService = Depends(get_path_service),
    progress_service: ProgressService = Depends(get_progress_service),
    current_user: User = Depends(get_current_user_required),
):
    """Mark a learning path course as completed for the current user."""
    path = await path_service.get_path(path_id)
    if not path:
        raise HTTPException(status_code=404, detail="Траектория не найдена")

    if path.status != LearningPathStatus.PUBLISHED and current_user.system_role not in [
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
    ]:
        raise HTTPException(status_code=403, detail="Нет доступа")

    try:
        result = await progress_service.complete_course_in_learning_path(
            user_id=current_user.id,
            learning_path_id=path_id,
            course_id=course_id,
        )
        return MessageResponse(success=True, message=result["message"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{path_id}", response_model=LearningPathRead)
async def update_path(
    path_id: int,
    data: LearningPathUpdate,
    path_service: LearningPathService = Depends(get_path_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
    )),
):
    """Update learning path."""
    path = await path_service.update_path(
        path_id=path_id,
        **data.model_dump(exclude_unset=True)
    )

    if not path:
        raise HTTPException(status_code=404, detail="Траектория не найдена")

    courses_count = len(path.items) if hasattr(path, 'items') and path.items else 0
    return LearningPathRead(
        **{k: v for k, v in path.__dict__.items() if not k.startswith('_')},
        courses_count=courses_count
    )


@router.post("/{path_id}/publish", response_model=MessageResponse)
async def publish_path(
    path_id: int,
    path_service: LearningPathService = Depends(get_path_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    )),
):
    """Publish learning path."""
    success, message = await path_service.publish_path(path_id, current_user.id)

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return MessageResponse(success=True, message=message)


@router.put("/{path_id}/items", response_model=MessageResponse)
async def update_path_items(
    path_id: int,
    items: List[LearningPathItemCreate],
    path_service: LearningPathService = Depends(get_path_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
    )),
):
    """Update learning path items."""
    path = await path_service.get_path(path_id)
    if not path:
        raise HTTPException(status_code=404, detail="Траектория не найдена")

    await path_service.update_path_items(
        path_id=path_id,
        items=[item.model_dump() for item in items]
    )

    return MessageResponse(success=True, message="Курсы обновлены")
