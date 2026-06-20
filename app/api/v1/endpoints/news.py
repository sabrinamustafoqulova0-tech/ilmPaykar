"""
News Feed endpoints.
"""

from datetime import datetime
from typing import Any, Optional, List

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.news import NewsPostStatus, ReactionType
from app.schemas.news import (
    NewsCategoryCreate,
    NewsCategoryUpdate,
    NewsCategoryRead,
    NewsPostCreate,
    NewsPostUpdate,
    NewsPostListItem,
    NewsPostDetail,
    NewsReactionCreate,
    NewsCommentCreate,
    NewsCommentUpdate,
    NewsCommentRead,
    NewsCommentHide,
    NewsAttachmentCreate,
    NewsAttachmentRead,
)
from app.schemas.common import PaginatedResponse, MessageResponse

router = APIRouter()

# Sub-routers for paths that must be matched before /{post_id}
templates_router = APIRouter(prefix="/templates", tags=["Шаблоны новостей"])
admin_news_router = APIRouter(prefix="/admin", tags=["Управление новостями"])


def get_news_service(session: AsyncSession = Depends(get_session)) -> Any:
    from app.services.news_service import NewsService

    return NewsService(session)


# ============ Category Endpoints ============

@router.get("/categories", response_model=list[NewsCategoryRead])
async def list_categories(
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
    active_only: bool = Query(True),
):
    """List news categories."""
    categories = await news_service.list_categories(active_only=active_only)
    return [NewsCategoryRead.model_validate(c) for c in categories]


@router.post("/categories", response_model=NewsCategoryRead, status_code=status.HTTP_201_CREATED)
async def create_category(
    data: NewsCategoryCreate,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create news category."""
    category = await news_service.create_category(**data.model_dump())
    return NewsCategoryRead.model_validate(category)


@router.patch("/categories/{category_id}", response_model=NewsCategoryRead)
async def update_category(
    category_id: int,
    data: NewsCategoryUpdate,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Update news category."""
    category = await news_service.update_category(
        category_id=category_id,
        **data.model_dump(exclude_unset=True)
    )
    if not category:
        raise HTTPException(status_code=404, detail="Категория не найдена")
    return NewsCategoryRead.model_validate(category)


# ============ Post Endpoints ============

@router.get("", response_model=PaginatedResponse[NewsPostListItem])
async def list_posts(
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: Optional[NewsPostStatus] = Query(None),
    status: Optional[NewsPostStatus] = Query(None),
    category_id: Optional[int] = None,
    search: Optional[str] = None,
):
    """
    List news posts (feed).
    Admin sees all statuses, users see only published.
    """
    # Determine user's access level
    is_admin = current_user.system_role in [
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    ]

    if status_filter is None:
        status_filter = status

    # Regular users can only see published posts
    if not is_admin:
        status_filter = NewsPostStatus.PUBLISHED

    posts, total = await news_service.list_posts(
        user_id=current_user.id,
        user_role_id=None if is_admin else current_user.role_id,
        user_store_id=None if is_admin else current_user.store_id,
        status=status_filter,
        category_id=category_id,
        search=search,
        include_all_statuses=is_admin and status_filter is None,
        apply_targeting=not is_admin,
        limit=page_size,
        offset=(page - 1) * page_size
    )

    # Batch fetch authors and categories to avoid N+1 queries
    from sqlmodel import select
    from app.models.news import NewsCategory

    # Collect unique IDs
    author_ids = {post.created_by for post in posts if post.created_by}
    category_ids = {post.category_id for post in posts if post.category_id}

    # Batch fetch authors
    authors_map = {}
    if author_ids:
        result = await session.execute(
            select(User).where(User.id.in_(author_ids))
        )
        for author in result.scalars().all():
            authors_map[author.id] = author.full_name

    # Batch fetch categories
    categories_map = {}
    if category_ids:
        result = await session.execute(
            select(NewsCategory).where(NewsCategory.id.in_(category_ids))
        )
        for category in result.scalars().all():
            categories_map[category.id] = category.name_ru

    # Build response items
    items = []
    for post in posts:
        items.append(NewsPostListItem(
            id=post.id,
            title_ru=post.title_ru,
            title_tj=post.title_tj,
            excerpt_ru=post.excerpt_ru,
            cover_image_url=post.cover_image_url,
            category_id=post.category_id,
            category_name=categories_map.get(post.category_id),
            status=post.status,
            is_pinned=post.is_pinned,
            is_important=post.is_important,
            published_at=post.published_at,
            views_count=post.views_count,
            reactions_count=post.reactions_count,
            comments_count=post.comments_count,
            created_at=post.created_at,
            author_name=authors_map.get(post.created_by)
        ))

    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.post("", response_model=NewsPostDetail, status_code=status.HTTP_201_CREATED)
async def create_post(
    data: NewsPostCreate,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Create news post."""
    post = await news_service.create_post(
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        content_ru=data.content_ru,
        created_by=current_user.id,
        publish_now=data.publish_now,
        **data.model_dump(exclude={'title_ru', 'title_tj', 'content_ru', 'publish_now'})
    )

    detail = await news_service.get_post_detail(post.id, current_user.id)
    return NewsPostDetail(**detail)


@router.get("/{post_id}", response_model=NewsPostDetail)
async def get_post(
    post_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get post details."""
    detail = await news_service.get_post_detail(post_id, current_user.id)

    if not detail:
        raise HTTPException(status_code=404, detail="Пост не найден")

    # Check access
    post_status = detail.get('status')
    if post_status != NewsPostStatus.PUBLISHED:
        if current_user.system_role not in [
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN,
            SystemRoles.HR_ADMIN
        ]:
            raise HTTPException(status_code=403, detail="Нет доступа к этому посту")

    # Record view
    await news_service.record_view(post_id, current_user.id)

    return NewsPostDetail(**detail)


@router.patch("/{post_id}", response_model=NewsPostDetail)
async def update_post(
    post_id: int,
    data: NewsPostUpdate,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Update post."""
    post = await news_service.update_post(
        post_id=post_id,
        updated_by=current_user.id,
        **data.model_dump(exclude_unset=True)
    )

    if not post:
        raise HTTPException(status_code=404, detail="Пост не найден")

    detail = await news_service.get_post_detail(post_id, current_user.id)
    return NewsPostDetail(**detail)


@router.post("/{post_id}/publish", response_model=MessageResponse)
async def publish_post(
    post_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Publish post."""
    success, message = await news_service.publish_post(
        post_id=post_id,
        published_by=current_user.id
    )

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return MessageResponse(success=True, message=message)


@router.post("/{post_id}/archive", response_model=MessageResponse)
async def archive_post(
    post_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Archive post."""
    success, message = await news_service.archive_post(
        post_id=post_id,
        archived_by=current_user.id
    )

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return MessageResponse(success=True, message=message)


@router.delete("/{post_id}", response_model=MessageResponse)
async def delete_post(
    post_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Delete post."""
    success = await news_service.delete_post(post_id)

    if not success:
        raise HTTPException(status_code=404, detail="Пост не найден")

    return MessageResponse(success=True, message="Пост удалён")


# ============ Reaction Endpoints ============

@router.post("/{post_id}/react", response_model=MessageResponse)
async def add_reaction(
    post_id: int,
    data: NewsReactionCreate,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
):
    """Add or update reaction to post."""
    # Check post exists and allows reactions
    post = await news_service.get_post(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Пост не найден")

    if not post.allow_reactions:
        raise HTTPException(status_code=400, detail="Реакции отключены для этого поста")

    await news_service.add_reaction(
        post_id=post_id,
        user_id=current_user.id,
        reaction_type=data.reaction_type
    )

    return MessageResponse(success=True, message="Реакция добавлена")


@router.delete("/{post_id}/react", response_model=MessageResponse)
async def remove_reaction(
    post_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
):
    """Remove reaction from post."""
    success = await news_service.remove_reaction(
        post_id=post_id,
        user_id=current_user.id
    )

    if not success:
        raise HTTPException(status_code=404, detail="Реакция не найдена")

    return MessageResponse(success=True, message="Реакция удалена")


# ============ Comment Endpoints ============

@router.get("/{post_id}/comments", response_model=list[NewsCommentRead])
async def get_comments(
    post_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get comments for post."""
    comments = await news_service.get_comments(
        post_id=post_id,
        current_user_id=current_user.id,
        limit=limit,
        offset=offset
    )
    return [NewsCommentRead(**c) for c in comments]


@router.post("/{post_id}/comments", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def add_comment(
    post_id: int,
    data: NewsCommentCreate,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
):
    """Add comment to post."""
    # Check post exists and allows comments
    post = await news_service.get_post(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Пост не найден")

    if not post.allow_comments:
        raise HTTPException(status_code=400, detail="Комментарии отключены для этого поста")

    await news_service.add_comment(
        post_id=post_id,
        user_id=current_user.id,
        content=data.content,
        parent_id=data.parent_id
    )

    return MessageResponse(success=True, message="Комментарий добавлен")


@router.patch("/{post_id}/comments/{comment_id}", response_model=MessageResponse)
async def update_comment(
    post_id: int,
    comment_id: int,
    data: NewsCommentUpdate,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
):
    """Update comment (only by author)."""
    comment = await news_service.update_comment(
        comment_id=comment_id,
        user_id=current_user.id,
        content=data.content
    )

    if not comment:
        raise HTTPException(status_code=403, detail="Нельзя редактировать этот комментарий")

    return MessageResponse(success=True, message="Комментарий обновлён")


@router.post("/{post_id}/comments/{comment_id}/hide", response_model=MessageResponse)
async def hide_comment(
    post_id: int,
    comment_id: int,
    data: NewsCommentHide,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Hide comment (moderation)."""
    comment = await news_service.hide_comment(
        comment_id=comment_id,
        hidden_by=current_user.id,
        reason=data.reason
    )

    if not comment:
        raise HTTPException(status_code=404, detail="Комментарий не найден")

    return MessageResponse(success=True, message="Комментарий скрыт")


@router.post("/{post_id}/comments/{comment_id}/like", response_model=MessageResponse)
async def like_comment(
    post_id: int,
    comment_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
):
    """Like a comment."""
    await news_service.like_comment(
        comment_id=comment_id,
        user_id=current_user.id
    )
    return MessageResponse(success=True, message="Лайк добавлен")


@router.delete("/{post_id}/comments/{comment_id}/like", response_model=MessageResponse)
async def unlike_comment(
    post_id: int,
    comment_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(get_current_user_required),
):
    """Unlike a comment."""
    success = await news_service.unlike_comment(
        comment_id=comment_id,
        user_id=current_user.id
    )

    if not success:
        raise HTTPException(status_code=404, detail="Лайк не найден")

    return MessageResponse(success=True, message="Лайк удалён")


# ============ Attachment Endpoints ============

@router.post("/{post_id}/attachments", response_model=NewsAttachmentRead, status_code=status.HTTP_201_CREATED)
async def add_attachment(
    post_id: int,
    data: NewsAttachmentCreate,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Add attachment to post."""
    # Check post exists
    post = await news_service.get_post(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Пост не найден")

    attachment = await news_service.add_attachment(
        post_id=post_id,
        **data.model_dump()
    )

    return NewsAttachmentRead.model_validate(attachment)


@router.delete("/{post_id}/attachments/{attachment_id}", response_model=MessageResponse)
async def delete_attachment(
    post_id: int,
    attachment_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Delete attachment."""
    success = await news_service.delete_attachment(attachment_id)

    if not success:
        raise HTTPException(status_code=404, detail="Вложение не найдено")

    return MessageResponse(success=True, message="Вложение удалено")


# ============ Templates ============

@templates_router.get("", response_model=List[dict])
async def list_templates(
    active_only: bool = True,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get list of news post templates."""
    templates = await news_service.list_templates(
        active_only=active_only,
        created_by=current_user.id
    )
    return [
        {
            "id": t.id,
            "name": t.name,
            "description": t.description,
            "title_ru": t.title_ru,
            "category_id": t.category_id,
            "is_important": t.is_important,
            "is_system": t.is_system,
            "usage_count": t.usage_count,
            "created_at": t.created_at
        }
        for t in templates
    ]


@templates_router.post("", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_template(
    name: str = Query(..., min_length=1, max_length=255),
    title_ru: str = Query(..., min_length=1, max_length=500),
    content_ru: str = Query(..., min_length=1),
    title_tj: Optional[str] = Query(None, max_length=500),
    content_tj: Optional[str] = None,
    excerpt_ru: Optional[str] = Query(None, max_length=500),
    category_id: Optional[int] = None,
    is_important: bool = False,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create a news post template."""
    template = await news_service.create_template(
        name=name,
        title_ru=title_ru,
        content_ru=content_ru,
        created_by=current_user.id,
        title_tj=title_tj,
        content_tj=content_tj,
        excerpt_ru=excerpt_ru,
        category_id=category_id,
        is_important=is_important
    )
    return {
        "id": template.id,
        "name": template.name,
        "message": "Шаблон создан"
    }


@templates_router.get("/{template_id}", response_model=dict)
async def get_template(
    template_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get template details."""
    template = await news_service.get_template(template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Шаблон не найден")

    return {
        "id": template.id,
        "name": template.name,
        "description": template.description,
        "title_ru": template.title_ru,
        "title_tj": template.title_tj,
        "content_ru": template.content_ru,
        "content_tj": template.content_tj,
        "excerpt_ru": template.excerpt_ru,
        "excerpt_tj": template.excerpt_tj,
        "category_id": template.category_id,
        "cover_image_url": template.cover_image_url,
        "is_important": template.is_important,
        "allow_reactions": template.allow_reactions,
        "allow_comments": template.allow_comments,
        "is_system": template.is_system,
        "usage_count": template.usage_count,
        "created_by": template.created_by,
        "created_at": template.created_at
    }


@templates_router.delete("/{template_id}", response_model=MessageResponse)
async def delete_template(
    template_id: int,
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Delete (deactivate) template."""
    success = await news_service.delete_template(template_id)
    if not success:
        raise HTTPException(status_code=404, detail="Шаблон не найден или является системным")
    return MessageResponse(success=True, message="Шаблон удалён")


@templates_router.post("/{template_id}/create-post", response_model=dict)
async def create_post_from_template(
    template_id: int,
    title_ru: Optional[str] = Query(None, description="Override title"),
    news_service: Any = Depends(get_news_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Create a new post from template."""
    overrides = {}
    if title_ru:
        overrides["title_ru"] = title_ru

    post = await news_service.create_post_from_template(
        template_id=template_id,
        created_by=current_user.id,
        overrides=overrides
    )

    if not post:
        raise HTTPException(status_code=404, detail="Шаблон не найден")

    return {
        "id": post.id,
        "title_ru": post.title_ru,
        "status": post.status,
        "message": "Пост создан из шаблона (черновик)"
    }


# ============ Scheduled Posts ============

@admin_news_router.get("/scheduled", response_model=List[dict])
async def list_scheduled_posts(
    include_past_due: bool = False,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get list of scheduled posts."""
    from app.services.news_scheduler_service import NewsSchedulerService

    scheduler = NewsSchedulerService(session)
    return await scheduler.get_scheduled_posts(include_past_due=include_past_due)


@admin_news_router.post("/{post_id}/reschedule", response_model=dict)
async def reschedule_post(
    post_id: int,
    scheduled_at: datetime = Query(..., description="New scheduled datetime"),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Reschedule a post."""
    from app.services.news_scheduler_service import NewsSchedulerService

    scheduler = NewsSchedulerService(session)
    try:
        post = await scheduler.reschedule_post(post_id, scheduled_at)
        if not post:
            raise HTTPException(status_code=404, detail="Пост не найден")
        return {
            "id": post.id,
            "scheduled_at": post.scheduled_at,
            "message": "Время публикации изменено"
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@admin_news_router.post("/{post_id}/cancel-schedule", response_model=dict)
async def cancel_scheduled_post(
    post_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Cancel scheduled post and return to draft."""
    from app.services.news_scheduler_service import NewsSchedulerService

    scheduler = NewsSchedulerService(session)
    try:
        post = await scheduler.cancel_scheduled_post(post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Пост не найден")
        return {
            "id": post.id,
            "status": post.status,
            "message": "Публикация отменена, пост возвращён в черновики"
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# Include sub-routers (registered on router so they match before /{post_id})
router.include_router(templates_router)
router.include_router(admin_news_router)
