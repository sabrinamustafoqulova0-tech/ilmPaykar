"""
Knowledge Base / Wiki schemas.
"""

from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List
from app.models.knowledge_base import ArticleStatus, ArticleType


# ============ Category Schemas ============

class CategoryCreate(BaseModel):
    """Create category."""
    parent_id: Optional[int] = None
    name_ru: str = Field(max_length=100)
    name_tj: Optional[str] = Field(default=None, max_length=100)
    slug: str = Field(max_length=100)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    sort_order: int = Field(default=0)
    is_public: bool = True
    target_roles: Optional[List[int]] = None


class CategoryUpdate(BaseModel):
    """Update category."""
    parent_id: Optional[int] = None
    name_ru: Optional[str] = Field(default=None, max_length=100)
    name_tj: Optional[str] = Field(default=None, max_length=100)
    slug: Optional[str] = Field(default=None, max_length=100)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None
    is_public: Optional[bool] = None
    target_roles: Optional[List[int]] = None


class CategoryRead(BaseModel):
    """Category response."""
    id: int
    parent_id: Optional[int] = None
    name: str
    slug: str
    description: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    sort_order: int
    is_active: bool
    article_count: int
    created_at: datetime

    class Config:
        from_attributes = True


class CategoryTree(CategoryRead):
    """Category with children."""
    children: List["CategoryTree"] = []


# ============ Article Schemas ============

class ArticleCreate(BaseModel):
    """Create article."""
    category_id: Optional[int] = None
    title_ru: str = Field(max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    slug: Optional[str] = Field(default=None, max_length=255)
    content_ru: str
    content_tj: Optional[str] = None
    excerpt_ru: Optional[str] = Field(default=None, max_length=500)
    excerpt_tj: Optional[str] = Field(default=None, max_length=500)
    article_type: ArticleType = ArticleType.ARTICLE
    tags: Optional[List[str]] = None
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    is_public: bool = True
    target_roles: Optional[List[int]] = None
    related_course_id: Optional[int] = None
    related_article_ids: Optional[List[int]] = None


class ArticleUpdate(BaseModel):
    """Update article."""
    category_id: Optional[int] = None
    title_ru: Optional[str] = Field(default=None, max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    slug: Optional[str] = Field(default=None, max_length=255)
    content_ru: Optional[str] = None
    content_tj: Optional[str] = None
    excerpt_ru: Optional[str] = Field(default=None, max_length=500)
    excerpt_tj: Optional[str] = Field(default=None, max_length=500)
    article_type: Optional[ArticleType] = None
    tags: Optional[List[str]] = None
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    sort_order: Optional[int] = None
    is_featured: Optional[bool] = None
    is_pinned: Optional[bool] = None
    is_public: Optional[bool] = None
    target_roles: Optional[List[int]] = None
    related_course_id: Optional[int] = None
    related_article_ids: Optional[List[int]] = None
    change_summary: Optional[str] = Field(default=None, max_length=500)


class ArticleRead(BaseModel):
    """Article response."""
    id: int
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    title: str
    slug: str
    excerpt: Optional[str] = None
    article_type: str
    status: str
    cover_image_url: Optional[str] = None
    tags: Optional[List[str]] = None
    is_featured: bool
    is_pinned: bool
    view_count: int
    helpful_count: int
    not_helpful_count: int
    version: int
    author_name: Optional[str] = None
    created_at: datetime
    published_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ArticleDetail(ArticleRead):
    """Article with full content."""
    content: str
    related_course_id: Optional[int] = None
    related_articles: Optional[List[ArticleRead]] = None
    attachments: Optional[List["AttachmentRead"]] = None
    user_feedback: Optional[bool] = None  # True=helpful, False=not helpful, None=no feedback
    is_bookmarked: bool = False


class ArticleVersionRead(BaseModel):
    """Article version response."""
    id: int
    version: int
    title_ru: str
    change_summary: Optional[str] = None
    changed_by: int
    changer_name: Optional[str] = None
    changed_at: datetime

    class Config:
        from_attributes = True


# ============ Attachment Schemas ============

class AttachmentCreate(BaseModel):
    """Create attachment."""
    file_name: str = Field(max_length=255)
    file_url: str = Field(max_length=500)
    file_type: str = Field(max_length=50)
    file_size: int = Field(default=0)
    title: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)
    sort_order: int = Field(default=0)


class AttachmentRead(BaseModel):
    """Attachment response."""
    id: int
    file_name: str
    file_url: str
    file_type: str
    file_size: int
    title: Optional[str] = None
    description: Optional[str] = None
    sort_order: int
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Feedback Schemas ============

class FeedbackCreate(BaseModel):
    """Submit feedback."""
    is_helpful: bool
    comment: Optional[str] = Field(default=None, max_length=500)


class FeedbackRead(BaseModel):
    """Feedback response."""
    id: int
    article_id: int
    user_id: int
    is_helpful: bool
    comment: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Bookmark Schemas ============

class BookmarkCreate(BaseModel):
    """Create bookmark."""
    note: Optional[str] = Field(default=None, max_length=500)


class BookmarkRead(BaseModel):
    """Bookmark response."""
    id: int
    article_id: int
    article_title: Optional[str] = None
    article_slug: Optional[str] = None
    note: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ============ FAQ Schemas ============

class FAQCreate(BaseModel):
    """Create FAQ."""
    category_id: Optional[int] = None
    question_ru: str = Field(max_length=500)
    question_tj: Optional[str] = Field(default=None, max_length=500)
    answer_ru: str = Field(max_length=2000)
    answer_tj: Optional[str] = Field(default=None, max_length=2000)
    sort_order: int = Field(default=0)
    is_featured: bool = False
    target_roles: Optional[List[int]] = None


class FAQUpdate(BaseModel):
    """Update FAQ."""
    category_id: Optional[int] = None
    question_ru: Optional[str] = Field(default=None, max_length=500)
    question_tj: Optional[str] = Field(default=None, max_length=500)
    answer_ru: Optional[str] = Field(default=None, max_length=2000)
    answer_tj: Optional[str] = Field(default=None, max_length=2000)
    sort_order: Optional[int] = None
    is_featured: Optional[bool] = None
    is_active: Optional[bool] = None
    target_roles: Optional[List[int]] = None


class FAQRead(BaseModel):
    """FAQ response."""
    id: int
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    question: str
    answer: str
    sort_order: int
    is_featured: bool
    view_count: int
    helpful_count: int
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Search Schemas ============

class SearchRequest(BaseModel):
    """Search request."""
    query: str = Field(min_length=2, max_length=255)
    category_id: Optional[int] = None
    article_type: Optional[ArticleType] = None
    tags: Optional[List[str]] = None


class SearchResult(BaseModel):
    """Search result."""
    articles: List[ArticleRead] = []
    faqs: List[FAQRead] = []
    total_count: int
    query: str


class SearchSuggestion(BaseModel):
    """Search suggestion."""
    query: str
    count: int


# ============ Stats Schemas ============

class KBStats(BaseModel):
    """Knowledge base statistics."""
    total_categories: int
    total_articles: int
    published_articles: int
    total_faqs: int
    total_views: int
    total_searches: int
    top_articles: List[ArticleRead] = []
    recent_searches: List[str] = []
    feedback_summary: dict


class ArticleStats(BaseModel):
    """Article statistics."""
    view_count: int
    helpful_count: int
    not_helpful_count: int
    helpful_percent: Optional[float] = None
    bookmark_count: int
    views_by_day: dict
