"""
Store model - represents a physical store/location.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship

if TYPE_CHECKING:
    from app.models.user import User


class Store(SQLModel, table=True):
    """Store/location entity."""

    __tablename__ = "stores"

    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(max_length=50, unique=True, index=True)
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    city: Optional[str] = Field(default=None, max_length=100)
    region: Optional[str] = Field(default=None, max_length=100)
    address: Optional[str] = Field(default=None, max_length=500)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    users: list["User"] = Relationship(back_populates="store")

    def get_name(self, lang: str = "ru") -> str:
        """Get localized name."""
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru
