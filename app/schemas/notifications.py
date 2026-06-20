"""
Notifications schemas.
"""

from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List, Dict
from app.models.notifications import NotificationType, NotificationChannel, NotificationPriority


# ============ Notification Schemas ============

class NotificationRead(BaseModel):
    """Notification for user."""
    id: int
    notification_type: NotificationType
    title_ru: str
    title_tj: Optional[str] = None
    message_ru: str
    message_tj: Optional[str] = None
    icon: Optional[str] = None
    image_url: Optional[str] = None
    color: Optional[str] = None
    action_url: Optional[str] = None
    action_type: Optional[str] = None
    reference_type: Optional[str] = None
    reference_id: Optional[int] = None
    priority: NotificationPriority
    is_read: bool
    read_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


class NotificationCreate(BaseModel):
    """Create notification (internal/admin)."""
    user_id: int
    notification_type: NotificationType
    title_ru: str = Field(max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    message_ru: str = Field(max_length=1000)
    message_tj: Optional[str] = Field(default=None, max_length=1000)
    icon: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=500)
    action_url: Optional[str] = Field(default=None, max_length=500)
    action_type: Optional[str] = Field(default=None, max_length=50)
    action_data: Optional[dict] = None
    reference_type: Optional[str] = Field(default=None, max_length=50)
    reference_id: Optional[int] = None
    priority: NotificationPriority = NotificationPriority.NORMAL
    channels: List[NotificationChannel] = [NotificationChannel.IN_APP]


class NotificationBulkCreate(BaseModel):
    """Create notification for multiple users."""
    user_ids: List[int]
    notification_type: NotificationType
    title_ru: str = Field(max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    message_ru: str = Field(max_length=1000)
    message_tj: Optional[str] = Field(default=None, max_length=1000)
    icon: Optional[str] = Field(default=None, max_length=50)
    action_url: Optional[str] = Field(default=None, max_length=500)
    reference_type: Optional[str] = Field(default=None, max_length=50)
    reference_id: Optional[int] = None
    priority: NotificationPriority = NotificationPriority.NORMAL
    channels: List[NotificationChannel] = [NotificationChannel.IN_APP]


class NotificationStats(BaseModel):
    """Notification statistics."""
    total: int
    unread: int
    by_type: Dict[str, int]


# ============ Settings Schemas ============

class NotificationSettingRead(BaseModel):
    """User's notification settings."""
    user_id: int
    in_app_enabled: bool
    push_enabled: bool
    email_enabled: bool
    sms_enabled: bool
    telegram_enabled: bool
    quiet_hours_enabled: bool
    quiet_hours_start: Optional[str] = None
    quiet_hours_end: Optional[str] = None
    email_digest_enabled: bool
    email_digest_frequency: Optional[str] = None
    channel_preferences: Optional[Dict[str, List[str]]] = None

    class Config:
        from_attributes = True


class NotificationSettingUpdate(BaseModel):
    """Update notification settings."""
    in_app_enabled: Optional[bool] = None
    push_enabled: Optional[bool] = None
    email_enabled: Optional[bool] = None
    sms_enabled: Optional[bool] = None
    telegram_enabled: Optional[bool] = None
    quiet_hours_enabled: Optional[bool] = None
    quiet_hours_start: Optional[str] = Field(default=None, pattern="^([01]?[0-9]|2[0-3]):[0-5][0-9]$")
    quiet_hours_end: Optional[str] = Field(default=None, pattern="^([01]?[0-9]|2[0-3]):[0-5][0-9]$")
    email_digest_enabled: Optional[bool] = None
    email_digest_frequency: Optional[str] = Field(default=None, pattern="^(daily|weekly)$")


class ChannelPreferenceUpdate(BaseModel):
    """Update channel preferences for a notification type."""
    notification_type: NotificationType
    channels: List[NotificationChannel]


# ============ Push Token Schemas ============

class PushTokenCreate(BaseModel):
    """Register push token."""
    token: str = Field(max_length=500)
    platform: str = Field(pattern="^(android|ios|web)$")
    device_id: Optional[str] = Field(default=None, max_length=100)
    device_name: Optional[str] = Field(default=None, max_length=100)
    device_model: Optional[str] = Field(default=None, max_length=100)
    app_version: Optional[str] = Field(default=None, max_length=20)


class PushTokenRead(BaseModel):
    """Push token info."""
    id: int
    platform: str
    device_name: Optional[str] = None
    device_model: Optional[str] = None
    is_active: bool
    last_used_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Template Schemas ============

class NotificationTemplateRead(BaseModel):
    """Notification template."""
    id: int
    notification_type: NotificationType
    title_template_ru: str
    title_template_tj: str
    message_template_ru: str
    message_template_tj: str
    icon: Optional[str] = None
    color: Optional[str] = None
    default_channels: List[str]
    priority: NotificationPriority
    is_active: bool

    class Config:
        from_attributes = True


class NotificationTemplateUpdate(BaseModel):
    """Update notification template."""
    title_template_ru: Optional[str] = Field(default=None, max_length=255)
    title_template_tj: Optional[str] = Field(default=None, max_length=255)
    message_template_ru: Optional[str] = Field(default=None, max_length=1000)
    message_template_tj: Optional[str] = Field(default=None, max_length=1000)
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    default_channels: Optional[List[NotificationChannel]] = None
    priority: Optional[NotificationPriority] = None
    is_active: Optional[bool] = None


# ============ Queue Schemas ============

class EmailQueueRead(BaseModel):
    """Email queue item."""
    id: int
    to_email: str
    subject: str
    status: str
    attempts: int
    sent_at: Optional[datetime] = None
    error_message: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class SMSQueueRead(BaseModel):
    """SMS queue item."""
    id: int
    phone: str
    message: str
    status: str
    attempts: int
    sent_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    error_message: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Send Schemas ============

class SendEmailRequest(BaseModel):
    """Send email request."""
    to_email: str = Field(max_length=255)
    to_name: Optional[str] = Field(default=None, max_length=255)
    subject: str = Field(max_length=500)
    body_html: str
    body_text: Optional[str] = None
    scheduled_at: Optional[datetime] = None


class SendSMSRequest(BaseModel):
    """Send SMS request."""
    phone: str = Field(max_length=20)
    message: str = Field(max_length=160)
    scheduled_at: Optional[datetime] = None


class SendPushRequest(BaseModel):
    """Send push notification request."""
    user_id: int
    title: str = Field(max_length=255)
    body: str = Field(max_length=1000)
    data: Optional[dict] = None
    image_url: Optional[str] = Field(default=None, max_length=500)


# ============ Broadcast Schemas ============

class BroadcastRequest(BaseModel):
    """Send notification to multiple users."""
    notification_type: NotificationType
    title_ru: str = Field(max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    message_ru: str = Field(max_length=1000)
    message_tj: Optional[str] = Field(default=None, max_length=1000)
    channels: List[NotificationChannel] = [NotificationChannel.IN_APP, NotificationChannel.PUSH]

    # Targeting
    target_all: bool = False
    target_roles: Optional[List[int]] = None
    target_stores: Optional[List[int]] = None
    target_user_ids: Optional[List[int]] = None

    # Options
    priority: NotificationPriority = NotificationPriority.NORMAL
    action_url: Optional[str] = None


class BroadcastResult(BaseModel):
    """Result of broadcast."""
    total_users: int
    notifications_created: int
    push_queued: int
    email_queued: int
    sms_queued: int
