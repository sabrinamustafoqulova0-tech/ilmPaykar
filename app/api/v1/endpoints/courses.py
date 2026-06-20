"""
Course management endpoints.
"""

import json
import logging
import uuid
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from typing import Any, Optional, List
from datetime import datetime
from pydantic import BaseModel

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.course import CourseStatus, ModuleType, CourseCategory

logger = logging.getLogger(__name__)


def safe_json_loads(data: Optional[str], default=None):
    """Safely parse JSON string, return default on error."""
    if not data:
        return default
    try:
        return json.loads(data)
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(f"Failed to parse JSON: {e}")
        return default


from app.schemas.course import (
    CourseCreate,
    CourseUpdate,
    CourseRead,
    CourseListItem,
    CourseDetail,
    ModuleCreate,
    ModuleUpdate,
    ModuleRead,
    ModuleReorder,
    CategoryRead,
    CategoryCreate,
    CourseCloneRequest,
    CourseCloneResponse,
    CourseVersionRead,
    CourseVersionsResponse,
    RollbackResponse,
    FacetedSearchRequest,
    FacetedSearchResponse,
    SearchFacets,
    FacetValue,
)
from app.schemas.common import PaginatedResponse, MessageResponse

router = APIRouter()


def get_course_service(session: AsyncSession = Depends(get_session)) -> Any:
    from app.services.course_service import CourseService

    return CourseService(session)


# Course endpoints


@router.get("", response_model=PaginatedResponse[CourseListItem])
async def list_courses(
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(get_current_user_required),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: Optional[CourseStatus] = None,
    category_id: Optional[int] = None,
    search: Optional[str] = None,
):
    """
    List courses.
    Admin sees all, learners see only published.
    """
    # Learners can only see published courses
    is_admin = current_user.system_role in [
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN,
    ]
    if not is_admin:
        status_filter = CourseStatus.PUBLISHED

    courses, total = await course_service.list_courses(
        status=status_filter,
        category_id=category_id,
        search=search,
        limit=page_size,
        offset=(page - 1) * page_size,
        user_role_id=current_user.role_id if not is_admin else None,
        user_store_id=current_user.store_id if not is_admin else None,
    )

    items = []
    for course in courses:
        items.append(
            CourseListItem(
                id=course.id,
                title_ru=course.title_ru,
                title_tj=course.title_tj,
                short_description_ru=course.short_description_ru,
                cover_url=course.cover_url,
                course_type=course.course_type,
                status=course.status,
                estimated_minutes=course.estimated_minutes,
                modules_count=getattr(course, "modules_count", 0),
                created_at=course.created_at,
            )
        )

    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=items, total=total, page=page, page_size=page_size, pages=pages
    )


@router.post("/search/faceted", response_model=FacetedSearchResponse)
async def faceted_search(
    data: FacetedSearchRequest,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(get_current_user_required),
):
    """
    Faceted search for courses.
    Returns courses matching filters with available facets for further refinement.
    """
    # Learners can only see published courses
    is_admin = current_user.system_role in [
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN,
    ]

    if not is_admin:
        # Force published status for non-admins
        data.statuses = ["published"]

    result = await course_service.faceted_search(
        query=data.query,
        category_ids=data.category_ids,
        course_types=data.course_types,
        statuses=data.statuses,
        tags=data.tags,
        duration_min=data.duration_min,
        duration_max=data.duration_max,
        store_ids=data.store_ids,
        sort_by=data.sort_by,
        sort_order=data.sort_order,
        page=data.page,
        page_size=data.page_size,
        user_role_id=current_user.role_id if not is_admin else None,
        user_store_id=current_user.store_id if not is_admin else None,
    )

    items = []
    for course in result["courses"]:
        items.append(
            CourseListItem(
                id=course.id,
                title_ru=course.title_ru,
                title_tj=course.title_tj,
                short_description_ru=course.short_description_ru,
                cover_url=course.cover_url,
                course_type=course.course_type,
                status=course.status,
                estimated_minutes=course.estimated_minutes,
                modules_count=getattr(course, "modules_count", 0),
                created_at=course.created_at,
            )
        )

    # Build facets
    facets = SearchFacets(
        categories=[
            FacetValue(
                value=str(f["id"]),
                label_ru=f["name_ru"],
                label_tj=f.get("name_tj"),
                count=f["count"],
            )
            for f in result.get("facets", {}).get("categories", [])
        ],
        course_types=[
            FacetValue(
                value=f["value"],
                label_ru=f["label"],
                label_tj=f["label"],
                count=f["count"],
            )
            for f in result.get("facets", {}).get("course_types", [])
        ],
        statuses=[
            FacetValue(
                value=f["value"],
                label_ru=f["label"],
                label_tj=f["label"],
                count=f["count"],
            )
            for f in result.get("facets", {}).get("statuses", [])
        ],
        tags=[
            FacetValue(
                value=f["value"],
                label_ru=f["value"],
                label_tj=f["value"],
                count=f["count"],
            )
            for f in result.get("facets", {}).get("tags", [])
        ],
        duration_ranges=[
            FacetValue(
                value=f["value"],
                label_ru=f["label"],
                label_tj=f["label"],
                count=f["count"],
            )
            for f in result.get("facets", {}).get("duration_ranges", [])
        ],
        stores=[
            FacetValue(
                value=str(f["id"]),
                label_ru=f["name"],
                label_tj=f.get("name"),
                count=f["count"],
            )
            for f in result.get("facets", {}).get("stores", [])
        ],
    )

    total = result["total"]
    pages = (total + data.page_size - 1) // data.page_size

    return FacetedSearchResponse(
        items=items,
        total=total,
        page=data.page,
        page_size=data.page_size,
        pages=pages,
        facets=facets,
        query=data.query,
        applied_filters={
            "category_ids": data.category_ids,
            "course_types": data.course_types,
            "statuses": data.statuses,
            "tags": data.tags,
            "duration_min": data.duration_min,
            "duration_max": data.duration_max,
            "store_ids": data.store_ids,
        },
    )


@router.post("", response_model=CourseRead, status_code=status.HTTP_201_CREATED)
async def create_course(
    data: CourseCreate,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Create new course (draft)."""
    course = await course_service.create_course(
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        created_by=current_user.id,
        **data.model_dump(exclude={"title_ru", "title_tj"}),
    )

    return CourseRead(**course.__dict__, modules_count=0)


@router.get("/{course_id}", response_model=CourseDetail)
async def get_course(
    course_id: int,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session),
):
    """Get course details with modules."""
    course = await course_service.get_course_with_modules(course_id)

    if not course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    # Check access
    if course.status != CourseStatus.PUBLISHED:
        if current_user.system_role not in [
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
        ]:
            raise HTTPException(status_code=403, detail="Нет доступа к этому курсу")

    # Get creator name
    creator_name = None
    if course.created_by:
        result = await session.execute(select(User).where(User.id == course.created_by))
        creator = result.scalar_one_or_none()
        if creator:
            creator_name = creator.full_name

    # Get category name
    category_name = None
    if course.category_id:
        result = await session.execute(
            select(CourseCategory).where(CourseCategory.id == course.category_id)
        )
        category = result.scalar_one_or_none()
        if category:
            category_name = category.name_ru

    modules = [ModuleRead.model_validate(m) for m in course.modules]

    return CourseDetail(
        id=course.id,
        title_ru=course.title_ru,
        title_tj=course.title_tj,
        description_ru=course.description_ru,
        description_tj=course.description_tj,
        short_description_ru=course.short_description_ru,
        short_description_tj=course.short_description_tj,
        cover_url=course.cover_url,
        course_type=course.course_type,
        status=course.status,
        estimated_minutes=course.estimated_minutes,
        version=course.version,
        completion_threshold=course.completion_threshold,
        completion_points=course.completion_points,
        certificate_enabled=course.certificate_enabled,
        category_id=course.category_id,
        is_public=course.is_public,
        created_by=course.created_by,
        published_at=course.published_at,
        created_at=course.created_at,
        updated_at=course.updated_at,
        modules_count=len(modules),
        modules=modules,
        creator_name=creator_name,
        category_name=category_name,
    )


@router.patch("/{course_id}", response_model=CourseRead)
async def update_course(
    course_id: int,
    data: CourseUpdate,
    session: AsyncSession = Depends(get_session),
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Update course."""
    course = await course_service.update_course(
        course_id=course_id,
        updated_by=current_user.id,
        **data.model_dump(exclude_unset=True),
    )

    if not course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    from app.models.course import CourseModule
    from sqlalchemy import func

    count_result = await session.execute(
        select(func.count()).where(CourseModule.course_id == course_id)
    )
    modules_count = count_result.scalar() or 0

    return CourseRead(**course.__dict__, modules_count=modules_count)


@router.post("/{course_id}/publish", response_model=MessageResponse)
async def publish_course(
    course_id: int,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Publish course."""
    success, message = await course_service.publish_course(
        course_id=course_id, published_by=current_user.id
    )

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return MessageResponse(success=True, message=message)


@router.post("/{course_id}/archive", response_model=MessageResponse)
async def archive_course(
    course_id: int,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Archive course."""
    success, message = await course_service.archive_course(
        course_id=course_id, archived_by=current_user.id
    )

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return MessageResponse(success=True, message=message)


@router.delete("/{course_id}", response_model=MessageResponse)
async def delete_course(
    course_id: int,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
        )
    ),
):
    """Delete course (sys_admin only). Removes course and all its modules."""
    course = await course_service.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    success = await course_service.delete_course(course_id)
    if not success:
        raise HTTPException(status_code=400, detail="Не удалось удалить курс")

    return MessageResponse(success=True, message="Курс удалён")


@router.post("/{course_id}/clone", response_model=CourseCloneResponse)
async def clone_course(
    course_id: int,
    data: CourseCloneRequest = None,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """
    Clone a course with all its modules.

    Creates a new draft course with all modules from the source course.
    Content items (videos, SCORM packages, etc.) are reused, not copied.
    """
    # Handle case when no body is provided
    new_title_ru = data.new_title_ru if data else None
    new_title_tj = data.new_title_tj if data else None

    new_course, modules_cloned = await course_service.clone_course(
        course_id=course_id,
        user_id=current_user.id,
        new_title_ru=new_title_ru,
        new_title_tj=new_title_tj,
    )

    if not new_course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    return CourseCloneResponse(
        success=True,
        message="Курс успешно клонирован",
        original_course_id=course_id,
        new_course_id=new_course.id,
        modules_cloned=modules_cloned,
    )


# Version endpoints


@router.get("/{course_id}/versions", response_model=CourseVersionsResponse)
async def get_course_versions(
    course_id: int,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """
    Get version history for a course.

    Returns list of versions with summary information.
    """
    course = await course_service.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    versions = await course_service.get_course_versions(course_id)

    version_reads = []
    for v in versions:
        modules_data = safe_json_loads(v.modules_snapshot, [])
        modules_count = len(modules_data)

        version_reads.append(
            CourseVersionRead(
                id=v.id,
                course_id=v.course_id,
                version=v.version,
                title_ru=v.title_ru,
                title_tj=v.title_tj,
                change_summary=v.change_summary,
                changed_by=v.changed_by,
                changed_at=v.changed_at,
                modules_count=modules_count,
            )
        )

    return CourseVersionsResponse(
        course_id=course_id, current_version=course.version, versions=version_reads
    )


@router.post("/{course_id}/versions", response_model=CourseVersionRead)
async def create_version_snapshot(
    course_id: int,
    change_summary: str = None,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """
    Manually create a version snapshot of the current course state.

    Useful before making significant changes.
    """
    course = await course_service.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    version = await course_service.create_version_snapshot(
        course_id=course_id,
        user_id=current_user.id,
        change_summary=change_summary or "Ручной снимок версии",
    )

    if not version:
        raise HTTPException(status_code=500, detail="Не удалось создать версию")

    modules_data = safe_json_loads(version.modules_snapshot, [])
    modules_count = len(modules_data)

    return CourseVersionRead(
        id=version.id,
        course_id=version.course_id,
        version=version.version,
        title_ru=version.title_ru,
        title_tj=version.title_tj,
        change_summary=version.change_summary,
        changed_by=version.changed_by,
        changed_at=version.changed_at,
        modules_count=modules_count,
    )


@router.post("/{course_id}/rollback/{version}", response_model=RollbackResponse)
async def rollback_course(
    course_id: int,
    version: int,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """
    Rollback course to a specific version.

    Creates a new version with the state from the target version.
    The current state is saved as a version before rollback.
    """
    success, message, new_version = await course_service.rollback_to_version(
        course_id=course_id, target_version=version, user_id=current_user.id
    )

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return RollbackResponse(
        success=True,
        message=message,
        course_id=course_id,
        rolled_back_to_version=version,
        new_version=new_version,
    )


# Module endpoints


@router.post(
    "/{course_id}/modules",
    response_model=ModuleRead,
    status_code=status.HTTP_201_CREATED,
)
async def add_module(
    course_id: int,
    data: ModuleCreate,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Add module to course."""
    # Check course exists
    course = await course_service.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    module = await course_service.add_module(
        course_id=course_id,
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        activity_key=data.activity_key,
        module_type=data.module_type,
        **data.model_dump(exclude={"title_ru", "title_tj", "activity_key", "module_type"}),
    )

    return ModuleRead.model_validate(module)


@router.patch("/{course_id}/modules/{module_id}", response_model=ModuleRead)
async def update_module(
    course_id: int,
    module_id: int,
    data: ModuleUpdate,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Update module."""
    module = await course_service.update_module(
        module_id=module_id, **data.model_dump(exclude_unset=True)
    )

    if not module:
        raise HTTPException(status_code=404, detail="Модуль не найден")

    return ModuleRead.model_validate(module)


@router.delete("/{course_id}/modules/{module_id}", response_model=MessageResponse)
async def delete_module(
    course_id: int,
    module_id: int,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Delete module."""
    success = await course_service.delete_module(module_id, course_id=course_id)

    if not success:
        raise HTTPException(status_code=404, detail="Модуль не найден")

    return MessageResponse(success=True, message="Модуль удалён")


@router.post("/{course_id}/modules/reorder", response_model=MessageResponse)
async def reorder_modules(
    course_id: int,
    data: ModuleReorder,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Reorder modules."""
    course = await course_service.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    await course_service.reorder_modules(course_id, data.module_ids)
    return MessageResponse(success=True, message="Порядок модулей обновлён")


# Cover image upload


@router.post("/{course_id}/cover")
async def upload_course_cover(
    course_id: int,
    file: UploadFile = File(...),
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Upload course cover image."""
    from app.core.storage import storage_service

    course = await course_service.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл слишком большой (макс. 5MB)",
        )

    ext = file.filename.rsplit(".", 1)[-1] if "." in file.filename else "jpg"
    file_path = f"covers/{course_id}/{uuid.uuid4().hex}.{ext}"

    url = await storage_service.upload_file(
        content, file_path, file.content_type or "image/jpeg"
    )

    await course_service.update_course(
        course_id=course_id, updated_by=current_user.id, cover_url=url
    )

    return {"cover_url": url}


def get_learning_path_service(session: AsyncSession = Depends(get_session)) -> Any:
    from app.services.learning_path_service import ProgressService

    return ProgressService(session)


# ============ Admin Course Progress Endpoints ============


class CourseParticipantResponse(BaseModel):
    progress_id: int
    user_id: int
    user_name: str
    avatar_url: Optional[str]
    store_name: Optional[str]
    status: str
    progress_percent: int
    score: Optional[int]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    last_accessed_at: Optional[datetime]

    class Config:
        from_attributes = True


class ProgressActionResponse(BaseModel):
    success: bool
    message: Optional[str] = None
    points_awarded: Optional[int] = None
    points_deducted: Optional[int] = None


@router.get("/{course_id}/participants", response_model=list[CourseParticipantResponse])
async def get_course_participants(
    course_id: int,
    progress_service: Any = Depends(get_learning_path_service),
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
    """Get all users with progress in a specific course (admin only)."""
    from app.services.course_service import CourseService

    session = progress_service.session
    course_service = CourseService(session)
    course = await course_service.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Курс не найден")

    participants = await progress_service.get_course_participants(course_id)
    return [CourseParticipantResponse(**p) for p in participants]


@router.post(
    "/{course_id}/participants/{user_id}/reset", response_model=ProgressActionResponse
)
async def reset_user_course_progress(
    course_id: int,
    user_id: int,
    progress_service: Any = Depends(get_learning_path_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
        )
    ),
):
    """Reset user's progress in a course, deduct points, send notification (admin only)."""
    try:
        result = await progress_service.reset_user_course_progress(
            course_id=course_id, user_id=user_id, admin_id=current_user.id
        )
        return ProgressActionResponse(
            success=True,
            message="Прогресс сброшен",
            points_deducted=result.get("points_deducted", 0),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception(
            f"Failed to reset progress for user {user_id} in course {course_id}"
        )
        raise HTTPException(status_code=500, detail="Ошибка сброса прогресса")


@router.post(
    "/{course_id}/participants/{user_id}/complete",
    response_model=ProgressActionResponse,
)
async def force_complete_course(
    course_id: int,
    user_id: int,
    progress_service: Any = Depends(get_learning_path_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
        )
    ),
):
    """Force complete a course for a user, award points, send notification (admin only)."""
    try:
        result = await progress_service.force_complete_course(
            course_id=course_id, user_id=user_id, admin_id=current_user.id
        )
        return ProgressActionResponse(
            success=True,
            message="Курс завершён за пользователя",
            points_awarded=result.get("points_awarded", 0),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception(
            f"Failed to force complete course {course_id} for user {user_id}"
        )
        raise HTTPException(status_code=500, detail="Ошибка завершения курса")


@router.post(
    "/{course_id}/modules/{module_id}/participants/{user_id}/complete",
    response_model=ProgressActionResponse,
)
async def force_complete_module(
    course_id: int,
    module_id: int,
    user_id: int,
    progress_service: Any = Depends(get_learning_path_service),
    current_user: User = Depends(
        require_roles(
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN,
        )
    ),
):
    """Force complete a module for a user, award points, send notification (admin only)."""
    try:
        result = await progress_service.force_complete_module(
            module_id=module_id, user_id=user_id, admin_id=current_user.id
        )
        return ProgressActionResponse(
            success=True,
            message="Модуль завершён за пользователя",
            points_awarded=result.get("points_awarded", 0),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception(
            f"Failed to force complete module {module_id} for user {user_id}"
        )
        raise HTTPException(status_code=500, detail="Ошибка завершения модуля")


# Category endpoints


@router.get("/categories/list", response_model=list[CategoryRead])
async def list_categories(
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(get_current_user_required),
):
    """List course categories."""
    categories = await course_service.list_categories()
    return [CategoryRead.model_validate(c) for c in categories]


@router.post(
    "/categories", response_model=CategoryRead, status_code=status.HTTP_201_CREATED
)
async def create_category(
    data: CategoryCreate,
    course_service: Any = Depends(get_course_service),
    current_user: User = Depends(
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
    ),
):
    """Create course category."""
    category = await course_service.create_category(**data.model_dump())
    return CategoryRead.model_validate(category)
