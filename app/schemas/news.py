"""
News Feed schemas.
"""

from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List
from app.models.news import NewsPostStatus, ReactionType


# ============ Category Schemas ============

class NewsCategoryBase(BaseModel):
    code: str = Field(max_length=50)
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    sort_order: int = Field(default=0)


class NewsCategoryCreate(NewsCategoryBase):
    pass


class NewsCategoryUpdate(BaseModel):
    name_ru: Optional[str] = Field(default=None, max_length=255)
    name_tj: Optional[str] = Field(default=None, max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class NewsCategoryRead(NewsCategoryBase):
    id: int
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Post Schemas ============

class NewsPostBase(BaseModel):
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    content_ru: str
    content_tj: Optional[str] = None
    excerpt_ru: Optional[str] = Field(default=None, max_length=500)
    excerpt_tj: Optional[str] = Field(default=None, max_length=500)
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    category_id: Optional[int] = None
    tags: Optional[List[str]] = None


class NewsPostCreate(NewsPostBase):
    is_pinned: bool = False
    is_important: bool = False
    allow_reactions: bool = True
    allow_comments: bool = True
    target_roles: Optional[List[int]] = None
    target_stores: Optional[List[int]] = None
    scheduled_at: Optional[datetime] = None
    publish_now: bool = False


class NewsPostUpdate(BaseModel):
    title_ru: Optional[str] = Field(default=None, max_length=500)
    title_tj: Optional[str] = Field(default=None, max_length=500)
    content_ru: Optional[str] = None
    content_tj: Optional[str] = None
    excerpt_ru: Optional[str] = Field(default=None, max_length=500)
    excerpt_tj: Optional[str] = Field(default=None, max_length=500)
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    category_id: Optional[int] = None
    tags: Optional[List[str]] = None
    is_pinned: Optional[bool] = None
    is_important: Optional[bool] = None
    allow_reactions: Optional[bool] = None
    allow_comments: Optional[bool] = None
    target_roles: Optional[List[int]] = None
    target_stores: Optional[List[int]] = None
    scheduled_at: Optional[datetime] = None


class NewsPostListItem(BaseModel):
    id: int
    title_ru: str
    title_tj: str
    excerpt_ru: Optional[str] = None
    cover_image_url: Optional[str] = None
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    status: NewsPostStatus
    is_pinned: bool
    is_important: bool
    published_at: Optional[datetime] = None
    views_count: int
    reactions_count: int
    comments_count: int
    created_at: datetime
    author_name: Optional[str] = None

    class Config:
        from_attributes = True


class NewsAttachmentRead(BaseModel):
    id: int
    file_url: str
    file_name: str
    file_type: str
    file_size: int
    mime_type: Optional[str] = None
    sort_order: int
    caption_ru: Optional[str] = None
    caption_tj: Optional[str] = None

    class Config:
        from_attributes = True


class NewsReactionSummary(BaseModel):
    reaction_type: ReactionType
    count: int


class NewsCommentRead(BaseModel):
    id: int
    user_id: int
    user_name: str
    parent_id: Optional[int] = None
    content: str
    likes_count: int
    is_liked_by_me: bool = False
    created_at: datetime
    updated_at: datetime
    replies: List["NewsCommentRead"] = []

    class Config:
        from_attributes = True


class NewsPostDetail(BaseModel):
    id: int
    title_ru: str
    title_tj: str
    content_ru: str
    content_tj: Optional[str] = None
    excerpt_ru: Optional[str] = None
    excerpt_tj: Optional[str] = None
    cover_image_url: Optional[str] = None
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    tags: Optional[List[str]] = None
    status: NewsPostStatus
    is_pinned: bool
    is_important: bool
    allow_reactions: bool
    allow_comments: bool
    published_at: Optional[datetime] = None
    scheduled_at: Optional[datetime] = None
    views_count: int
    reactions_count: int
    comments_count: int
    created_by: int
    author_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    attachments: List[NewsAttachmentRead] = []
    reactions_summary: List[NewsReactionSummary] = []
    my_reaction: Optional[ReactionType] = None

    class Config:
        from_attributes = True


# ============ Reaction Schemas ============

class NewsReactionCreate(BaseModel):
    reaction_type: ReactionType = ReactionType.LIKE


class NewsReactionRead(BaseModel):
    id: int
    post_id: int
    user_id: int
    reaction_type: ReactionType
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Comment Schemas ============

class NewsCommentCreate(BaseModel):
    content: str = Field(max_length=2000)
    parent_id: Optional[int] = None


class NewsCommentUpdate(BaseModel):
    content: str = Field(max_length=2000)


class NewsCommentHide(BaseModel):
    reason: str = Field(max_length=255)


# ============ Attachment Schemas ============

class NewsAttachmentCreate(BaseModel):
    file_url: str = Field(max_length=500)
    file_name: str = Field(max_length=255)
    file_type: str = Field(max_length=50)
    mime_type: Optional[str] = Field(default=None, max_length=100)
    file_size: int = Field(default=0)
    sort_order: int = Field(default=0)
    caption_ru: Optional[str] = Field(default=None, max_length=500)
    caption_tj: Optional[str] = Field(default=None, max_length=500)


# ============ Analytics Schemas ============

class NewsAnalytics(BaseModel):
    total_posts: int
    published_posts: int
    total_views: int
    total_reactions: int
    total_comments: int
    top_posts: List[NewsPostListItem]
    views_by_day: List[dict]
    reactions_by_type: List[NewsReactionSummary]


# Rebuild models with forward references
NewsCommentRead.model_rebuild()
