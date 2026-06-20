"""
Social features services: Discussions, Achievement Feed.
"""

import logging
from datetime import datetime
from typing import Optional, List, Dict, Any

from app.utils.datetime_utils import utc_now
from sqlalchemy import select, update, and_, or_, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.social import (
    CourseDiscussion, DiscussionReply, DiscussionVote, DiscussionMention,
    DiscussionSubscription, DiscussionStatus,
    AchievementFeedItem, AchievementCongratulation, AchievementShare,
    UserPrivacySettings, AchievementVisibility
)
from app.models.user import User

logger = logging.getLogger(__name__)


class DiscussionService:
    """Service for course discussions."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Discussions ============

    async def create_discussion(
        self,
        course_id: int,
        author_id: int,
        title: str,
        content: str,
        module_id: Optional[int] = None,
        discussion_type: str = "question"
    ) -> CourseDiscussion:
        """Create a discussion thread."""
        discussion = CourseDiscussion(
            course_id=course_id,
            module_id=module_id,
            author_id=author_id,
            title=title,
            content=content,
            discussion_type=discussion_type
        )
        self.session.add(discussion)
        await self.session.commit()
        await self.session.refresh(discussion)

        # Auto-subscribe author
        await self._subscribe_user(discussion.id, author_id)

        return discussion

    async def get_discussion(self, discussion_id: int) -> Optional[CourseDiscussion]:
        """Get discussion by ID."""
        result = await self.session.execute(
            select(CourseDiscussion).where(CourseDiscussion.id == discussion_id)
        )
        return result.scalar_one_or_none()

    async def list_discussions(
        self,
        course_id: int,
        module_id: Optional[int] = None,
        discussion_type: Optional[str] = None,
        status: Optional[DiscussionStatus] = None,
        skip: int = 0,
        limit: int = 20
    ) -> Dict[str, Any]:
        """List discussions for a course."""
        conditions = [CourseDiscussion.course_id == course_id]

        if module_id:
            conditions.append(CourseDiscussion.module_id == module_id)
        if discussion_type:
            conditions.append(CourseDiscussion.discussion_type == discussion_type)
        if status:
            conditions.append(CourseDiscussion.status == status)
        else:
            conditions.append(CourseDiscussion.status != DiscussionStatus.HIDDEN)

        # Count
        count_result = await self.session.execute(
            select(func.count(CourseDiscussion.id)).where(and_(*conditions))
        )
        total = count_result.scalar()

        # Get discussions
        result = await self.session.execute(
            select(CourseDiscussion)
            .where(and_(*conditions))
            .order_by(
                desc(CourseDiscussion.is_pinned),
                desc(CourseDiscussion.last_activity_at)
            )
            .offset(skip)
            .limit(limit)
        )
        discussions = result.scalars().all()

        return {
            "items": list(discussions),
            "total": total,
            "skip": skip,
            "limit": limit
        }

    async def increment_view_count(self, discussion_id: int) -> None:
        """Increment view count."""
        await self.session.execute(
            update(CourseDiscussion)
            .where(CourseDiscussion.id == discussion_id)
            .values(view_count=CourseDiscussion.view_count + 1)
        )
        await self.session.commit()

    # ============ Replies ============

    async def create_reply(
        self,
        discussion_id: int,
        author_id: int,
        content: str,
        parent_id: Optional[int] = None
    ) -> DiscussionReply:
        """Create a reply to discussion."""
        reply = DiscussionReply(
            discussion_id=discussion_id,
            author_id=author_id,
            content=content,
            parent_id=parent_id
        )
        self.session.add(reply)

        # Update discussion stats
        await self.session.execute(
            update(CourseDiscussion)
            .where(CourseDiscussion.id == discussion_id)
            .values(
                reply_count=CourseDiscussion.reply_count + 1,
                last_activity_at=utc_now()
            )
        )

        await self.session.commit()
        await self.session.refresh(reply)

        # Process mentions
        await self._process_mentions(content, author_id, discussion_id=discussion_id, reply_id=reply.id)

        return reply

    async def get_replies(
        self,
        discussion_id: int,
        skip: int = 0,
        limit: int = 50
    ) -> List[DiscussionReply]:
        """Get replies for a discussion."""
        result = await self.session.execute(
            select(DiscussionReply)
            .where(
                and_(
                    DiscussionReply.discussion_id == discussion_id,
                    DiscussionReply.is_hidden == False
                )
            )
            .order_by(DiscussionReply.created_at)
            .offset(skip)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def accept_answer(
        self,
        discussion_id: int,
        reply_id: int,
        user_id: int
    ) -> bool:
        """Accept a reply as the answer (by discussion author)."""
        discussion = await self.get_discussion(discussion_id)
        if not discussion or discussion.author_id != user_id:
            return False

        # Unaccept previous answer if any
        await self.session.execute(
            update(DiscussionReply)
            .where(
                and_(
                    DiscussionReply.discussion_id == discussion_id,
                    DiscussionReply.is_accepted == True
                )
            )
            .values(is_accepted=False)
        )

        # Accept new answer
        await self.session.execute(
            update(DiscussionReply)
            .where(DiscussionReply.id == reply_id)
            .values(is_accepted=True)
        )

        # Update discussion
        discussion.is_answered = True
        discussion.accepted_answer_id = reply_id
        discussion.updated_at = utc_now()

        await self.session.commit()
        return True

    # ============ Voting ============

    async def vote(
        self,
        user_id: int,
        vote_type: int,  # 1 or -1
        discussion_id: Optional[int] = None,
        reply_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Vote on discussion or reply."""
        # Check existing vote
        conditions = [DiscussionVote.user_id == user_id]
        if discussion_id:
            conditions.append(DiscussionVote.discussion_id == discussion_id)
        if reply_id:
            conditions.append(DiscussionVote.reply_id == reply_id)

        result = await self.session.execute(
            select(DiscussionVote).where(and_(*conditions))
        )
        existing_vote = result.scalar_one_or_none()

        vote_change = vote_type

        if existing_vote:
            if existing_vote.vote_type == vote_type:
                # Remove vote
                await self.session.delete(existing_vote)
                vote_change = -vote_type
            else:
                # Change vote
                existing_vote.vote_type = vote_type
                vote_change = vote_type * 2
        else:
            # New vote
            new_vote = DiscussionVote(
                user_id=user_id,
                discussion_id=discussion_id,
                reply_id=reply_id,
                vote_type=vote_type
            )
            self.session.add(new_vote)

        # Update upvote count
        if discussion_id:
            await self.session.execute(
                update(CourseDiscussion)
                .where(CourseDiscussion.id == discussion_id)
                .values(upvote_count=CourseDiscussion.upvote_count + vote_change)
            )
        if reply_id:
            await self.session.execute(
                update(DiscussionReply)
                .where(DiscussionReply.id == reply_id)
                .values(upvote_count=DiscussionReply.upvote_count + vote_change)
            )

        await self.session.commit()

        return {"vote_change": vote_change}

    # ============ Subscriptions ============

    async def _subscribe_user(self, discussion_id: int, user_id: int) -> None:
        """Subscribe user to discussion."""
        existing = await self.session.execute(
            select(DiscussionSubscription).where(
                and_(
                    DiscussionSubscription.discussion_id == discussion_id,
                    DiscussionSubscription.user_id == user_id
                )
            )
        )
        if not existing.scalar_one_or_none():
            sub = DiscussionSubscription(
                discussion_id=discussion_id,
                user_id=user_id
            )
            self.session.add(sub)

    async def _process_mentions(
        self,
        content: str,
        author_id: int,
        discussion_id: Optional[int] = None,
        reply_id: Optional[int] = None
    ) -> None:
        """Process @mentions in content."""
        import re
        mentions = re.findall(r'@(\w+)', content)

        if not mentions:
            return

        # Find users by username or name
        for username in mentions:
            result = await self.session.execute(
                select(User).where(
                    or_(
                        User.first_name.ilike(f"%{username}%"),
                        User.last_name.ilike(f"%{username}%")
                    )
                ).limit(1)
            )
            user = result.scalar_one_or_none()

            if user and user.id != author_id:
                mention = DiscussionMention(
                    discussion_id=discussion_id,
                    reply_id=reply_id,
                    mentioned_by_id=author_id,
                    mentioned_user_id=user.id
                )
                self.session.add(mention)

    # ============ Moderation ============

    async def hide_content(
        self,
        moderator_id: int,
        reason: str,
        discussion_id: Optional[int] = None,
        reply_id: Optional[int] = None
    ) -> bool:
        """Hide discussion or reply."""
        if discussion_id:
            await self.session.execute(
                update(CourseDiscussion)
                .where(CourseDiscussion.id == discussion_id)
                .values(status=DiscussionStatus.HIDDEN)
            )
        if reply_id:
            await self.session.execute(
                update(DiscussionReply)
                .where(DiscussionReply.id == reply_id)
                .values(
                    is_hidden=True,
                    hidden_reason=reason,
                    hidden_by=moderator_id
                )
            )

        await self.session.commit()
        return True


class AchievementFeedService:
    """Service for achievement feed operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_feed_item(
        self,
        user_id: int,
        achievement_type: str,
        title_ru: str,
        title_tj: Optional[str] = None,
        description_ru: Optional[str] = None,
        description_tj: Optional[str] = None,
        icon: Optional[str] = None,
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None,
        points_earned: int = 0
    ) -> AchievementFeedItem:
        """Create achievement feed item."""
        # Get user's default visibility
        privacy = await self._get_privacy_settings(user_id)
        visibility = privacy.default_achievement_visibility if privacy else AchievementVisibility.PUBLIC

        item = AchievementFeedItem(
            user_id=user_id,
            achievement_type=achievement_type,
            title_ru=title_ru,
            title_tj=title_tj,
            description_ru=description_ru,
            description_tj=description_tj,
            icon=icon,
            reference_type=reference_type,
            reference_id=reference_id,
            points_earned=points_earned,
            visibility=visibility
        )
        self.session.add(item)
        await self.session.commit()
        await self.session.refresh(item)
        return item

    async def get_feed(
        self,
        viewer_id: int,
        user_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 20
    ) -> Dict[str, Any]:
        """Get achievement feed."""
        conditions = [AchievementFeedItem.is_hidden_by_user == False]

        if user_id:
            # Viewing specific user's achievements
            conditions.append(AchievementFeedItem.user_id == user_id)

            if user_id != viewer_id:
                # Check privacy - only show public or team (if same store)
                conditions.append(
                    AchievementFeedItem.visibility.in_([
                        AchievementVisibility.PUBLIC,
                        AchievementVisibility.TEAM
                    ])
                )
        else:
            # General feed - only public
            conditions.append(AchievementFeedItem.visibility == AchievementVisibility.PUBLIC)

        # Count
        count_result = await self.session.execute(
            select(func.count(AchievementFeedItem.id)).where(and_(*conditions))
        )
        total = count_result.scalar()

        # Get items
        result = await self.session.execute(
            select(AchievementFeedItem)
            .where(and_(*conditions))
            .order_by(desc(AchievementFeedItem.created_at))
            .offset(skip)
            .limit(limit)
        )
        items = result.scalars().all()

        return {
            "items": list(items),
            "total": total,
            "skip": skip,
            "limit": limit
        }

    async def congratulate(
        self,
        feed_item_id: int,
        user_id: int,
        reaction_type: str = "congrats"
    ) -> bool:
        """Add congratulation to achievement."""
        # Check if already congratulated
        result = await self.session.execute(
            select(AchievementCongratulation).where(
                and_(
                    AchievementCongratulation.feed_item_id == feed_item_id,
                    AchievementCongratulation.user_id == user_id
                )
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            # Update reaction type
            existing.reaction_type = reaction_type
        else:
            # New congratulation
            congrat = AchievementCongratulation(
                feed_item_id=feed_item_id,
                user_id=user_id,
                reaction_type=reaction_type
            )
            self.session.add(congrat)

            # Update count
            await self.session.execute(
                update(AchievementFeedItem)
                .where(AchievementFeedItem.id == feed_item_id)
                .values(congratulations_count=AchievementFeedItem.congratulations_count + 1)
            )

        await self.session.commit()
        return True

    async def record_share(
        self,
        feed_item_id: int,
        user_id: int,
        platform: str
    ) -> str:
        """Record achievement share."""
        share = AchievementShare(
            feed_item_id=feed_item_id,
            user_id=user_id,
            share_platform=platform
        )
        self.session.add(share)

        # Update share count
        await self.session.execute(
            update(AchievementFeedItem)
            .where(AchievementFeedItem.id == feed_item_id)
            .values(share_count=AchievementFeedItem.share_count + 1)
        )

        await self.session.commit()

        # Generate share URL
        from app.core.config import settings
        return f"{settings.FRONTEND_URL}/achievements/{feed_item_id}"

    async def hide_achievement(self, feed_item_id: int, user_id: int) -> bool:
        """Hide achievement from feed."""
        result = await self.session.execute(
            select(AchievementFeedItem).where(
                and_(
                    AchievementFeedItem.id == feed_item_id,
                    AchievementFeedItem.user_id == user_id
                )
            )
        )
        item = result.scalar_one_or_none()

        if item:
            item.is_hidden_by_user = True
            await self.session.commit()
            return True
        return False

    async def update_visibility(
        self,
        feed_item_id: int,
        user_id: int,
        visibility: AchievementVisibility
    ) -> bool:
        """Update achievement visibility."""
        result = await self.session.execute(
            select(AchievementFeedItem).where(
                and_(
                    AchievementFeedItem.id == feed_item_id,
                    AchievementFeedItem.user_id == user_id
                )
            )
        )
        item = result.scalar_one_or_none()

        if item:
            item.visibility = visibility
            await self.session.commit()
            return True
        return False

    # ============ Privacy Settings ============

    async def _get_privacy_settings(self, user_id: int) -> Optional[UserPrivacySettings]:
        """Get user's privacy settings."""
        result = await self.session.execute(
            select(UserPrivacySettings).where(UserPrivacySettings.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_or_create_privacy_settings(self, user_id: int) -> UserPrivacySettings:
        """Get or create user's privacy settings."""
        settings = await self._get_privacy_settings(user_id)

        if not settings:
            settings = UserPrivacySettings(user_id=user_id)
            self.session.add(settings)
            await self.session.commit()
            await self.session.refresh(settings)

        return settings

    async def update_privacy_settings(
        self,
        user_id: int,
        **kwargs
    ) -> UserPrivacySettings:
        """Update privacy settings."""
        settings = await self.get_or_create_privacy_settings(user_id)

        for key, value in kwargs.items():
            if hasattr(settings, key) and value is not None:
                setattr(settings, key, value)

        settings.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(settings)

        return settings
