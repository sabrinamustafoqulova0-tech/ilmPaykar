"""
Module Comments API endpoints.
Internal comments/notes on course modules for instructors and admins.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List

from app.core.database import get_session
from app.core.security import require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.course import ModuleCommentStatus
from app.services.module_comment_service import ModuleCommentService
from app.schemas.common import MessageResponse

router = APIRouter()


def get_comment_service(session: AsyncSession = Depends(get_session)) -> ModuleCommentService:
    return ModuleCommentService(session)


# ============ Module Comments ============

@router.get("/courses/{course_id}/comments", response_model=List[dict])
async def get_course_comments(
    course_id: int,
    status: Optional[str] = Query(None, description="Filter by status: active, resolved, archived"),
    comment_type: Optional[str] = Query(None, description="Filter by type: note, issue, suggestion, question"),
    service: ModuleCommentService = Depends(get_comment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get all comments for a course."""
    status_enum = None
    if status:
        try:
            status_enum = ModuleCommentStatus(status)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")

    return await service.get_course_comments(
        course_id=course_id,
        status=status_enum,
        comment_type=comment_type
    )


@router.get("/courses/{course_id}/comments/stats", response_model=dict)
async def get_course_comment_stats(
    course_id: int,
    service: ModuleCommentService = Depends(get_comment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get comment statistics for a course."""
    return await service.get_comment_stats(course_id)


@router.get("/modules/{module_id}/comments", response_model=List[dict])
async def get_module_comments(
    module_id: int,
    include_resolved: bool = Query(False, description="Include resolved comments"),
    service: ModuleCommentService = Depends(get_comment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get comments for a specific module."""
    return await service.get_module_comments(
        module_id=module_id,
        include_resolved=include_resolved
    )


@router.post("/modules/{module_id}/comments", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_module_comment(
    module_id: int,
    course_id: int = Query(..., description="Course ID"),
    text: str = Query(..., min_length=1, max_length=2000),
    comment_type: str = Query("note", description="note, issue, suggestion, question"),
    is_internal: bool = Query(True, description="Internal comment (only for admins)"),
    parent_id: Optional[int] = Query(None, description="Parent comment ID for replies"),
    service: ModuleCommentService = Depends(get_comment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create a comment on a module."""
    if comment_type not in ["note", "issue", "suggestion", "question"]:
        raise HTTPException(status_code=400, detail="Invalid comment type")

    comment = await service.create_comment(
        module_id=module_id,
        course_id=course_id,
        text=text,
        author_id=current_user.id,
        comment_type=comment_type,
        is_internal=is_internal,
        parent_id=parent_id
    )

    return {
        "id": comment.id,
        "module_id": comment.module_id,
        "text": comment.text,
        "comment_type": comment.comment_type,
        "status": comment.status,
        "created_at": comment.created_at,
        "message": "Комментарий добавлен"
    }


@router.get("/comments/{comment_id}", response_model=dict)
async def get_comment(
    comment_id: int,
    service: ModuleCommentService = Depends(get_comment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get comment details."""
    comment = await service.get_comment(comment_id)
    if not comment:
        raise HTTPException(status_code=404, detail="Комментарий не найден")

    return {
        "id": comment.id,
        "module_id": comment.module_id,
        "course_id": comment.course_id,
        "text": comment.text,
        "comment_type": comment.comment_type,
        "status": comment.status,
        "is_internal": comment.is_internal,
        "parent_id": comment.parent_id,
        "author_id": comment.author_id,
        "created_at": comment.created_at,
        "updated_at": comment.updated_at,
        "resolved_at": comment.resolved_at,
        "resolved_by": comment.resolved_by,
        "resolution_note": comment.resolution_note
    }


@router.get("/comments/{comment_id}/replies", response_model=List[dict])
async def get_comment_replies(
    comment_id: int,
    service: ModuleCommentService = Depends(get_comment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get replies to a comment."""
    return await service.get_replies(comment_id)


@router.patch("/comments/{comment_id}", response_model=dict)
async def update_comment(
    comment_id: int,
    text: Optional[str] = Query(None, min_length=1, max_length=2000),
    comment_type: Optional[str] = Query(None, description="note, issue, suggestion, question"),
    service: ModuleCommentService = Depends(get_comment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Update comment text or type."""
    if comment_type and comment_type not in ["note", "issue", "suggestion", "question"]:
        raise HTTPException(status_code=400, detail="Invalid comment type")

    comment = await service.update_comment(
        comment_id=comment_id,
        text=text,
        comment_type=comment_type
    )

    if not comment:
        raise HTTPException(status_code=404, detail="Комментарий не найден")

    return {
        "id": comment.id,
        "text": comment.text,
        "comment_type": comment.comment_type,
        "updated_at": comment.updated_at,
        "message": "Комментарий обновлён"
    }


@router.post("/comments/{comment_id}/resolve", response_model=dict)
async def resolve_comment(
    comment_id: int,
    resolution_note: Optional[str] = Query(None, max_length=500),
    service: ModuleCommentService = Depends(get_comment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Mark comment as resolved."""
    comment = await service.resolve_comment(
        comment_id=comment_id,
        resolved_by=current_user.id,
        resolution_note=resolution_note
    )

    if not comment:
        raise HTTPException(status_code=404, detail="Комментарий не найден")

    return {
        "id": comment.id,
        "status": comment.status,
        "resolved_at": comment.resolved_at,
        "message": "Комментарий отмечен как решённый"
    }


@router.post("/comments/{comment_id}/archive", response_model=MessageResponse)
async def archive_comment(
    comment_id: int,
    service: ModuleCommentService = Depends(get_comment_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Archive a comment."""
    success = await service.archive_comment(comment_id)

    if not success:
        raise HTTPException(status_code=404, detail="Комментарий не найден")

    return MessageResponse(success=True, message="Комментарий архивирован")
