"""
Integration models for Telegram, Calendar, HR systems.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional
from sqlmodel import SQLModel, Field
from enum import Enum


class TelegramLinkStatus(str, Enum):
    """Status of Telegram account linking."""
    PENDING = "pending"
    LINKED = "linked"
    EXPIRED = "expired"


class TelegramUser(SQLModel, table=True):
    """Telegram account linked to LMS user."""

    __tablename__ = "telegram_users"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)

    # Telegram data
    telegram_id: int = Field(unique=True, index=True)
    telegram_username: Optional[str] = Field(default=None, max_length=100)
    telegram_first_name: Optional[str] = Field(default=None, max_length=100)
    telegram_last_name: Optional[str] = Field(default=None, max_length=100)

    # Settings
    notifications_enabled: bool = Field(default=True)
    daily_digest_enabled: bool = Field(default=True)
    language: str = Field(default="ru", max_length=5)

    # Timestamps
    linked_at: datetime = Field(default_factory=utc_now)
    last_interaction_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class TelegramLinkCode(SQLModel, table=True):
    """Temporary code for linking Telegram account."""

    __tablename__ = "telegram_link_codes"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    code: str = Field(max_length=10, unique=True, index=True)
    status: TelegramLinkStatus = Field(default=TelegramLinkStatus.PENDING)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime = Field(default_factory=utc_now)
    used_at: Optional[datetime] = Field(default=None)


class TelegramNotificationQueue(SQLModel, table=True):
    """Queue for Telegram notifications."""

    __tablename__ = "telegram_notification_queue"

    id: Optional[int] = Field(default=None, primary_key=True)
    telegram_user_id: int = Field(foreign_key="telegram_users.id", index=True)

    # Message
    message_type: str = Field(max_length=50)  # notification, daily_digest, reminder
    message_text: str = Field(max_length=4000)
    parse_mode: str = Field(default="HTML", max_length=20)

    # Buttons (JSON)
    inline_keyboard_json: Optional[str] = Field(default=None)

    # Status
    is_sent: bool = Field(default=False)
    sent_at: Optional[datetime] = Field(default=None)
    error_message: Optional[str] = Field(default=None, max_length=500)
    retry_count: int = Field(default=0)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)
    scheduled_at: Optional[datetime] = Field(default=None)


# ============ Google Calendar ============

class CalendarIntegration(SQLModel, table=True):
    """User's Google Calendar integration."""

    __tablename__ = "calendar_integrations"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)

    # Google OAuth tokens (encrypted)
    access_token_encrypted: Optional[str] = Field(default=None)
    refresh_token_encrypted: Optional[str] = Field(default=None)
    token_expires_at: Optional[datetime] = Field(default=None)

    # Calendar settings
    calendar_id: str = Field(default="primary", max_length=255)
    sync_enabled: bool = Field(default=True)
    sync_events: bool = Field(default=True)  # Sync LMS events to calendar
    sync_deadlines: bool = Field(default=True)  # Sync course deadlines
    reminder_minutes: int = Field(default=30)

    # Status
    is_connected: bool = Field(default=False)
    last_sync_at: Optional[datetime] = Field(default=None)
    last_error: Optional[str] = Field(default=None, max_length=500)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class CalendarSyncEvent(SQLModel, table=True):
    """Mapping between LMS events and Google Calendar events."""

    __tablename__ = "calendar_sync_events"

    id: Optional[int] = Field(default=None, primary_key=True)
    calendar_integration_id: int = Field(foreign_key="calendar_integrations.id", index=True)

    # LMS event reference
    event_type: str = Field(max_length=50)  # event, deadline
    event_id: int = Field()

    # Google Calendar event
    google_event_id: str = Field(max_length=255)

    # Sync status
    last_synced_at: datetime = Field(default_factory=utc_now)
    needs_update: bool = Field(default=False)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


# ============ HR/1C Integration ============

class HRSyncLog(SQLModel, table=True):
    """Log of HR system synchronization."""

    __tablename__ = "hr_sync_logs"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Sync info
    sync_type: str = Field(max_length=50)  # users, departments, positions, full
    source: str = Field(max_length=50)  # webhook, scheduled, manual
    status: str = Field(default="started", max_length=20)  # started, completed, failed

    # Stats
    records_received: int = Field(default=0)
    records_created: int = Field(default=0)
    records_updated: int = Field(default=0)
    records_skipped: int = Field(default=0)
    records_failed: int = Field(default=0)

    # Details
    error_details: Optional[str] = Field(default=None)
    sync_details_json: Optional[str] = Field(default=None)

    # Timestamps
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)


class HRUserMapping(SQLModel, table=True):
    """Mapping between HR system IDs and LMS user IDs."""

    __tablename__ = "hr_user_mappings"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)

    # HR system IDs
    hr_employee_id: str = Field(max_length=100, unique=True, index=True)
    hr_department_id: Optional[str] = Field(default=None, max_length=100)
    hr_position_id: Optional[str] = Field(default=None, max_length=100)

    # Sync status
    last_synced_at: datetime = Field(default_factory=utc_now)
    sync_status: str = Field(default="active", max_length=20)  # active, inactive, error

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class HRDepartmentMapping(SQLModel, table=True):
    """Mapping between HR department IDs and LMS stores/departments."""

    __tablename__ = "hr_department_mappings"

    id: Optional[int] = Field(default=None, primary_key=True)

    # HR data
    hr_department_id: str = Field(max_length=100, unique=True, index=True)
    hr_department_name: str = Field(max_length=255)
    hr_parent_id: Optional[str] = Field(default=None, max_length=100)

    # LMS mapping
    store_id: Optional[int] = Field(default=None, foreign_key="stores.id")
    department_code: Optional[str] = Field(default=None, max_length=50)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
