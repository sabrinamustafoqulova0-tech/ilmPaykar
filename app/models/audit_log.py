"""
Audit log model - tracks all sensitive actions.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional
from sqlmodel import SQLModel, Field
from sqlalchemy import Column, String
from enum import Enum


class AuditActionType(str, Enum):
    # Auth
    LOGIN = "login"
    LOGOUT = "logout"
    LOGIN_FAILED = "login_failed"
    OTP_REQUESTED = "otp_requested"
    OTP_VERIFIED = "otp_verified"
    OTP_FAILED = "otp_failed"

    # Users
    USER_CREATED = "user_created"
    USER_UPDATED = "user_updated"
    USER_DELETED = "user_deleted"
    USER_IMPORTED = "user_imported"

    # Courses
    COURSE_CREATED = "course_created"
    COURSE_UPDATED = "course_updated"
    COURSE_PUBLISHED = "course_published"
    COURSE_ARCHIVED = "course_archived"

    # Learning
    ENROLLMENT_CREATED = "enrollment_created"
    COURSE_COMPLETED = "course_completed"
    QUIZ_SUBMITTED = "quiz_submitted"

    # Points/Gifts
    POINTS_ADJUSTED = "points_adjusted"
    GIFT_ORDER_CREATED = "gift_order_created"
    GIFT_ORDER_APPROVED = "gift_order_approved"

    # Chat
    MESSAGE_DELETED = "message_deleted"
    MEMBER_REMOVED = "member_removed"

    # News
    NEWS_CREATED = "news_created"
    NEWS_PUBLISHED = "news_published"
    NEWS_ARCHIVED = "news_archived"

    # Other
    SETTINGS_CHANGED = "settings_changed"


class AuditLog(SQLModel, table=True):
    """Audit log entry for tracking actions."""

    __tablename__ = "audit_logs"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Actor
    actor_user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    actor_ip: Optional[str] = Field(default=None, max_length=45)
    actor_user_agent: Optional[str] = Field(default=None, max_length=500)

    # Action — stored as VARCHAR(50) to match existing DB schema (not PostgreSQL enum)
    action_type: str = Field(sa_column=Column(String(50), index=True, nullable=False))

    # Target entity
    entity_type: str = Field(max_length=50, index=True)
    entity_id: Optional[str] = Field(default=None, max_length=50)

    # Details
    payload_json: Optional[str] = Field(default=None, description="JSON with action details")

    # Result
    success: bool = Field(default=True)
    error_message: Optional[str] = Field(default=None, max_length=500)

    # Timestamp
    created_at: datetime = Field(default_factory=utc_now, index=True)


class OTPAttempt(SQLModel, table=True):
    """OTP verification attempts for rate limiting."""

    __tablename__ = "otp_attempts"

    id: Optional[int] = Field(default=None, primary_key=True)
    phone: str = Field(max_length=20, index=True)
    code_hash: str = Field(max_length=255)

    # Attempts tracking
    attempts: int = Field(default=0)

    # Status
    is_used: bool = Field(default=False)
    is_expired: bool = Field(default=False)

    # IP tracking
    ip_address: Optional[str] = Field(default=None, max_length=45)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime
    used_at: Optional[datetime] = Field(default=None)
