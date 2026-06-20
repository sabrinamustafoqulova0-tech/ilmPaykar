"""
News Feed models - posts, categories, reactions, comments.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class NewsPostStatus(str, Enum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class ReactionType(str, Enum):
    LIKE = "like"           # 👍
    LOVE = "love"           # ❤️
    CELEBRATE = "celebrate" # 🎉
    INSIGHTFUL = "insightful"  # 💡
    CURIOUS = "curious"     # 🤔


class NewsCategory(SQLModel, table=True):
    """News category for organization."""

    __tablename__ = "news_categories"

    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(max_length=50, unique=True)
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    icon: Optional[str] = Field(default=None, max_length=50, description="Icon name or emoji")
    color: Optional[str] = Field(default=None, max_length=20, description="Hex color code")
    sort_order: int = Field(default=0)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    posts: List["NewsPost"] = Relationship(back_populates="category")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class NewsPost(SQLModel, table=True):
    """News post / announcement."""

    __tablename__ = "news_posts"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Content
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    content_ru: str = Field(description="Rich text content (HTML)")
    content_tj: Optional[str] = Field(default=None, description="Rich text content (HTML)")
    excerpt_ru: Optional[str] = Field(default=None, max_length=500, description="Short preview")
    excerpt_tj: Optional[str] = Field(default=None, max_length=500)

    # Media
    cover_image_url: Optional[str] = Field(default=None, max_length=500)

    # Categorization
    category_id: Optional[int] = Field(default=None, foreign_key="news_categories.id")
    tags: Optional[str] = Field(default=None, description="JSON array of tags")

    # Status & scheduling
    status: NewsPostStatus = Field(default=NewsPostStatus.DRAFT, index=True)
    is_pinned: bool = Field(default=False, description="Pinned to top of feed")
    is_important: bool = Field(default=False, description="Show notification")
    published_at: Optional[datetime] = Field(default=None, index=True)
    scheduled_at: Optional[datetime] = Field(default=None, description="Scheduled publish time")

    # Targeting
    target_roles: Optional[str] = Field(default=None, description="JSON array of role IDs, null = all")
    target_stores: Optional[str] = Field(default=None, description="JSON array of store IDs, null = all")
    is_public: bool = Field(default=True, description="Visible to all if no targeting")

    # Settings
    allow_reactions: bool = Field(default=True)
    allow_comments: bool = Field(default=True)

    # Stats (denormalized for performance)
    views_count: int = Field(default=0)
    reactions_count: int = Field(default=0)
    comments_count: int = Field(default=0)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    updated_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    category: Optional[NewsCategory] = Relationship(back_populates="posts")
    attachments: List["NewsAttachment"] = Relationship(back_populates="post")
    reactions: List["NewsReaction"] = Relationship(back_populates="post")
    comments: List["NewsComment"] = Relationship(back_populates="post")
    views: List["NewsView"] = Relationship(back_populates="post")

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru

    def get_content(self, lang: str = "ru") -> str:
        if lang == "tj" and self.content_tj:
            return self.content_tj
        return self.content_ru

    def get_excerpt(self, lang: str = "ru") -> Optional[str]:
        if lang == "tj" and self.excerpt_tj:
            return self.excerpt_tj
        return self.excerpt_ru


class NewsAttachment(SQLModel, table=True):
    """Attachment for news post (images, videos, documents)."""

    __tablename__ = "news_attachments"

    id: Optional[int] = Field(default=None, primary_key=True)
    post_id: int = Field(foreign_key="news_posts.id", index=True)

    # File info
    file_url: str = Field(max_length=500)
    file_name: str = Field(max_length=255)
    file_type: str = Field(max_length=50, description="image, video, document")
    mime_type: Optional[str] = Field(default=None, max_length=100)
    file_size: int = Field(default=0, description="Size in bytes")

    # Display
    sort_order: int = Field(default=0)
    caption_ru: Optional[str] = Field(default=None, max_length=500)
    caption_tj: Optional[str] = Field(default=None, max_length=500)

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    post: Optional[NewsPost] = Relationship(back_populates="attachments")


class NewsReaction(SQLModel, table=True):
    """User reaction to news post."""

    __tablename__ = "news_reactions"

    id: Optional[int] = Field(default=None, primary_key=True)
    post_id: int = Field(foreign_key="news_posts.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    reaction_type: ReactionType = Field(default=ReactionType.LIKE)
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    post: Optional[NewsPost] = Relationship(back_populates="reactions")

    class Config:
        # Unique constraint: one reaction per user per post
        pass


class NewsComment(SQLModel, table=True):
    """Comment on news post."""

    __tablename__ = "news_comments"

    id: Optional[int] = Field(default=None, primary_key=True)
    post_id: int = Field(foreign_key="news_posts.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    parent_id: Optional[int] = Field(default=None, foreign_key="news_comments.id", description="Reply to comment")

    # Content
    content: str = Field(max_length=2000)

    # Moderation
    is_approved: bool = Field(default=True, description="Auto-approved by default")
    is_hidden: bool = Field(default=False, description="Hidden by moderator")
    hidden_reason: Optional[str] = Field(default=None, max_length=255)
    hidden_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Stats
    likes_count: int = Field(default=0)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    post: Optional[NewsPost] = Relationship(back_populates="comments")


class NewsCommentLike(SQLModel, table=True):
    """Like on comment."""

    __tablename__ = "news_comment_likes"

    id: Optional[int] = Field(default=None, primary_key=True)
    comment_id: int = Field(foreign_key="news_comments.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    created_at: datetime = Field(default_factory=utc_now)


class NewsView(SQLModel, table=True):
    """Track post views for analytics."""

    __tablename__ = "news_views"

    id: Optional[int] = Field(default=None, primary_key=True)
    post_id: int = Field(foreign_key="news_posts.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    viewed_at: datetime = Field(default_factory=utc_now)

    # Relationships
    post: Optional[NewsPost] = Relationship(back_populates="views")


class NewsPostTemplate(SQLModel, table=True):
    """Reusable templates for news posts."""

    __tablename__ = "news_post_templates"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Template info
    name: str = Field(max_length=255, description="Template name")
    description: Optional[str] = Field(default=None, max_length=500)

    # Content template
    title_ru: str = Field(max_length=500)
    title_tj: Optional[str] = Field(default=None, max_length=500)
    content_ru: str = Field(description="Rich text content template (HTML)")
    content_tj: Optional[str] = Field(default=None)
    excerpt_ru: Optional[str] = Field(default=None, max_length=500)
    excerpt_tj: Optional[str] = Field(default=None, max_length=500)

    # Default settings
    category_id: Optional[int] = Field(default=None, foreign_key="news_categories.id")
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    is_important: bool = Field(default=False)
    allow_reactions: bool = Field(default=True)
    allow_comments: bool = Field(default=True)

    # Targeting defaults
    target_roles: Optional[str] = Field(default=None, description="JSON array of role IDs")
    target_stores: Optional[str] = Field(default=None, description="JSON array of store IDs")

    # Meta
    is_active: bool = Field(default=True)
    is_system: bool = Field(default=False, description="System template, cannot be deleted")
    usage_count: int = Field(default=0, description="Times this template was used")
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
