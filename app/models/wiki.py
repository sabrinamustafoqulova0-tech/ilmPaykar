"""
Wiki models - collaborative document editing.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.course import Course


class WikiMode(str, Enum):
    COLLABORATIVE = "collaborative"
    INDIVIDUAL = "individual"


class WikiFormat(str, Enum):
    MARKDOWN = "markdown"
    HTML = "html"
    CREOLE = "creole"


class Wiki(SQLModel, table=True):
    """Wiki instance - can be course-wide or standalone."""

    __tablename__ = "wikis"

    id: Optional[int] = Field(default=None, primary_key=True)
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id", index=True)

    # Basic info
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    # Settings
    mode: str = Field(default=WikiMode.COLLABORATIVE)
    first_page_title_ru: Optional[str] = Field(default=None, max_length=255)
    first_page_title_tj: Optional[str] = Field(default=None, max_length=255)
    edit_start_date: Optional[datetime] = Field(default=None)
    edit_end_date: Optional[datetime] = Field(default=None)
    default_format: str = Field(default=WikiFormat.MARKDOWN)
    force_format: bool = Field(default=False)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    pages: List["WikiPage"] = Relationship(back_populates="wiki")

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru


class WikiPage(SQLModel, table=True):
    """Wiki page."""

    __tablename__ = "wiki_pages"

    id: Optional[int] = Field(default=None, primary_key=True)
    wiki_id: int = Field(foreign_key="wikis.id", index=True)
    parent_id: Optional[int] = Field(default=None, foreign_key="wiki_pages.id")

    # Content
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    slug: str = Field(max_length=255, index=True)
    content_ru: Optional[str] = Field(default=None)
    content_tj: Optional[str] = Field(default=None)
    format: str = Field(default=WikiFormat.MARKDOWN)

    # Organization
    sort_order: int = Field(default=0)

    # Locking
    is_locked: bool = Field(default=False)
    locked_by: Optional[int] = Field(default=None, foreign_key="users.id")
    locked_until: Optional[datetime] = Field(default=None)

    # Stats
    view_count: int = Field(default=0)
    version: int = Field(default=1)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    last_edited_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    wiki: Optional[Wiki] = Relationship(back_populates="pages")
    versions: List["WikiPageVersion"] = Relationship(back_populates="page")

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru

    def get_content(self, lang: str = "ru") -> str:
        if lang == "tj" and self.content_tj:
            return self.content_tj
        return self.content_ru or ""


class WikiPageVersion(SQLModel, table=True):
    """Historical version of a wiki page."""

    __tablename__ = "wiki_page_versions"

    id: Optional[int] = Field(default=None, primary_key=True)
    page_id: int = Field(foreign_key="wiki_pages.id", index=True)
    version_number: int

    # Content snapshot
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    content_ru: Optional[str] = Field(default=None)
    content_tj: Optional[str] = Field(default=None)
    change_summary: Optional[str] = Field(default=None, max_length=500)

    # Audit
    edited_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    page: Optional[WikiPage] = Relationship(back_populates="versions")


class WikiPageLink(SQLModel, table=True):
    """Links between wiki pages."""

    __tablename__ = "wiki_page_links"

    id: Optional[int] = Field(default=None, primary_key=True)
    source_page_id: int = Field(foreign_key="wiki_pages.id")
    target_page_id: int = Field(foreign_key="wiki_pages.id")
    created_at: datetime = Field(default_factory=utc_now)
