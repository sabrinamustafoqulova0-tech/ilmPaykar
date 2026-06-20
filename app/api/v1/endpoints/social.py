"""
Social features API endpoints: Discussions, Achievement Feed.
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.social import AchievementVisibility
from app.services.social_service import (
    DiscussionService, AchievementFeedService
)

router = APIRouter()


def get_discussion_service(session: AsyncSession = Depends(get_session)) -> DiscussionService:
    return DiscussionService(session)


def get_feed_service(session: AsyncSession = Depends(get_session)) -> AchievementFeedService:
    return AchievementFeedService(session)


# ============ Schemas ============

class DiscussionCreate(BaseModel):
    course_id: int
    module_id: Optional[int] = None
    title: str = Field(max_length=255)
    content: str = Field(max_length=5000)
    discussion_type: str = Field(default="question", pattern="^(question|discussion|announcement)$")


class ReplyCreate(BaseModel):
    content: str = Field(max_length=5000)
    parent_id: Optional[int] = None


class VoteRequest(BaseModel):
    vote_type: int = Field(ge=-1, le=1)  # -1, 0 (remove), 1


# Privacy
class PrivacySettingsUpdate(BaseModel):
    default_achievement_visibility: Optional[AchievementVisibility] = None
    show_in_leaderboard: Optional[bool] = None
    show_level: Optional[bool] = None
    show_points: Optional[bool] = None
    show_badges: Optional[bool] = None
    show_streak: Optional[bool] = None
    show_course_progress: Optional[bool] = None
    show_completed_courses: Optional[bool] = None
    allow_mentions: Optional[bool] = None


# ============ Discussion Endpoints ============

@router.get("/discussions/course/{course_id}")
async def list_course_discussions(
    course_id: int,
    module_id: Optional[int] = None,
    discussion_type: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user_required),
    service: DiscussionService = Depends(get_discussion_service)
):
    """List discussions for a course."""
    result = await service.list_discussions(
        course_id=course_id,
        module_id=module_id,
        discussion_type=discussion_type,
        skip=skip,
        limit=limit
    )
    return result


@router.post("/discussions")
async def create_discussion(
    data: DiscussionCreate,
    current_user: User = Depends(get_current_user_required),
    service: DiscussionService = Depends(get_discussion_service)
):
    """Create a discussion thread."""
    discussion = await service.create_discussion(
        course_id=data.course_id,
        module_id=data.module_id,
        author_id=current_user.id,
        title=data.title,
        content=data.content,
        discussion_type=data.discussion_type
    )
    return discussion


@router.get("/discussions/{discussion_id}")
async def get_discussion(
    discussion_id: int,
    current_user: User = Depends(get_current_user_required),
    service: DiscussionService = Depends(get_discussion_service)
):
    """Get discussion details."""
    discussion = await service.get_discussion(discussion_id)
    if not discussion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Discussion not found")

    # Increment view count
    await service.increment_view_count(discussion_id)

    return discussion


@router.get("/discussions/{discussion_id}/replies")
async def get_discussion_replies(
    discussion_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user_required),
    service: DiscussionService = Depends(get_discussion_service)
):
    """Get replies for a discussion."""
    replies = await service.get_replies(discussion_id, skip, limit)
    return {"items": replies}


@router.post("/discussions/{discussion_id}/replies")
async def create_reply(
    discussion_id: int,
    data: ReplyCreate,
    current_user: User = Depends(get_current_user_required),
    service: DiscussionService = Depends(get_discussion_service)
):
    """Create a reply to discussion."""
    reply = await service.create_reply(
        discussion_id=discussion_id,
        author_id=current_user.id,
        content=data.content,
        parent_id=data.parent_id
    )
    return reply


@router.post("/discussions/{discussion_id}/replies/{reply_id}/accept")
async def accept_answer(
    discussion_id: int,
    reply_id: int,
    current_user: User = Depends(get_current_user_required),
    service: DiscussionService = Depends(get_discussion_service)
):
    """Accept a reply as the answer."""
    success = await service.accept_answer(discussion_id, reply_id, current_user.id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only discussion author can accept answers"
        )
    return {"message": "Answer accepted"}


@router.post("/discussions/{discussion_id}/vote")
async def vote_discussion(
    discussion_id: int,
    data: VoteRequest,
    current_user: User = Depends(get_current_user_required),
    service: DiscussionService = Depends(get_discussion_service)
):
    """Vote on a discussion."""
    result = await service.vote(
        user_id=current_user.id,
        vote_type=data.vote_type,
        discussion_id=discussion_id
    )
    return result


@router.post("/discussions/replies/{reply_id}/vote")
async def vote_reply(
    reply_id: int,
    data: VoteRequest,
    current_user: User = Depends(get_current_user_required),
    service: DiscussionService = Depends(get_discussion_service)
):
    """Vote on a reply."""
    result = await service.vote(
        user_id=current_user.id,
        vote_type=data.vote_type,
        reply_id=reply_id
    )
    return result


@router.post(
    "/discussions/{discussion_id}/hide",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN]))]
)
async def hide_discussion(
    discussion_id: int,
    reason: str = Query(..., max_length=255),
    current_user: User = Depends(get_current_user_required),
    service: DiscussionService = Depends(get_discussion_service)
):
    """Hide a discussion (admin/moderator)."""
    await service.hide_content(
        moderator_id=current_user.id,
        reason=reason,
        discussion_id=discussion_id
    )
    return {"message": "Discussion hidden"}


# ============ Achievement Feed Endpoints ============

@router.get("/achievements/feed")
async def get_achievement_feed(
    user_id: Optional[int] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user_required),
    service: AchievementFeedService = Depends(get_feed_service)
):
    """Get achievement feed."""
    result = await service.get_feed(
        viewer_id=current_user.id,
        user_id=user_id,
        skip=skip,
        limit=limit
    )
    return result


@router.get("/achievements/me")
async def get_my_achievements(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user_required),
    service: AchievementFeedService = Depends(get_feed_service)
):
    """Get my achievements."""
    result = await service.get_feed(
        viewer_id=current_user.id,
        user_id=current_user.id,
        skip=skip,
        limit=limit
    )
    return result


@router.post("/achievements/{item_id}/congratulate")
async def congratulate_achievement(
    item_id: int,
    reaction_type: str = Query("congrats", pattern="^(congrats|fire|clap|heart)$"),
    current_user: User = Depends(get_current_user_required),
    service: AchievementFeedService = Depends(get_feed_service)
):
    """Congratulate someone on their achievement."""
    success = await service.congratulate(item_id, current_user.id, reaction_type)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Achievement not found")
    return {"message": "Congratulation sent"}


@router.post("/achievements/{item_id}/share")
async def share_achievement(
    item_id: int,
    platform: str = Query(..., pattern="^(telegram|whatsapp|link)$"),
    current_user: User = Depends(get_current_user_required),
    service: AchievementFeedService = Depends(get_feed_service)
):
    """Share achievement."""
    share_url = await service.record_share(item_id, current_user.id, platform)
    return {"share_url": share_url}


@router.post("/achievements/{item_id}/hide")
async def hide_achievement(
    item_id: int,
    current_user: User = Depends(get_current_user_required),
    service: AchievementFeedService = Depends(get_feed_service)
):
    """Hide achievement from feed."""
    success = await service.hide_achievement(item_id, current_user.id)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Achievement not found")
    return {"message": "Achievement hidden"}


@router.patch("/achievements/{item_id}/visibility")
async def update_achievement_visibility(
    item_id: int,
    visibility: AchievementVisibility,
    current_user: User = Depends(get_current_user_required),
    service: AchievementFeedService = Depends(get_feed_service)
):
    """Update achievement visibility."""
    success = await service.update_visibility(item_id, current_user.id, visibility)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Achievement not found")
    return {"message": "Visibility updated"}


# ============ Privacy Settings ============

@router.get("/privacy/settings")
async def get_privacy_settings(
    current_user: User = Depends(get_current_user_required),
    service: AchievementFeedService = Depends(get_feed_service)
):
    """Get privacy settings."""
    settings = await service.get_or_create_privacy_settings(current_user.id)
    return settings


@router.patch("/privacy/settings")
async def update_privacy_settings(
    data: PrivacySettingsUpdate,
    current_user: User = Depends(get_current_user_required),
    service: AchievementFeedService = Depends(get_feed_service)
):
    """Update privacy settings."""
    settings = await service.update_privacy_settings(
        user_id=current_user.id,
        **data.model_dump(exclude_unset=True)
    )
    return settings
