"""
Knowledge Base / Wiki models.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship, Column
from sqlalchemy import String
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class ArticleStatus(str, Enum):
    """Article status."""
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class ArticleType(str, Enum):
    """Article type."""
    ARTICLE = "article"
    FAQ = "faq"
    GUIDE = "guide"
    POLICY = "policy"
    PROCEDURE = "procedure"


class KBCategory(SQLModel, table=True):
    """Knowledge base category."""

    __tablename__ = "kb_categories"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Hierarchy
    parent_id: Optional[int] = Field(default=None, foreign_key="kb_categories.id")

    # Info
    name_ru: str = Field(max_length=100)
    name_tj: Optional[str] = Field(default=None, max_length=100)
    slug: str = Field(max_length=100, unique=True, index=True)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)

    # Display
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    sort_order: int = Field(default=0)

    # Visibility
    is_active: bool = Field(default=True)
    is_public: bool = Field(default=True)
    target_roles_json: Optional[str] = Field(default=None, description="JSON array of role IDs")

    # Stats
    article_count: int = Field(default=0)

    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class KBArticle(SQLModel, table=True):
    """Knowledge base article."""

    __tablename__ = "kb_articles"

    id: Optional[int] = Field(default=None, primary_key=True)
    category_id: Optional[int] = Field(default=None, foreign_key="kb_categories.id", index=True)

    # Info
    title_ru: str = Field(max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    slug: str = Field(max_length=255, unique=True, index=True)

    # Content
    content_ru: str = Field(description="Rich text / Markdown content")
    content_tj: Optional[str] = Field(default=None)
    excerpt_ru: Optional[str] = Field(default=None, max_length=500)
    excerpt_tj: Optional[str] = Field(default=None, max_length=500)

    # Type and status
    article_type: str = Field(default="article", sa_column=Column(String(20), default="article"))
    status: str = Field(default="draft", sa_column=Column(String(20), index=True, default="draft"))

    # SEO / Meta
    meta_title: Optional[str] = Field(default=None, max_length=100)
    meta_description: Optional[str] = Field(default=None, max_length=255)
    tags_json: Optional[str] = Field(default=None, description="JSON array of tags")

    # Display
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    sort_order: int = Field(default=0)
    is_featured: bool = Field(default=False)
    is_pinned: bool = Field(default=False)

    # Visibility
    is_public: bool = Field(default=True)
    target_roles_json: Optional[str] = Field(default=None)

    # Related content
    related_course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    related_article_ids_json: Optional[str] = Field(default=None, description="JSON array of article IDs")

    # Versioning
    version: int = Field(default=1)
    previous_version_id: Optional[int] = Field(default=None, foreign_key="kb_articles.id")

    # Stats
    view_count: int = Field(default=0)
    helpful_count: int = Field(default=0)
    not_helpful_count: int = Field(default=0)

    # Author
    created_by: int = Field(foreign_key="users.id")
    updated_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    published_at: Optional[datetime] = Field(default=None)

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru

    def get_content(self, lang: str = "ru") -> str:
        if lang == "tj" and self.content_tj:
            return self.content_tj
        return self.content_ru


class KBArticleVersion(SQLModel, table=True):
    """Article version history."""

    __tablename__ = "kb_article_versions"

    id: Optional[int] = Field(default=None, primary_key=True)
    article_id: int = Field(foreign_key="kb_articles.id", index=True)
    version: int = Field()

    # Content snapshot
    title_ru: str = Field(max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    content_ru: str
    content_tj: Optional[str] = Field(default=None)

    # Change info
    change_summary: Optional[str] = Field(default=None, max_length=500)
    changed_by: int = Field(foreign_key="users.id")
    changed_at: datetime = Field(default_factory=utc_now)


class KBAttachment(SQLModel, table=True):
    """Article attachment."""

    __tablename__ = "kb_attachments"

    id: Optional[int] = Field(default=None, primary_key=True)
    article_id: int = Field(foreign_key="kb_articles.id", index=True)

    # File info
    file_name: str = Field(max_length=255)
    file_url: str = Field(max_length=500)
    file_type: str = Field(max_length=50)
    file_size: int = Field(default=0)

    # Display
    title: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)
    sort_order: int = Field(default=0)

    uploaded_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)


class KBFeedback(SQLModel, table=True):
    """Article feedback (helpful/not helpful)."""

    __tablename__ = "kb_feedback"

    id: Optional[int] = Field(default=None, primary_key=True)
    article_id: int = Field(foreign_key="kb_articles.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Feedback
    is_helpful: bool = Field()
    comment: Optional[str] = Field(default=None, max_length=500)

    created_at: datetime = Field(default_factory=utc_now)


class KBSearch(SQLModel, table=True):
    """Search history for analytics."""

    __tablename__ = "kb_searches"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id")

    # Search
    query: str = Field(max_length=255, index=True)
    results_count: int = Field(default=0)
    clicked_article_id: Optional[int] = Field(default=None, foreign_key="kb_articles.id")

    created_at: datetime = Field(default_factory=utc_now)


class KBBookmark(SQLModel, table=True):
    """User bookmarked articles."""

    __tablename__ = "kb_bookmarks"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    article_id: int = Field(foreign_key="kb_articles.id", index=True)

    note: Optional[str] = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=utc_now)


class FAQItem(SQLModel, table=True):
    """Frequently Asked Question."""

    __tablename__ = "faq_items"

    id: Optional[int] = Field(default=None, primary_key=True)
    category_id: Optional[int] = Field(default=None, foreign_key="kb_categories.id")

    # Question & Answer
    question_ru: str = Field(max_length=500)
    question_tj: Optional[str] = Field(default=None, max_length=500)
    answer_ru: str = Field(max_length=2000)
    answer_tj: Optional[str] = Field(default=None, max_length=2000)

    # Display
    sort_order: int = Field(default=0)
    is_featured: bool = Field(default=False)
    is_active: bool = Field(default=True)

    # Targeting
    target_roles_json: Optional[str] = Field(default=None)

    # Stats
    view_count: int = Field(default=0)
    helpful_count: int = Field(default=0)

    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def get_question(self, lang: str = "ru") -> str:
        if lang == "tj" and self.question_tj:
            return self.question_tj
        return self.question_ru

    def get_answer(self, lang: str = "ru") -> str:
        if lang == "tj" and self.answer_tj:
            return self.answer_tj
        return self.answer_ru
