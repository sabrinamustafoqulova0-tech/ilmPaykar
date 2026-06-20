"""
Auth schemas for API.
"""

from pydantic import BaseModel, Field, field_validator
from typing import Optional
import re


class RequestOTPRequest(BaseModel):
    """Request OTP code."""
    phone: str = Field(..., min_length=9, max_length=20, description="Phone number")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        # Remove formatting
        v = re.sub(r"[\s\-\(\)\+]", "", v)
        # Basic validation
        if not v.isdigit():
            raise ValueError("Телефон должен содержать только цифры")
        if len(v) < 9:
            raise ValueError("Телефон слишком короткий")
        return v


class VerifyOTPRequest(BaseModel):
    """Verify OTP code."""
    phone: str = Field(..., min_length=9, max_length=20)
    code: str = Field(..., min_length=4, max_length=8)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        v = re.sub(r"[\s\-\(\)\+]", "", v)
        if not v.isdigit():
            raise ValueError("Телефон должен содержать только цифры")
        return v

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        if not v.isdigit():
            raise ValueError("Код должен содержать только цифры")
        return v


class RefreshTokenRequest(BaseModel):
    """Refresh token request."""
    refresh_token: str


class TokenResponse(BaseModel):
    """Token response."""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserInfo(BaseModel):
    """Basic user info."""
    id: int
    phone: str
    full_name: str
    role: str
    language: str


class AuthResponse(BaseModel):
    """Full auth response with user info."""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserInfo


class MessageResponse(BaseModel):
    """Simple message response."""
    success: bool
    message: str
