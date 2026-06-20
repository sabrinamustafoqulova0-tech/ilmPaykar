"""
Notifications models - in-app, push, email, SMS notifications.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class NotificationType(str, Enum):
    """Types of notifications."""

    # Learning
    COURSE_ASSIGNED = "course_assigned"
    COURSE_COMPLETED = "course_completed"
    COURSE_PROGRESS_RESET = "course_progress_reset"
    MODULE_COMPLETED = "module_completed"
    MODULE_PROGRESS_RESET = "module_progress_reset"
    DEADLINE_REMINDER = "deadline_reminder"
    DEADLINE_OVERDUE = "deadline_overdue"

    # Quizzes
    QUIZ_GRADED = "quiz_graded"

    # Gamification
    ACHIEVEMENT_UNLOCKED = "achievement_unlocked"
    LEVEL_UP = "level_up"
    REWARD_AVAILABLE = "reward_available"
    REWARD_FULFILLED = "reward_fulfilled"

    # Social
    NEW_MESSAGE = "new_message"
    COMMENT_REPLY = "comment_reply"
    MENTION = "mention"

    # News
    NEWS_POSTED = "news_posted"
    NEWS_IMPORTANT = "news_important"

    # System
    SYSTEM_ANNOUNCEMENT = "system_announcement"
    ACCOUNT_UPDATE = "account_update"

    # Support
    SUPPORT_REPLY = "support_reply"
    TICKET_RESOLVED = "ticket_resolved"


class NotificationChannel(str, Enum):
    """Notification delivery channels."""

    IN_APP = "in_app"
    PUSH = "push"
    EMAIL = "email"
    SMS = "sms"
    TELEGRAM = "telegram"


class NotificationPriority(str, Enum):
    """Notification priority."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class Notification(SQLModel, table=True):
    """In-app notification."""

    __tablename__ = "notifications"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Content
    notification_type: NotificationType = Field(index=True)
    title_ru: str = Field(max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    message_ru: str = Field(max_length=1000)
    message_tj: Optional[str] = Field(default=None, max_length=1000)

    # Visual
    icon: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=500)
    color: Optional[str] = Field(default=None, max_length=20)

    # Action
    action_url: Optional[str] = Field(
        default=None, max_length=500, description="Deep link or URL"
    )
    action_type: Optional[str] = Field(
        default=None, max_length=50, description="navigate, open_modal, etc."
    )
    action_data: Optional[str] = Field(
        default=None, description="JSON action parameters"
    )

    # Reference
    reference_type: Optional[str] = Field(
        default=None, max_length=50, description="course, quiz, news, etc."
    )
    reference_id: Optional[int] = Field(default=None)

    # Status
    priority: NotificationPriority = Field(default=NotificationPriority.NORMAL)
    is_read: bool = Field(default=False, index=True)
    read_at: Optional[datetime] = Field(default=None)
    is_archived: bool = Field(default=False)

    # Delivery tracking
    channels_sent: Optional[str] = Field(
        default=None, description="JSON array of channels used"
    )

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)
    expires_at: Optional[datetime] = Field(default=None)

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru

    def get_message(self, lang: str = "ru") -> str:
        if lang == "tj" and self.message_tj:
            return self.message_tj
        return self.message_ru


class NotificationSetting(SQLModel, table=True):
    """User's notification preferences."""

    __tablename__ = "notification_settings"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)

    # Channel preferences (JSON for flexibility)
    # Format: {"course_assigned": ["in_app", "push"], "news_posted": ["in_app"]}
    channel_preferences: Optional[str] = Field(
        default=None, description="JSON notification type -> channels"
    )

    # Global toggles
    in_app_enabled: bool = Field(default=True)
    push_enabled: bool = Field(default=True)
    email_enabled: bool = Field(default=True)
    sms_enabled: bool = Field(default=False, description="Only for critical")
    telegram_enabled: bool = Field(default=False)

    # Quiet hours
    quiet_hours_enabled: bool = Field(default=False)
    quiet_hours_start: Optional[str] = Field(
        default=None, max_length=5, description="HH:MM format"
    )
    quiet_hours_end: Optional[str] = Field(
        default=None, max_length=5, description="HH:MM format"
    )

    # Email digest
    email_digest_enabled: bool = Field(default=False)
    email_digest_frequency: Optional[str] = Field(
        default=None, max_length=20, description="daily, weekly"
    )

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class PushToken(SQLModel, table=True):
    """Push notification tokens (FCM/APNs)."""

    __tablename__ = "push_tokens"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Token
    token: str = Field(max_length=500, unique=True)
    platform: str = Field(max_length=20, description="android, ios, web")

    # Device info
    device_id: Optional[str] = Field(default=None, max_length=100)
    device_name: Optional[str] = Field(default=None, max_length=100)
    device_model: Optional[str] = Field(default=None, max_length=100)
    app_version: Optional[str] = Field(default=None, max_length=20)

    # Status
    is_active: bool = Field(default=True)
    last_used_at: Optional[datetime] = Field(default=None)
    failed_count: int = Field(default=0, description="Consecutive failed deliveries")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class NotificationTemplate(SQLModel, table=True):
    """Notification templates for different types."""

    __tablename__ = "notification_templates"

    id: Optional[int] = Field(default=None, primary_key=True)
    notification_type: NotificationType = Field(unique=True, index=True)

    # Content templates (with placeholders like {user_name}, {course_title})
    title_template_ru: str = Field(max_length=255)
    title_template_tj: str = Field(max_length=255)
    message_template_ru: str = Field(max_length=1000)
    message_template_tj: str = Field(max_length=1000)

    # Visual defaults
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)

    # Default channels
    default_channels: str = Field(
        default='["in_app"]', description="JSON array of channels"
    )
    priority: NotificationPriority = Field(default=NotificationPriority.NORMAL)

    # Settings
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class EmailQueue(SQLModel, table=True):
    """Email queue for async sending."""

    __tablename__ = "email_queue"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id")

    # Recipient
    to_email: str = Field(max_length=255)
    to_name: Optional[str] = Field(default=None, max_length=255)

    # Content
    subject: str = Field(max_length=500)
    body_html: str
    body_text: Optional[str] = Field(default=None)

    # Reference
    notification_id: Optional[int] = Field(default=None, foreign_key="notifications.id")

    # Status
    status: str = Field(
        default="pending", max_length=20, description="pending, sent, failed"
    )
    attempts: int = Field(default=0)
    last_attempt_at: Optional[datetime] = Field(default=None)
    sent_at: Optional[datetime] = Field(default=None)
    error_message: Optional[str] = Field(default=None, max_length=500)

    # Scheduling
    scheduled_at: Optional[datetime] = Field(default=None)
    priority: int = Field(default=0, description="Higher = send first")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


class SMSQueue(SQLModel, table=True):
    """SMS queue for async sending."""

    __tablename__ = "sms_queue"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id")

    # Recipient
    phone: str = Field(max_length=20)

    # Content
    message: str = Field(max_length=160)

    # Reference
    notification_id: Optional[int] = Field(default=None, foreign_key="notifications.id")

    # Status
    status: str = Field(
        default="pending", max_length=20, description="pending, sent, delivered, failed"
    )
    attempts: int = Field(default=0)
    last_attempt_at: Optional[datetime] = Field(default=None)
    sent_at: Optional[datetime] = Field(default=None)
    delivered_at: Optional[datetime] = Field(default=None)
    error_message: Optional[str] = Field(default=None, max_length=500)
    provider_message_id: Optional[str] = Field(default=None, max_length=100)

    # Scheduling
    scheduled_at: Optional[datetime] = Field(default=None)
    priority: int = Field(default=0)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


class PushQueue(SQLModel, table=True):
    """Push notification queue."""

    __tablename__ = "push_queue"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    token_id: int = Field(foreign_key="push_tokens.id")

    # Content
    title: str = Field(max_length=255)
    body: str = Field(max_length=1000)
    data_json: Optional[str] = Field(default=None, description="JSON payload")
    image_url: Optional[str] = Field(default=None, max_length=500)

    # Reference
    notification_id: Optional[int] = Field(default=None, foreign_key="notifications.id")

    # Status
    status: str = Field(default="pending", max_length=20)
    attempts: int = Field(default=0)
    sent_at: Optional[datetime] = Field(default=None)
    error_message: Optional[str] = Field(default=None, max_length=500)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
