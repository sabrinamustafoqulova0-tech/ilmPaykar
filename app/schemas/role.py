"""
Role schemas for API.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class RoleBase(BaseModel):
    """Base role fields."""
    code: str = Field(..., max_length=50)
    name_ru: str = Field(..., max_length=255)
    name_tj: str = Field(..., max_length=255)
    description_ru: Optional[str] = Field(None, max_length=500)
    description_tj: Optional[str] = Field(None, max_length=500)
    role_type: str = Field(default="employee", max_length=50)


class RoleCreate(RoleBase):
    """Create role request."""
    permissions: Optional[list[str]] = None


class RoleUpdate(BaseModel):
    """Update role request."""
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    role_type: Optional[str] = None
    permissions: Optional[list[str]] = None
    is_active: Optional[bool] = None


class RoleRead(RoleBase):
    """Role response."""
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class RoleListItem(BaseModel):
    """Role list item."""
    id: int
    code: str
    name_ru: str
    name_tj: str
    role_type: str
    is_active: bool

    class Config:
        from_attributes = True
