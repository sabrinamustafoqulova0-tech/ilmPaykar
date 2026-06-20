"""
Progress tracking endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from typing import List, Optional

from app.core.database import get_session
from app.core.security import get_current_user_required
from app.models.user import User
from app.models.course import Course, CourseModule
from app.models.learning_path import CourseProgress, ModuleProgress, ProgressStatus
from app.services.learning_path_service import ProgressService
from app.schemas.learning_path import (
    CourseProgressRead,
    ModuleProgressRead,
    ModuleProgressUpdate,
)
from app.schemas.common import MessageResponse

router = APIRouter()


def get_progress_service(session: AsyncSession = Depends(get_session)) -> ProgressService:
    return ProgressService(session)


@router.get("/courses/my", response_model=List[CourseProgressRead])
async def get_my_course_progress(
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session),
):
    """Get all course progress records for the current user.

    Refreshes progress with the same rules used for completion and rewards.
    """
    result = await session.execute(
        select(CourseProgress).where(CourseProgress.user_id == current_user.id)
    )
    progress_list = list(result.scalars().all())

    progress_service = ProgressService(session)
    synced_progress: List[CourseProgress] = []
    for p in progress_list:
        synced = await progress_service.sync_course_progress(p.id)
        if synced:
            synced_progress.append(synced)

    return [CourseProgressRead.model_validate(p) for p in synced_progress]


@router.get("/courses/{course_id}", response_model=Optional[CourseProgressRead])
async def get_course_progress(
    course_id: int,
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session),
):
    """Get current user's progress for a course (read-only, does not create)."""
    result = await session.execute(
        select(CourseProgress).where(
            CourseProgress.user_id == current_user.id,
            CourseProgress.course_id == course_id
        )
    )
    progress = result.scalar_one_or_none()
    if not progress:
        return None
    progress_service = ProgressService(session)
    progress = await progress_service.sync_course_progress(progress.id)
    return CourseProgressRead.model_validate(progress)


@router.post("/courses/{course_id}/start", response_model=CourseProgressRead)
async def start_course(
    course_id: int,
    progress_service: ProgressService = Depends(get_progress_service),
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session),
):
    """Start a course (creates progress record if not exists)."""
    course_result = await session.execute(
        select(Course).where(Course.id == course_id)
    )
    if not course_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Курс не найден")

    progress = await progress_service.get_or_create_course_progress(
        user_id=current_user.id,
        course_id=course_id
    )
    return CourseProgressRead.model_validate(progress)


@router.get("/courses/{course_id}/modules", response_model=List[ModuleProgressRead])
async def get_course_modules_progress(
    course_id: int,
    progress_service: ProgressService = Depends(get_progress_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's progress for all modules in a course."""
    progress_list = await progress_service.get_course_module_progress(
        user_id=current_user.id,
        course_id=course_id
    )

    return [ModuleProgressRead.model_validate(p) for p in progress_list]


@router.post("/modules/{module_id}/start", response_model=ModuleProgressRead)
async def start_module(
    module_id: int,
    progress_service: ProgressService = Depends(get_progress_service),
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session),
):
    """Start a module (creates progress record)."""
    # Check module exists
    module_result = await session.execute(
        select(CourseModule).where(CourseModule.id == module_id)
    )
    module = module_result.scalar_one_or_none()
    if not module:
        raise HTTPException(status_code=404, detail="Модуль не найден")

    # Get or create course progress first
    course_progress = await progress_service.get_or_create_course_progress(
        user_id=current_user.id,
        course_id=module.course_id
    )

    # Get or create module progress
    progress = await progress_service.get_or_create_module_progress(
        user_id=current_user.id,
        module_id=module_id,
        course_progress_id=course_progress.id
    )

    # Update to in_progress if not started
    if str(progress.status) == "not_started":
        progress = await progress_service.update_module_progress(
            user_id=current_user.id,
            module_id=module_id,
            progress_percent=0
        )

    return ModuleProgressRead.model_validate(progress)


@router.put("/modules/{module_id}", response_model=ModuleProgressRead)
async def update_module_progress(
    module_id: int,
    data: ModuleProgressUpdate,
    progress_service: ProgressService = Depends(get_progress_service),
    current_user: User = Depends(get_current_user_required),
):
    """Update module progress."""
    runtime_data = None
    if data.runtime_data:
        runtime_data = data.runtime_data

    progress = await progress_service.update_module_progress(
        user_id=current_user.id,
        module_id=module_id,
        progress_percent=data.progress_percent,
        score=data.score,
        watch_time_seconds=data.watch_time_seconds,
        time_spent_seconds=data.time_spent_seconds,
        runtime_data=runtime_data,
        completed=data.completed
    )

    return ModuleProgressRead.model_validate(progress)


@router.post("/modules/{module_id}/complete", response_model=ModuleProgressRead)
async def complete_module(
    module_id: int,
    score: int = None,
    passed: bool = None,
    completion_source: str = "manual",
    progress_service: ProgressService = Depends(get_progress_service),
    current_user: User = Depends(get_current_user_required),
):
    """Mark module as completed."""
    try:
        progress = await progress_service.complete_module(
            user_id=current_user.id,
            module_id=module_id,
            score=score,
            passed=passed,
            completion_source=completion_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ModuleProgressRead.model_validate(progress)


# SCORM/H5P runtime callbacks

@router.post("/scorm/callback", response_model=MessageResponse)
async def scorm_callback(
    module_id: int,
    status: str = None,
    score: int = None,
    time_spent: int = None,
    progress: int = None,
    raw_data: dict = None,
    progress_service: ProgressService = Depends(get_progress_service),
    current_user: User = Depends(get_current_user_required),
):
    """
    SCORM runtime callback.
    Called by SCORM player to report progress.
    """
    completed = status in ["completed", "passed"]
    passed = status == "passed" if status else None
    runtime_payload = dict(raw_data or {})
    if score is not None:
        runtime_payload.setdefault("reported_score", score)

    await progress_service.update_module_progress(
        user_id=current_user.id,
        module_id=module_id,
        progress_percent=progress,
        score=score,
        time_spent_seconds=time_spent,
        runtime_data=runtime_payload or None,
    )

    if completed:
        await progress_service.complete_module(
            user_id=current_user.id,
            module_id=module_id,
            score=score,
            passed=passed,
            completion_source="runtime",
        )

    return MessageResponse(success=True, message="Progress saved")


@router.post("/h5p/callback", response_model=MessageResponse)
async def h5p_callback(
    module_id: int,
    status: str = None,
    score: int = None,
    max_score: int = None,
    raw_data: dict = None,
    progress_service: ProgressService = Depends(get_progress_service),
    current_user: User = Depends(get_current_user_required),
):
    """
    H5P runtime callback.
    Called by H5P player to report progress.
    """
    # Calculate percentage score
    progress_percent = None
    if score is not None and max_score:
        progress_percent = int((score / max_score) * 100)

    completed = status == "completed"
    runtime_payload = dict(raw_data or {})
    if score is not None:
        runtime_payload["raw_score"] = score
    if max_score is not None:
        runtime_payload["max_score"] = max_score
    if progress_percent is not None:
        runtime_payload["score_percent"] = progress_percent

    await progress_service.update_module_progress(
        user_id=current_user.id,
        module_id=module_id,
        progress_percent=progress_percent,
        score=score,
        runtime_data=runtime_payload or None,
    )

    if completed:
        await progress_service.complete_module(
            user_id=current_user.id,
            module_id=module_id,
            score=score,
            passed=True,
            completion_source="runtime",
        )

    return MessageResponse(success=True, message="Progress saved")
