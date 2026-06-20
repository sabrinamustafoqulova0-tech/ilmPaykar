"""
News Service - news feed management.
"""

import json
import logging
from datetime import datetime
from typing import Optional, List, Tuple

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, or_, and_

from app.models.news import (
    NewsPost, NewsCategory, NewsAttachment,
    NewsReaction, NewsComment, NewsCommentLike, NewsView,
    NewsPostStatus, ReactionType
)
from app.models.user import User
from app.models.audit_log import AuditLog, AuditActionType
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


class NewsService:
    """Service for news feed management."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Category Methods ============

    async def create_category(
        self,
        code: str,
        name_ru: str,
        name_tj: str,
        **kwargs
    ) -> NewsCategory:
        """Create a news category."""
        category = NewsCategory(
            code=code,
            name_ru=name_ru,
            name_tj=name_tj,
            **kwargs
        )
        self.session.add(category)
        await self.session.commit()
        await self.session.refresh(category)
        return category

    async def get_category(self, category_id: int) -> Optional[NewsCategory]:
        """Get category by ID."""
        result = await self.session.execute(
            select(NewsCategory).where(NewsCategory.id == category_id)
        )
        return result.scalar_one_or_none()

    async def list_categories(self, active_only: bool = True) -> List[NewsCategory]:
        """List all categories."""
        query = select(NewsCategory).order_by(NewsCategory.sort_order)
        if active_only:
            query = query.where(NewsCategory.is_active == True)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_category(
        self,
        category_id: int,
        **kwargs
    ) -> Optional[NewsCategory]:
        """Update category."""
        category = await self.get_category(category_id)
        if not category:
            return None

        for key, value in kwargs.items():
            if hasattr(category, key) and value is not None:
                setattr(category, key, value)

        await self.session.commit()
        await self.session.refresh(category)
        return category

    # ============ Post Methods ============

    async def create_post(
        self,
        title_ru: str,
        title_tj: str,
        content_ru: str,
        created_by: int,
        publish_now: bool = False,
        **kwargs
    ) -> NewsPost:
        """Create a news post."""
        # Handle JSON fields
        tags = kwargs.pop('tags', None)
        target_roles = kwargs.pop('target_roles', None)
        target_stores = kwargs.pop('target_stores', None)

        status = NewsPostStatus.DRAFT
        published_at = None

        if publish_now:
            status = NewsPostStatus.PUBLISHED
            published_at = utc_now()
        elif kwargs.get('scheduled_at'):
            status = NewsPostStatus.SCHEDULED

        post = NewsPost(
            title_ru=title_ru,
            title_tj=title_tj,
            content_ru=content_ru,
            created_by=created_by,
            status=status,
            published_at=published_at,
            tags=json.dumps(tags) if tags else None,
            target_roles=json.dumps(target_roles) if target_roles else None,
            target_stores=json.dumps(target_stores) if target_stores else None,
            **kwargs
        )

        self.session.add(post)
        await self.session.commit()
        await self.session.refresh(post)

        # Audit log
        await self._log_audit(
            AuditActionType.NEWS_CREATED,
            "news_post",
            str(post.id),
            created_by,
            {"title": title_ru}
        )

        return post

    async def get_post(self, post_id: int) -> Optional[NewsPost]:
        """Get post by ID."""
        result = await self.session.execute(
            select(NewsPost).where(NewsPost.id == post_id)
        )
        return result.scalar_one_or_none()

    async def get_post_detail(
        self,
        post_id: int,
        current_user_id: Optional[int] = None
    ) -> Optional[dict]:
        """Get post with all details."""
        post = await self.get_post(post_id)
        if not post:
            return None

        # Load attachments
        attachments_result = await self.session.execute(
            select(NewsAttachment)
            .where(NewsAttachment.post_id == post_id)
            .order_by(NewsAttachment.sort_order)
        )
        attachments = list(attachments_result.scalars().all())

        # Get reactions summary
        reactions_result = await self.session.execute(
            select(
                NewsReaction.reaction_type,
                func.count(NewsReaction.id).label('count')
            )
            .where(NewsReaction.post_id == post_id)
            .group_by(NewsReaction.reaction_type)
        )
        reactions_summary = [
            {"reaction_type": r.reaction_type, "count": r.count}
            for r in reactions_result.all()
        ]

        # Get user's reaction
        my_reaction = None
        if current_user_id:
            reaction_result = await self.session.execute(
                select(NewsReaction)
                .where(
                    NewsReaction.post_id == post_id,
                    NewsReaction.user_id == current_user_id
                )
            )
            user_reaction = reaction_result.scalar_one_or_none()
            if user_reaction:
                my_reaction = user_reaction.reaction_type

        # Get author name
        author_name = None
        if post.created_by:
            author_result = await self.session.execute(
                select(User).where(User.id == post.created_by)
            )
            author = author_result.scalar_one_or_none()
            if author:
                author_name = author.full_name

        # Get category name
        category_name = None
        if post.category_id:
            category_result = await self.session.execute(
                select(NewsCategory).where(NewsCategory.id == post.category_id)
            )
            category = category_result.scalar_one_or_none()
            if category:
                category_name = category.name_ru

        # Parse JSON fields
        tags = json.loads(post.tags) if post.tags else None

        return {
            **post.__dict__,
            "attachments": attachments,
            "reactions_summary": reactions_summary,
            "my_reaction": my_reaction,
            "author_name": author_name,
            "category_name": category_name,
            "tags": tags
        }

    async def list_posts(
        self,
        user_id: Optional[int] = None,
        user_role_id: Optional[int] = None,
        user_store_id: Optional[int] = None,
        status: Optional[NewsPostStatus] = None,
        category_id: Optional[int] = None,
        search: Optional[str] = None,
        pinned_first: bool = True,
        include_all_statuses: bool = False,
        apply_targeting: bool = True,
        limit: int = 20,
        offset: int = 0
    ) -> Tuple[List[NewsPost], int]:
        """List posts with filtering."""
        query = select(NewsPost)
        count_query = select(func.count(NewsPost.id))

        # Status filter
        if status:
            query = query.where(NewsPost.status == status)
            count_query = count_query.where(NewsPost.status == status)
        elif not include_all_statuses:
            # Default: show published
            query = query.where(NewsPost.status == NewsPostStatus.PUBLISHED)
            count_query = count_query.where(NewsPost.status == NewsPostStatus.PUBLISHED)

        # Category filter
        if category_id:
            query = query.where(NewsPost.category_id == category_id)
            count_query = count_query.where(NewsPost.category_id == category_id)

        # Search
        if search:
            search_pattern = f"%{search}%"
            query = query.where(
                or_(
                    NewsPost.title_ru.ilike(search_pattern),
                    NewsPost.title_tj.ilike(search_pattern),
                    NewsPost.content_ru.ilike(search_pattern)
                )
            )
            count_query = count_query.where(
                or_(
                    NewsPost.title_ru.ilike(search_pattern),
                    NewsPost.title_tj.ilike(search_pattern),
                    NewsPost.content_ru.ilike(search_pattern)
                )
            )

        # Targeting filter (if user info provided)
        if apply_targeting and (user_role_id or user_store_id):
            # Posts visible to user: public OR targeting includes user's role/store
            targeting_conditions = [NewsPost.is_public == True]

            if user_role_id:
                # Check if user's role is in target_roles JSON array
                targeting_conditions.append(
                    NewsPost.target_roles.contains(f'"{user_role_id}"')
                )
            if user_store_id:
                targeting_conditions.append(
                    NewsPost.target_stores.contains(f'"{user_store_id}"')
                )

            query = query.where(or_(*targeting_conditions))
            count_query = count_query.where(or_(*targeting_conditions))

        # Order
        if pinned_first:
            query = query.order_by(
                NewsPost.is_pinned.desc(),
                NewsPost.published_at.desc()
            )
        else:
            query = query.order_by(NewsPost.published_at.desc())

        # Pagination
        query = query.offset(offset).limit(limit)

        # Execute
        result = await self.session.execute(query)
        posts = list(result.scalars().all())

        count_result = await self.session.execute(count_query)
        total = count_result.scalar()

        return posts, total

    async def update_post(
        self,
        post_id: int,
        updated_by: int,
        **kwargs
    ) -> Optional[NewsPost]:
        """Update post."""
        post = await self.get_post(post_id)
        if not post:
            return None

        # Handle JSON fields
        tags = kwargs.pop('tags', None)
        target_roles = kwargs.pop('target_roles', None)
        target_stores = kwargs.pop('target_stores', None)

        if tags is not None:
            post.tags = json.dumps(tags) if tags else None
        if target_roles is not None:
            post.target_roles = json.dumps(target_roles) if target_roles else None
        if target_stores is not None:
            post.target_stores = json.dumps(target_stores) if target_stores else None

        for key, value in kwargs.items():
            if hasattr(post, key) and value is not None:
                setattr(post, key, value)

        post.updated_by = updated_by
        post.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(post)
        return post

    async def publish_post(
        self,
        post_id: int,
        published_by: int
    ) -> Tuple[bool, str]:
        """Publish a draft post."""
        post = await self.get_post(post_id)
        if not post:
            return False, "Пост не найден"

        if post.status == NewsPostStatus.PUBLISHED:
            return False, "Пост уже опубликован"

        post.status = NewsPostStatus.PUBLISHED
        post.published_at = utc_now()
        post.updated_by = published_by
        post.updated_at = utc_now()

        await self.session.commit()

        # Audit log
        await self._log_audit(
            AuditActionType.NEWS_PUBLISHED,
            "news_post",
            str(post_id),
            published_by,
            {"title": post.title_ru}
        )

        return True, "Пост опубликован"

    async def archive_post(
        self,
        post_id: int,
        archived_by: int
    ) -> Tuple[bool, str]:
        """Archive a post."""
        post = await self.get_post(post_id)
        if not post:
            return False, "Пост не найден"

        post.status = NewsPostStatus.ARCHIVED
        post.updated_by = archived_by
        post.updated_at = utc_now()

        await self.session.commit()
        return True, "Пост архивирован"

    async def delete_post(self, post_id: int) -> bool:
        """Delete post and related data."""
        from sqlalchemy import delete

        post = await self.get_post(post_id)
        if not post:
            return False

        # Delete related data
        await self.session.execute(
            delete(NewsAttachment).where(NewsAttachment.post_id == post_id)
        )
        await self.session.execute(
            delete(NewsReaction).where(NewsReaction.post_id == post_id)
        )
        await self.session.execute(
            delete(NewsComment).where(NewsComment.post_id == post_id)
        )
        await self.session.execute(
            delete(NewsView).where(NewsView.post_id == post_id)
        )

        await self.session.delete(post)
        await self.session.commit()
        return True

    # ============ Reaction Methods ============

    async def add_reaction(
        self,
        post_id: int,
        user_id: int,
        reaction_type: ReactionType
    ) -> NewsReaction:
        """Add or update user's reaction to post."""
        # Check existing reaction
        result = await self.session.execute(
            select(NewsReaction).where(
                NewsReaction.post_id == post_id,
                NewsReaction.user_id == user_id
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            # Update reaction type
            existing.reaction_type = reaction_type
            existing.created_at = utc_now()
            await self.session.commit()
            await self.session.refresh(existing)
            return existing

        # Create new reaction
        reaction = NewsReaction(
            post_id=post_id,
            user_id=user_id,
            reaction_type=reaction_type
        )
        self.session.add(reaction)

        # Update post reaction count
        post = await self.get_post(post_id)
        if post:
            post.reactions_count += 1

        await self.session.commit()
        await self.session.refresh(reaction)
        return reaction

    async def remove_reaction(
        self,
        post_id: int,
        user_id: int
    ) -> bool:
        """Remove user's reaction from post."""
        result = await self.session.execute(
            select(NewsReaction).where(
                NewsReaction.post_id == post_id,
                NewsReaction.user_id == user_id
            )
        )
        reaction = result.scalar_one_or_none()

        if not reaction:
            return False

        await self.session.delete(reaction)

        # Update post reaction count
        post = await self.get_post(post_id)
        if post and post.reactions_count > 0:
            post.reactions_count -= 1

        await self.session.commit()
        return True

    # ============ Comment Methods ============

    async def add_comment(
        self,
        post_id: int,
        user_id: int,
        content: str,
        parent_id: Optional[int] = None
    ) -> NewsComment:
        """Add comment to post."""
        comment = NewsComment(
            post_id=post_id,
            user_id=user_id,
            content=content,
            parent_id=parent_id
        )
        self.session.add(comment)

        # Update post comment count
        post = await self.get_post(post_id)
        if post:
            post.comments_count += 1

        await self.session.commit()
        await self.session.refresh(comment)
        return comment

    async def get_comments(
        self,
        post_id: int,
        current_user_id: Optional[int] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[dict]:
        """Get comments for post with user info."""
        # Get top-level comments
        result = await self.session.execute(
            select(NewsComment, User.full_name)
            .join(User, NewsComment.user_id == User.id)
            .where(
                NewsComment.post_id == post_id,
                NewsComment.parent_id == None,
                NewsComment.is_hidden == False
            )
            .order_by(NewsComment.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        rows = result.all()

        comments = []
        for comment, user_name in rows:
            # Check if current user liked this comment
            is_liked = False
            if current_user_id:
                like_result = await self.session.execute(
                    select(NewsCommentLike).where(
                        NewsCommentLike.comment_id == comment.id,
                        NewsCommentLike.user_id == current_user_id
                    )
                )
                is_liked = like_result.scalar_one_or_none() is not None

            # Get replies
            replies_result = await self.session.execute(
                select(NewsComment, User.full_name)
                .join(User, NewsComment.user_id == User.id)
                .where(
                    NewsComment.parent_id == comment.id,
                    NewsComment.is_hidden == False
                )
                .order_by(NewsComment.created_at.asc())
            )
            replies_rows = replies_result.all()

            replies = []
            for reply, reply_user_name in replies_rows:
                reply_is_liked = False
                if current_user_id:
                    reply_like_result = await self.session.execute(
                        select(NewsCommentLike).where(
                            NewsCommentLike.comment_id == reply.id,
                            NewsCommentLike.user_id == current_user_id
                        )
                    )
                    reply_is_liked = reply_like_result.scalar_one_or_none() is not None

                replies.append({
                    **reply.__dict__,
                    "user_name": reply_user_name,
                    "is_liked_by_me": reply_is_liked,
                    "replies": []
                })

            comments.append({
                **comment.__dict__,
                "user_name": user_name,
                "is_liked_by_me": is_liked,
                "replies": replies
            })

        return comments

    async def update_comment(
        self,
        comment_id: int,
        user_id: int,
        content: str
    ) -> Optional[NewsComment]:
        """Update comment (only by author)."""
        result = await self.session.execute(
            select(NewsComment).where(NewsComment.id == comment_id)
        )
        comment = result.scalar_one_or_none()

        if not comment or comment.user_id != user_id:
            return None

        comment.content = content
        comment.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(comment)
        return comment

    async def hide_comment(
        self,
        comment_id: int,
        hidden_by: int,
        reason: str
    ) -> Optional[NewsComment]:
        """Hide comment (moderation)."""
        result = await self.session.execute(
            select(NewsComment).where(NewsComment.id == comment_id)
        )
        comment = result.scalar_one_or_none()

        if not comment:
            return None

        comment.is_hidden = True
        comment.hidden_reason = reason
        comment.hidden_by = hidden_by
        comment.updated_at = utc_now()

        # Update post comment count
        post = await self.get_post(comment.post_id)
        if post and post.comments_count > 0:
            post.comments_count -= 1

        await self.session.commit()
        await self.session.refresh(comment)
        return comment

    async def like_comment(
        self,
        comment_id: int,
        user_id: int
    ) -> bool:
        """Like a comment."""
        # Check existing like
        result = await self.session.execute(
            select(NewsCommentLike).where(
                NewsCommentLike.comment_id == comment_id,
                NewsCommentLike.user_id == user_id
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            return True  # Already liked

        like = NewsCommentLike(
            comment_id=comment_id,
            user_id=user_id
        )
        self.session.add(like)

        # Update comment likes count
        comment_result = await self.session.execute(
            select(NewsComment).where(NewsComment.id == comment_id)
        )
        comment = comment_result.scalar_one_or_none()
        if comment:
            comment.likes_count += 1

        await self.session.commit()
        return True

    async def unlike_comment(
        self,
        comment_id: int,
        user_id: int
    ) -> bool:
        """Unlike a comment."""
        result = await self.session.execute(
            select(NewsCommentLike).where(
                NewsCommentLike.comment_id == comment_id,
                NewsCommentLike.user_id == user_id
            )
        )
        like = result.scalar_one_or_none()

        if not like:
            return False

        await self.session.delete(like)

        # Update comment likes count
        comment_result = await self.session.execute(
            select(NewsComment).where(NewsComment.id == comment_id)
        )
        comment = comment_result.scalar_one_or_none()
        if comment and comment.likes_count > 0:
            comment.likes_count -= 1

        await self.session.commit()
        return True

    # ============ View Methods ============

    async def record_view(
        self,
        post_id: int,
        user_id: int
    ) -> bool:
        """Record post view (once per user)."""
        # Check existing view
        result = await self.session.execute(
            select(NewsView).where(
                NewsView.post_id == post_id,
                NewsView.user_id == user_id
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            return False  # Already viewed

        view = NewsView(
            post_id=post_id,
            user_id=user_id
        )
        self.session.add(view)

        # Update post view count
        post = await self.get_post(post_id)
        if post:
            post.views_count += 1

        await self.session.commit()
        return True

    # ============ Attachment Methods ============

    async def add_attachment(
        self,
        post_id: int,
        file_url: str,
        file_name: str,
        file_type: str,
        **kwargs
    ) -> NewsAttachment:
        """Add attachment to post."""
        attachment = NewsAttachment(
            post_id=post_id,
            file_url=file_url,
            file_name=file_name,
            file_type=file_type,
            **kwargs
        )
        self.session.add(attachment)
        await self.session.commit()
        await self.session.refresh(attachment)
        return attachment

    async def delete_attachment(self, attachment_id: int) -> bool:
        """Delete attachment."""
        result = await self.session.execute(
            select(NewsAttachment).where(NewsAttachment.id == attachment_id)
        )
        attachment = result.scalar_one_or_none()

        if not attachment:
            return False

        await self.session.delete(attachment)
        await self.session.commit()
        return True

    # ============ Templates ============

    async def create_template(
        self,
        name: str,
        title_ru: str,
        content_ru: str,
        created_by: int,
        **kwargs
    ) -> "NewsPostTemplate":
        """Create a news post template."""
        from app.models.news import NewsPostTemplate
        from app.utils.datetime_utils import utc_now

        template = NewsPostTemplate(
            name=name,
            title_ru=title_ru,
            content_ru=content_ru,
            created_by=created_by,
            created_at=utc_now(),
            updated_at=utc_now(),
            **kwargs
        )
        self.session.add(template)
        await self.session.commit()
        await self.session.refresh(template)
        return template

    async def get_template(self, template_id: int) -> Optional["NewsPostTemplate"]:
        """Get template by ID."""
        from app.models.news import NewsPostTemplate

        result = await self.session.execute(
            select(NewsPostTemplate).where(NewsPostTemplate.id == template_id)
        )
        return result.scalar_one_or_none()

    async def list_templates(
        self,
        active_only: bool = True,
        created_by: Optional[int] = None,
        limit: int = 50
    ) -> List["NewsPostTemplate"]:
        """List available templates."""
        from app.models.news import NewsPostTemplate

        query = select(NewsPostTemplate)

        if active_only:
            query = query.where(NewsPostTemplate.is_active == True)

        if created_by:
            query = query.where(
                or_(
                    NewsPostTemplate.created_by == created_by,
                    NewsPostTemplate.is_system == True
                )
            )

        query = query.order_by(NewsPostTemplate.name).limit(limit)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_template(
        self,
        template_id: int,
        **kwargs
    ) -> Optional["NewsPostTemplate"]:
        """Update template."""
        from app.utils.datetime_utils import utc_now

        template = await self.get_template(template_id)
        if not template:
            return None

        for key, value in kwargs.items():
            if hasattr(template, key) and value is not None:
                setattr(template, key, value)

        template.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(template)
        return template

    async def delete_template(self, template_id: int) -> bool:
        """Delete (deactivate) template."""
        template = await self.get_template(template_id)
        if not template or template.is_system:
            return False

        template.is_active = False
        await self.session.commit()
        return True

    async def create_post_from_template(
        self,
        template_id: int,
        created_by: int,
        overrides: dict = None
    ) -> Optional[NewsPost]:
        """Create a new post from template."""
        from app.utils.datetime_utils import utc_now

        template = await self.get_template(template_id)
        if not template:
            return None

        # Increment usage count
        template.usage_count += 1

        # Build post data from template
        post_data = {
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
            "target_roles": template.target_roles,
            "target_stores": template.target_stores,
        }

        # Apply overrides
        if overrides:
            for key, value in overrides.items():
                if value is not None:
                    post_data[key] = value

        # Create post as draft
        post = NewsPost(
            created_by=created_by,
            status=NewsPostStatus.DRAFT,
            created_at=utc_now(),
            updated_at=utc_now(),
            **post_data
        )
        self.session.add(post)
        await self.session.commit()
        await self.session.refresh(post)

        return post

    # ============ Helper Methods ============

    async def _log_audit(
        self,
        action_type: AuditActionType,
        entity_type: str,
        entity_id: str,
        user_id: int,
        details: dict
    ):
        """Create audit log entry."""
        try:
            log = AuditLog(
                action_type=action_type,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_user_id=user_id,
                payload_json=json.dumps(details, ensure_ascii=False)
            )
            self.session.add(log)
            await self.session.commit()
        except Exception as e:
            logger.error(f"Failed to create audit log: {e}")
