"""
Store schemas for API.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class StoreBase(BaseModel):
    """Base store fields."""
    code: str = Field(..., max_length=50)
    name_ru: str = Field(..., max_length=255)
    name_tj: str = Field(..., max_length=255)
    city: Optional[str] = Field(None, max_length=100)
    region: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = Field(None, max_length=500)


class StoreCreate(StoreBase):
    """Create store request."""
    pass


class StoreUpdate(BaseModel):
    """Update store request."""
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    city: Optional[str] = None
    region: Optional[str] = None
    address: Optional[str] = None
    is_active: Optional[bool] = None


class StoreRead(StoreBase):
    """Store response."""
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class StoreListItem(BaseModel):
    """Store list item."""
    id: int
    code: str
    name_ru: str
    name_tj: str
    city: Optional[str] = None
    is_active: bool

    class Config:
        from_attributes = True
