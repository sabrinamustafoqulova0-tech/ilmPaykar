"""
Position model.
"""

from datetime import datetime
from typing import Optional

from sqlmodel import SQLModel, Field

from app.utils.datetime_utils import utc_now


class Position(SQLModel, table=True):
    """Organizational position."""

    __tablename__ = "positions"

    id: Optional[int] = Field(default=None, primary_key=True)
    code: Optional[str] = Field(default=None, max_length=100, index=True)
    name_ru: str = Field(max_length=200)
    name_tj: Optional[str] = Field(default=None, max_length=200)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)
