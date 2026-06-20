"""
User schemas for API.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from enum import Enum


class LanguagePreference(str, Enum):
    RU = "ru"
    TJ = "tj"


class UserBase(BaseModel):
    """Base user fields."""
    phone: str
    full_name: str
    employee_code: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    middle_name: Optional[str] = None
    position: Optional[str] = None
    department: Optional[str] = None
    language_pref: LanguagePreference = LanguagePreference.RU


class UserRead(UserBase):
    """User response."""
    id: int
    store_id: Optional[int] = None
    role_id: Optional[int] = None
    system_role: str
    is_active: bool
    last_login: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


class UserReadWithRelations(UserRead):
    """User with store and role info."""
    store_name: Optional[str] = None
    role_name: Optional[str] = None


class UserUpdate(BaseModel):
    """User update request."""
    full_name: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    middle_name: Optional[str] = None
    position: Optional[str] = None
    department: Optional[str] = None
    language_pref: Optional[LanguagePreference] = None
    store_id: Optional[int] = None
    role_id: Optional[int] = None
    system_role: Optional[str] = None


class UserCreate(BaseModel):
    """Create user request."""
    phone: str
    full_name: str
    store_id: Optional[int] = None
    role_id: Optional[int] = None
    system_role: str = "learner"
    position: Optional[str] = None


class UserProfileRead(BaseModel):
    """User profile response."""
    user_id: int
    birth_date: Optional[datetime] = None
    hire_date: Optional[datetime] = None
    avatar_url: Optional[str] = None
    bio_ru: Optional[str] = None
    bio_tj: Optional[str] = None
    email: Optional[str] = None
    telegram: Optional[str] = None

    class Config:
        from_attributes = True


class UserProfileUpdate(BaseModel):
    """User profile update."""
    birth_date: Optional[datetime] = None
    avatar_url: Optional[str] = None
    bio_ru: Optional[str] = None
    bio_tj: Optional[str] = None
    email: Optional[str] = None
    telegram: Optional[str] = None


class MeResponse(BaseModel):
    """Current user info."""
    id: int
    phone: str
    full_name: str
    employee_code: Optional[str] = None
    position: Optional[str] = None
    system_role: str
    language_pref: str
    store_id: Optional[int] = None
    store_name: Optional[str] = None
    role_id: Optional[int] = None
    role_name: Optional[str] = None
    avatar_url: Optional[str] = None
    is_active: bool = True

    class Config:
        from_attributes = True
