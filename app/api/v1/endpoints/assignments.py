"""
Assignment endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func
from typing import List
import json

from app.core.database import get_session
from app.core.security import get_current_user_required, require_permission
from app.models.user import User
from app.models.role import Permissions
from app.models.quiz import Assignment, AssignmentSubmission, AssignmentStatus
from app.services.quiz_service import AssignmentService
from app.schemas.quiz import (
    AssignmentCreate, AssignmentUpdate, AssignmentRead,
    AssignmentSubmitCreate, AssignmentGrade, AssignmentSubmissionRead, FileInfo,
)
from app.schemas.common import MessageResponse

router = APIRouter()


@router.get("", response_model=List[AssignmentRead])
async def list_assignments(
    course_module_id: int = None,
    is_published: bool = None,
    skip: int = 0,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """List assignments."""
    service = AssignmentService(session)
    assignments = await service.get_assignments(
        course_module_id=course_module_id,
        is_published=is_published,
        skip=skip,
        limit=limit,
    )

    result = []
    for a in assignments:
        ar = AssignmentRead.model_validate(a)
        ar.rubric = json.loads(a.rubric_json) if a.rubric_json else None

        # Get submission stats
        sub_result = await session.execute(
            select(func.count(AssignmentSubmission.id))
            .where(AssignmentSubmission.assignment_id == a.id)
        )
        ar.submissions_count = sub_result.scalar() or 0

        pending_result = await session.execute(
            select(func.count(AssignmentSubmission.id))
            .where(
                AssignmentSubmission.assignment_id == a.id,
                AssignmentSubmission.status == AssignmentStatus.submitted
            )
        )
        ar.pending_grading_count = pending_result.scalar() or 0

        result.append(ar)
    return result


@router.post("", response_model=AssignmentRead)
async def create_assignment(
    data: AssignmentCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Create assignment."""
    service = AssignmentService(session)
    assignment = await service.create_assignment(data, current_user.id)
    ar = AssignmentRead.model_validate(assignment)
    ar.rubric = json.loads(assignment.rubric_json) if assignment.rubric_json else None
    return ar


@router.get("/{assignment_id}", response_model=AssignmentRead)
async def get_assignment(
    assignment_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get assignment by ID."""
    service = AssignmentService(session)
    assignment = await service.get_assignment(assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    ar = AssignmentRead.model_validate(assignment)
    ar.rubric = json.loads(assignment.rubric_json) if assignment.rubric_json else None

    # Get submission stats
    sub_result = await session.execute(
        select(func.count(AssignmentSubmission.id))
        .where(AssignmentSubmission.assignment_id == assignment.id)
    )
    ar.submissions_count = sub_result.scalar() or 0

    pending_result = await session.execute(
        select(func.count(AssignmentSubmission.id))
        .where(
            AssignmentSubmission.assignment_id == assignment.id,
            AssignmentSubmission.status == AssignmentStatus.submitted
        )
    )
    ar.pending_grading_count = pending_result.scalar() or 0

    return ar


@router.put("/{assignment_id}", response_model=AssignmentRead)
async def update_assignment(
    assignment_id: int,
    data: AssignmentUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Update assignment."""
    service = AssignmentService(session)
    assignment = await service.update_assignment(assignment_id, data)
    if not assignment:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    ar = AssignmentRead.model_validate(assignment)
    ar.rubric = json.loads(assignment.rubric_json) if assignment.rubric_json else None
    return ar


@router.post("/{assignment_id}/publish", response_model=AssignmentRead)
async def publish_assignment(
    assignment_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Publish assignment."""
    service = AssignmentService(session)
    assignment = await service.publish_assignment(assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    ar = AssignmentRead.model_validate(assignment)
    ar.rubric = json.loads(assignment.rubric_json) if assignment.rubric_json else None
    return ar


@router.delete("/{assignment_id}", response_model=MessageResponse)
async def delete_assignment(
    assignment_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Delete assignment and all related submissions."""
    from sqlalchemy import delete as sa_delete

    service = AssignmentService(session)
    assignment = await service.get_assignment(assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Задание не найдено")

    # Delete submissions first, then the assignment
    await session.execute(sa_delete(AssignmentSubmission).where(AssignmentSubmission.assignment_id == assignment_id))
    await session.execute(sa_delete(Assignment).where(Assignment.id == assignment_id))
    await session.commit()
    return MessageResponse(success=True, message="Задание удалено")


# ============ Submissions ============

@router.get("/{assignment_id}/my-submission", response_model=AssignmentSubmissionRead)
async def get_my_submission(
    assignment_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's submission."""
    service = AssignmentService(session)
    submission = await service.get_or_create_submission(assignment_id, current_user.id)

    sr = AssignmentSubmissionRead.model_validate(submission)
    sr.files = json.loads(submission.files_json) if submission.files_json else []
    return sr


@router.post("/{assignment_id}/submit", response_model=AssignmentSubmissionRead)
async def submit_assignment(
    assignment_id: int,
    data: AssignmentSubmitCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Create or update assignment submission."""
    service = AssignmentService(session)

    # Get or create submission
    submission = await service.get_or_create_submission(assignment_id, current_user.id)

    # Prepare files JSON
    files_json = None
    if data.files:
        files_json = json.dumps([f.model_dump() for f in data.files], ensure_ascii=False, default=str)

    try:
        submission = await service.update_submission(
            submission_id=submission.id,
            user_id=current_user.id,
            text_response=data.text_response,
            link_url=data.link_url,
            files_json=files_json,
            submit=data.submit,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    sr = AssignmentSubmissionRead.model_validate(submission)
    sr.files = json.loads(submission.files_json) if submission.files_json else []
    return sr


@router.get("/{assignment_id}/my-submissions", response_model=List[AssignmentSubmissionRead])
async def get_my_submissions(
    assignment_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get all user's submissions for assignment."""
    service = AssignmentService(session)
    submissions = await service.get_user_submissions(assignment_id, current_user.id)

    result = []
    for s in submissions:
        sr = AssignmentSubmissionRead.model_validate(s)
        sr.files = json.loads(s.files_json) if s.files_json else []
        result.append(sr)
    return result


# ============ Grading (Admin) ============

@router.get("/{assignment_id}/submissions", response_model=List[AssignmentSubmissionRead])
async def get_submissions_for_grading(
    assignment_id: int,
    status: str = "submitted",
    skip: int = 0,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Get submissions pending grading."""
    service = AssignmentService(session)
    submissions = await service.get_submissions_for_grading(assignment_id, skip, limit)

    result = []
    for s in submissions:
        sr = AssignmentSubmissionRead.model_validate(s)
        sr.files = json.loads(s.files_json) if s.files_json else []
        result.append(sr)
    return result


@router.post("/submissions/{submission_id}/grade", response_model=AssignmentSubmissionRead)
async def grade_submission(
    submission_id: int,
    data: AssignmentGrade,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Grade assignment submission."""
    service = AssignmentService(session)

    try:
        submission = await service.grade_submission(submission_id, current_user.id, data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    sr = AssignmentSubmissionRead.model_validate(submission)
    sr.files = json.loads(submission.files_json) if submission.files_json else []
    return sr
