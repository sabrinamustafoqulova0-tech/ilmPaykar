"""
Portfolio models - user work showcase.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum
import secrets

if TYPE_CHECKING:
    from app.models.user import User


class PortfolioVisibility(str, Enum):
    PUBLIC = "public"
    PRIVATE = "private"
    LINK_ONLY = "link_only"


class PortfolioLayout(str, Enum):
    GRID = "grid"
    LIST = "list"
    TIMELINE = "timeline"
    MASONRY = "masonry"


class PortfolioItemType(str, Enum):
    ASSIGNMENT = "assignment"
    CERTIFICATE = "certificate"
    BADGE = "badge"
    EXTERNAL = "external"
    PROJECT = "project"
    ACHIEVEMENT = "achievement"
    SKILL = "skill"
    TEXT = "text"
    MEDIA = "media"


class SharePermission(str, Enum):
    VIEW = "view"
    COMMENT = "comment"


class Portfolio(SQLModel, table=True):
    """User portfolio."""

    __tablename__ = "portfolios"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Basic info
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    cover_image_url: Optional[str] = Field(default=None, max_length=500)

    # Visibility
    visibility: str = Field(default=PortfolioVisibility.PRIVATE, index=True)
    share_token: Optional[str] = Field(default=None, max_length=100, unique=True)
    share_token_expires_at: Optional[datetime] = Field(default=None)

    # Settings
    allow_comments: bool = Field(default=False)
    layout: str = Field(default=PortfolioLayout.GRID)
    theme_json: Optional[str] = Field(default=None)

    # Stats
    view_count: int = Field(default=0)
    is_default: bool = Field(default=False)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    items: List["PortfolioItem"] = Relationship(back_populates="portfolio")
    shares: List["PortfolioShare"] = Relationship(back_populates="portfolio")
    comments: List["PortfolioComment"] = Relationship(back_populates="portfolio")

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru

    def generate_share_token(self) -> str:
        self.share_token = secrets.token_urlsafe(32)
        return self.share_token


class PortfolioItem(SQLModel, table=True):
    """Item within a portfolio."""

    __tablename__ = "portfolio_items"

    id: Optional[int] = Field(default=None, primary_key=True)
    portfolio_id: int = Field(foreign_key="portfolios.id", index=True)

    item_type: str = Field(max_length=50)

    # Basic info
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    # Source reference
    source_id: Optional[int] = Field(default=None)
    source_type: Optional[str] = Field(default=None, max_length=50)

    # Content
    content_json: Optional[str] = Field(default=None)
    attachments_json: Optional[str] = Field(default=None)
    thumbnail_url: Optional[str] = Field(default=None, max_length=500)
    external_url: Optional[str] = Field(default=None, max_length=500)

    # Display
    date_achieved: Optional[datetime] = Field(default=None)
    sort_order: int = Field(default=0)
    is_featured: bool = Field(default=False)
    visibility: str = Field(default="inherit")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    portfolio: Optional[Portfolio] = Relationship(back_populates="items")
    comments: List["PortfolioComment"] = Relationship(back_populates="item")

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru


class PortfolioShare(SQLModel, table=True):
    """Portfolio sharing record."""

    __tablename__ = "portfolio_shares"

    id: Optional[int] = Field(default=None, primary_key=True)
    portfolio_id: int = Field(foreign_key="portfolios.id")

    # Share target
    shared_with_user_id: Optional[int] = Field(default=None, foreign_key="users.id")
    shared_with_email: Optional[str] = Field(default=None, max_length=255)

    # Permission
    permission: str = Field(default=SharePermission.VIEW)
    message: Optional[str] = Field(default=None)

    # Tracking
    viewed_at: Optional[datetime] = Field(default=None)
    expires_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    portfolio: Optional[Portfolio] = Relationship(back_populates="shares")


class PortfolioComment(SQLModel, table=True):
    """Comment on portfolio or item."""

    __tablename__ = "portfolio_comments"

    id: Optional[int] = Field(default=None, primary_key=True)
    portfolio_id: Optional[int] = Field(default=None, foreign_key="portfolios.id")
    item_id: Optional[int] = Field(default=None, foreign_key="portfolio_items.id")
    user_id: int = Field(foreign_key="users.id")

    text: str

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    portfolio: Optional[Portfolio] = Relationship(back_populates="comments")
    item: Optional[PortfolioItem] = Relationship(back_populates="comments")
