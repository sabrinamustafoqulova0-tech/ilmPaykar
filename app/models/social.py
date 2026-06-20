"""
Social features models: Discussions, Achievement Feed.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List
from sqlmodel import SQLModel, Field
from enum import Enum


# ============ Course Discussions ============

class DiscussionStatus(str, Enum):
    """Status of discussion thread."""
    OPEN = "open"
    CLOSED = "closed"
    LOCKED = "locked"  # No new replies
    HIDDEN = "hidden"  # Hidden by moderator


class CourseDiscussion(SQLModel, table=True):
    """Discussion thread for a course or module."""

    __tablename__ = "course_discussions"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Context
    course_id: int = Field(foreign_key="courses.id", index=True)
    module_id: Optional[int] = Field(default=None, foreign_key="course_modules.id", index=True)

    # Author
    author_id: int = Field(foreign_key="users.id", index=True)

    # Content
    title: str = Field(max_length=255)
    content: str = Field(max_length=5000)

    # Type
    discussion_type: str = Field(default="question", max_length=20)  # question, discussion, announcement

    # Status
    status: DiscussionStatus = Field(default=DiscussionStatus.OPEN)
    is_pinned: bool = Field(default=False)
    is_answered: bool = Field(default=False)  # For questions
    accepted_answer_id: Optional[int] = Field(default=None)

    # Stats
    reply_count: int = Field(default=0)
    view_count: int = Field(default=0)
    upvote_count: int = Field(default=0)
    last_activity_at: datetime = Field(default_factory=utc_now)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)


class DiscussionReply(SQLModel, table=True):
    """Reply to a discussion thread."""

    __tablename__ = "discussion_replies"

    id: Optional[int] = Field(default=None, primary_key=True)
    discussion_id: int = Field(foreign_key="course_discussions.id", index=True)
    parent_id: Optional[int] = Field(default=None, foreign_key="discussion_replies.id", index=True)

    # Author
    author_id: int = Field(foreign_key="users.id", index=True)

    # Content
    content: str = Field(max_length=5000)

    # Status
    is_accepted: bool = Field(default=False)  # Accepted answer
    is_hidden: bool = Field(default=False)
    hidden_reason: Optional[str] = Field(default=None, max_length=255)
    hidden_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Stats
    upvote_count: int = Field(default=0)

    # Edit tracking
    is_edited: bool = Field(default=False)
    edited_at: Optional[datetime] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)


class DiscussionVote(SQLModel, table=True):
    """Upvote/downvote on discussion or reply."""

    __tablename__ = "discussion_votes"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Target
    discussion_id: Optional[int] = Field(default=None, foreign_key="course_discussions.id", index=True)
    reply_id: Optional[int] = Field(default=None, foreign_key="discussion_replies.id", index=True)

    # Vote
    vote_type: int = Field()  # 1 = upvote, -1 = downvote

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


class DiscussionMention(SQLModel, table=True):
    """@mention in discussion."""

    __tablename__ = "discussion_mentions"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Context
    discussion_id: Optional[int] = Field(default=None, foreign_key="course_discussions.id", index=True)
    reply_id: Optional[int] = Field(default=None, foreign_key="discussion_replies.id", index=True)

    # Who mentioned whom
    mentioned_by_id: int = Field(foreign_key="users.id")
    mentioned_user_id: int = Field(foreign_key="users.id", index=True)

    # Notification
    is_read: bool = Field(default=False)
    read_at: Optional[datetime] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


class DiscussionSubscription(SQLModel, table=True):
    """User subscription to discussion thread."""

    __tablename__ = "discussion_subscriptions"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    discussion_id: int = Field(foreign_key="course_discussions.id", index=True)

    # Settings
    notify_on_reply: bool = Field(default=True)
    notify_on_mention: bool = Field(default=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


# ============ Achievement Feed ============

class AchievementVisibility(str, Enum):
    """Visibility level for achievements."""
    PUBLIC = "public"       # Visible to everyone
    TEAM = "team"          # Visible to same department/store
    PRIVATE = "private"    # Only visible to user


class AchievementFeedItem(SQLModel, table=True):
    """Item in the achievement feed."""

    __tablename__ = "achievement_feed_items"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Achievement info
    achievement_type: str = Field(max_length=50)  # badge, level_up, course_completed, streak, leaderboard
    title_ru: str = Field(max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    icon: Optional[str] = Field(default=None, max_length=50)

    # Reference
    reference_type: Optional[str] = Field(default=None, max_length=50)
    reference_id: Optional[int] = Field(default=None)

    # Points/stats
    points_earned: int = Field(default=0)

    # Visibility
    visibility: AchievementVisibility = Field(default=AchievementVisibility.PUBLIC)
    is_hidden_by_user: bool = Field(default=False)

    # Engagement
    congratulations_count: int = Field(default=0)
    share_count: int = Field(default=0)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)


class AchievementCongratulation(SQLModel, table=True):
    """Congratulation (like) on achievement."""

    __tablename__ = "achievement_congratulations"

    id: Optional[int] = Field(default=None, primary_key=True)
    feed_item_id: int = Field(foreign_key="achievement_feed_items.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Reaction type
    reaction_type: str = Field(default="congrats", max_length=20)  # congrats, fire, clap, heart

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


class AchievementShare(SQLModel, table=True):
    """Share record for achievement."""

    __tablename__ = "achievement_shares"

    id: Optional[int] = Field(default=None, primary_key=True)
    feed_item_id: int = Field(foreign_key="achievement_feed_items.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Share destination
    share_platform: str = Field(max_length=50)  # telegram, whatsapp, link

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


class UserPrivacySettings(SQLModel, table=True):
    """User privacy settings for social features."""

    __tablename__ = "user_privacy_settings"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)

    # Achievement visibility
    default_achievement_visibility: AchievementVisibility = Field(
        default=AchievementVisibility.PUBLIC
    )
    show_in_leaderboard: bool = Field(default=True)
    show_level: bool = Field(default=True)
    show_points: bool = Field(default=True)
    show_badges: bool = Field(default=True)
    show_streak: bool = Field(default=True)

    # Activity visibility
    show_course_progress: bool = Field(default=True)
    show_completed_courses: bool = Field(default=True)

    # Mentions
    allow_mentions: bool = Field(default=True)
    mention_notifications: bool = Field(default=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
