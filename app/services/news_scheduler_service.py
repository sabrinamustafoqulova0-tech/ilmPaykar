"""
News Scheduler Service - automatic publishing of scheduled posts.
"""

import logging
from datetime import datetime
from typing import List, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, and_

from app.models.news import NewsPost, NewsPostStatus
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


class NewsSchedulerService:
    """Service for handling scheduled news publishing."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_posts_to_publish(self) -> List[NewsPost]:
        """Get all posts that should be published now."""
        now = utc_now()

        result = await self.session.execute(
            select(NewsPost).where(
                and_(
                    NewsPost.status == NewsPostStatus.SCHEDULED,
                    NewsPost.scheduled_at.is_not(None),
                    NewsPost.scheduled_at <= now
                )
            )
        )
        return list(result.scalars().all())

    async def publish_scheduled_posts(self) -> dict:
        """Publish all posts that are due for publishing."""
        posts = await self.get_posts_to_publish()

        published = []
        failed = []

        for post in posts:
            try:
                await self._publish_post(post)
                published.append(post.id)
                logger.info(f"Auto-published post {post.id}: {post.title_ru[:50]}")
            except Exception as e:
                failed.append({"id": post.id, "error": str(e)})
                logger.error(f"Failed to auto-publish post {post.id}: {e}")

        if published:
            await self.session.commit()

        return {
            "published_count": len(published),
            "published_ids": published,
            "failed_count": len(failed),
            "failed": failed
        }

    async def _publish_post(self, post: NewsPost) -> None:
        """Publish a single post."""
        now = utc_now()
        post.status = NewsPostStatus.PUBLISHED
        post.published_at = now
        post.updated_at = now

        # Send notifications if post is marked as important
        if post.is_important:
            await self._send_publication_notifications(post)

    async def _send_publication_notifications(self, post: NewsPost) -> None:
        """Send notifications for important posts."""
        # Import here to avoid circular imports
        from app.services.notification_service import NotificationService
        from app.models.notification import NotificationType

        try:
            # Get target users based on post targeting
            target_user_ids = await self._get_target_user_ids(post)

            if not target_user_ids:
                logger.warning(f"No target users for post {post.id}")
                return

            notification_service = NotificationService(self.session)

            for user_id in target_user_ids:
                await notification_service.create_notification(
                    user_id=user_id,
                    notification_type=NotificationType.NEWS_IMPORTANT,
                    title_ru="Важная новость",
                    title_tj="Хабари муҳим",
                    message_ru=post.title_ru,
                    message_tj=post.title_tj or post.title_ru,
                    reference_type="news_post",
                    reference_id=post.id,
                    send_push=True
                )

            logger.info(f"Sent notifications for post {post.id} to {len(target_user_ids)} users")

        except Exception as e:
            logger.error(f"Failed to send notifications for post {post.id}: {e}")

    async def _get_target_user_ids(self, post: NewsPost) -> List[int]:
        """Get list of user IDs that should receive notification."""
        import json
        from app.models.user import User, UserStatus
        from app.models.user_roles import UserRole

        query = select(User.id).where(User.status == UserStatus.active)

        # Apply role targeting
        if post.target_roles:
            target_roles = json.loads(post.target_roles)
            if target_roles:
                role_subquery = select(UserRole.user_id).where(
                    UserRole.role_id.in_(target_roles)
                )
                query = query.where(User.id.in_(role_subquery))

        # Apply store targeting
        if post.target_stores:
            target_stores = json.loads(post.target_stores)
            if target_stores:
                query = query.where(User.store_id.in_(target_stores))

        result = await self.session.execute(query)
        return [row[0] for row in result.all()]

    async def get_scheduled_posts(
        self,
        limit: int = 50,
        include_past_due: bool = False
    ) -> List[dict]:
        """Get list of scheduled posts."""
        now = utc_now()

        query = select(NewsPost).where(
            NewsPost.status == NewsPostStatus.SCHEDULED
        )

        if not include_past_due:
            query = query.where(NewsPost.scheduled_at > now)

        query = query.order_by(NewsPost.scheduled_at).limit(limit)

        result = await self.session.execute(query)
        posts = list(result.scalars().all())

        return [
            {
                "id": p.id,
                "title_ru": p.title_ru,
                "title_tj": p.title_tj,
                "scheduled_at": p.scheduled_at,
                "is_past_due": p.scheduled_at < now if p.scheduled_at else False,
                "is_important": p.is_important,
                "created_by": p.created_by
            }
            for p in posts
        ]

    async def reschedule_post(
        self,
        post_id: int,
        new_scheduled_at: datetime
    ) -> Optional[NewsPost]:
        """Reschedule a post to a new time."""
        result = await self.session.execute(
            select(NewsPost).where(NewsPost.id == post_id)
        )
        post = result.scalar_one_or_none()

        if not post:
            return None

        if post.status != NewsPostStatus.SCHEDULED:
            raise ValueError("Only scheduled posts can be rescheduled")

        post.scheduled_at = new_scheduled_at
        post.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(post)

        return post

    async def cancel_scheduled_post(self, post_id: int) -> Optional[NewsPost]:
        """Cancel scheduled post and return to draft."""
        result = await self.session.execute(
            select(NewsPost).where(NewsPost.id == post_id)
        )
        post = result.scalar_one_or_none()

        if not post:
            return None

        if post.status != NewsPostStatus.SCHEDULED:
            raise ValueError("Only scheduled posts can be cancelled")

        post.status = NewsPostStatus.DRAFT
        post.scheduled_at = None
        post.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(post)

        return post
