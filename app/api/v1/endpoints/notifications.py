"""
Notifications endpoints - in-app, push, email, SMS notifications.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
import json

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.notifications import NotificationType, NotificationChannel
from app.services.notification_service import NotificationService
import logging

logger = logging.getLogger(__name__)


def safe_json_loads(data: Optional[str], default=None):
    """Safely parse JSON string, return default on error."""
    if not data:
        return default
    try:
        return json.loads(data)
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(f"Failed to parse JSON: {e}")
        return default
from app.schemas.notifications import (
    NotificationRead, NotificationCreate, NotificationBulkCreate, NotificationStats,
    NotificationSettingRead, NotificationSettingUpdate, ChannelPreferenceUpdate,
    PushTokenCreate, PushTokenRead,
    NotificationTemplateRead, NotificationTemplateUpdate,
    SendEmailRequest, SendSMSRequest, SendPushRequest,
    BroadcastRequest, BroadcastResult,
)
from app.schemas.common import PaginatedResponse, MessageResponse

router = APIRouter()


def get_notification_service(session: AsyncSession = Depends(get_session)) -> NotificationService:
    return NotificationService(session)


# ============ User Notifications ============

@router.get("", response_model=PaginatedResponse)
async def list_notifications(
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
    is_read: Optional[bool] = None,
    notification_type: Optional[NotificationType] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get current user's notifications."""
    notifications, total = await notification_service.get_user_notifications(
        user_id=current_user.id,
        is_read=is_read,
        notification_type=notification_type,
        limit=limit,
        offset=offset
    )

    return PaginatedResponse(
        items=[NotificationRead.model_validate(n) for n in notifications],
        total=total,
        limit=limit,
        offset=offset
    )


@router.get("/unread-count")
async def get_unread_count(
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get unread notification count."""
    count = await notification_service.get_unread_count(current_user.id)
    return {"unread_count": count}


@router.get("/stats", response_model=NotificationStats)
async def get_notification_stats(
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get notification statistics."""
    stats = await notification_service.get_notification_stats(current_user.id)
    return NotificationStats(**stats)


@router.get("/{notification_id}", response_model=NotificationRead)
async def get_notification(
    notification_id: int,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get single notification."""
    notification = await notification_service.get_notification(notification_id, current_user.id)
    if not notification:
        raise HTTPException(status_code=404, detail="Уведомление не найдено")
    return NotificationRead.model_validate(notification)


@router.post("/read-all", response_model=MessageResponse)
async def mark_all_as_read(
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Mark all notifications as read."""
    count = await notification_service.mark_all_as_read(current_user.id)
    return MessageResponse(success=True, message=f"Прочитано уведомлений: {count}")


@router.post("/{notification_id}/read", response_model=MessageResponse)
async def mark_as_read(
    notification_id: int,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Mark notification as read."""
    success = await notification_service.mark_as_read(notification_id, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Уведомление не найдено")
    return MessageResponse(success=True, message="Отмечено как прочитанное")


@router.delete("/{notification_id}", response_model=MessageResponse)
async def archive_notification(
    notification_id: int,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Archive (soft delete) notification."""
    success = await notification_service.archive_notification(notification_id, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Уведомление не найдено")
    return MessageResponse(success=True, message="Уведомление удалено")


# ============ Settings ============

@router.get("/settings/me", response_model=NotificationSettingRead)
async def get_my_settings(
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's notification settings."""
    settings = await notification_service.get_or_create_settings(current_user.id)

    # Parse channel preferences
    channel_prefs = None
    if settings.channel_preferences:
        channel_prefs = safe_json_loads(settings.channel_preferences)

    return NotificationSettingRead(
        user_id=settings.user_id,
        in_app_enabled=settings.in_app_enabled,
        push_enabled=settings.push_enabled,
        email_enabled=settings.email_enabled,
        sms_enabled=settings.sms_enabled,
        telegram_enabled=settings.telegram_enabled,
        quiet_hours_enabled=settings.quiet_hours_enabled,
        quiet_hours_start=settings.quiet_hours_start,
        quiet_hours_end=settings.quiet_hours_end,
        email_digest_enabled=settings.email_digest_enabled,
        email_digest_frequency=settings.email_digest_frequency,
        channel_preferences=channel_prefs
    )


@router.patch("/settings/me", response_model=NotificationSettingRead)
async def update_my_settings(
    data: NotificationSettingUpdate,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Update notification settings."""
    settings = await notification_service.update_settings(
        user_id=current_user.id,
        **data.model_dump(exclude_unset=True)
    )

    channel_prefs = None
    if settings.channel_preferences:
        channel_prefs = safe_json_loads(settings.channel_preferences)

    return NotificationSettingRead(
        user_id=settings.user_id,
        in_app_enabled=settings.in_app_enabled,
        push_enabled=settings.push_enabled,
        email_enabled=settings.email_enabled,
        sms_enabled=settings.sms_enabled,
        telegram_enabled=settings.telegram_enabled,
        quiet_hours_enabled=settings.quiet_hours_enabled,
        quiet_hours_start=settings.quiet_hours_start,
        quiet_hours_end=settings.quiet_hours_end,
        email_digest_enabled=settings.email_digest_enabled,
        email_digest_frequency=settings.email_digest_frequency,
        channel_preferences=channel_prefs
    )


@router.put("/settings/channel-preferences", response_model=MessageResponse)
async def update_channel_preferences(
    data: ChannelPreferenceUpdate,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Update channel preferences for a notification type."""
    await notification_service.update_channel_preferences(
        user_id=current_user.id,
        notification_type=data.notification_type,
        channels=data.channels
    )
    return MessageResponse(success=True, message="Настройки каналов обновлены")


# ============ Push Tokens ============

@router.post("/push-tokens", response_model=PushTokenRead)
async def register_push_token(
    data: PushTokenCreate,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Register push notification token."""
    token = await notification_service.register_push_token(
        user_id=current_user.id,
        token=data.token,
        platform=data.platform,
        device_id=data.device_id,
        device_name=data.device_name,
        device_model=data.device_model,
        app_version=data.app_version
    )
    return PushTokenRead.model_validate(token)


@router.get("/push-tokens", response_model=list[PushTokenRead])
async def list_push_tokens(
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's push tokens."""
    tokens = await notification_service.get_user_push_tokens(current_user.id)
    return [PushTokenRead.model_validate(t) for t in tokens]


@router.delete("/push-tokens/{token_id}", response_model=MessageResponse)
async def remove_push_token(
    token_id: int,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Remove push token."""
    success = await notification_service.remove_push_token(token_id, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Токен не найден")
    return MessageResponse(success=True, message="Токен удалён")


# ============ Admin: Create Notifications ============

@router.post("/admin/create", response_model=NotificationRead, status_code=status.HTTP_201_CREATED)
async def create_notification(
    data: NotificationCreate,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create notification for a user (admin)."""
    notification = await notification_service.create_notification(
        user_id=data.user_id,
        notification_type=data.notification_type,
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        message_ru=data.message_ru,
        message_tj=data.message_tj,
        icon=data.icon,
        image_url=data.image_url,
        action_url=data.action_url,
        action_type=data.action_type,
        action_data=data.action_data,
        reference_type=data.reference_type,
        reference_id=data.reference_id,
        priority=data.priority,
        channels=data.channels
    )
    return NotificationRead.model_validate(notification)


@router.post("/admin/bulk", response_model=MessageResponse)
async def create_bulk_notifications(
    data: NotificationBulkCreate,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create notifications for multiple users (admin)."""
    count = await notification_service.create_bulk_notifications(
        user_ids=data.user_ids,
        notification_type=data.notification_type,
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        message_ru=data.message_ru,
        message_tj=data.message_tj,
        icon=data.icon,
        action_url=data.action_url,
        reference_type=data.reference_type,
        reference_id=data.reference_id,
        priority=data.priority,
        channels=data.channels
    )
    return MessageResponse(success=True, message=f"Создано уведомлений: {count}")


@router.post("/admin/broadcast", response_model=BroadcastResult)
async def broadcast_notification(
    data: BroadcastRequest,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Broadcast notification to users (admin only)."""
    result = await notification_service.broadcast(
        notification_type=data.notification_type,
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        message_ru=data.message_ru,
        message_tj=data.message_tj,
        channels=data.channels,
        target_all=data.target_all,
        target_roles=data.target_roles,
        target_stores=data.target_stores,
        target_user_ids=data.target_user_ids,
        priority=data.priority,
        action_url=data.action_url
    )
    return BroadcastResult(**result)


# ============ Admin: Templates ============

@router.get("/admin/templates", response_model=list[NotificationTemplateRead])
async def list_templates(
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Get all notification templates (admin)."""
    templates = await notification_service.get_templates()

    result = []
    for t in templates:
        result.append(NotificationTemplateRead(
            id=t.id,
            notification_type=t.notification_type,
            title_template_ru=t.title_template_ru,
            title_template_tj=t.title_template_tj,
            message_template_ru=t.message_template_ru,
            message_template_tj=t.message_template_tj,
            icon=t.icon,
            color=t.color,
            default_channels=safe_json_loads(t.default_channels, []),
            priority=t.priority,
            is_active=t.is_active
        ))
    return result


@router.patch("/admin/templates/{notification_type}", response_model=NotificationTemplateRead)
async def update_template(
    notification_type: NotificationType,
    data: NotificationTemplateUpdate,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Update notification template (admin)."""
    template = await notification_service.update_template(
        notification_type=notification_type,
        **data.model_dump(exclude_unset=True)
    )

    if not template:
        raise HTTPException(status_code=404, detail="Шаблон не найден")

    return NotificationTemplateRead(
        id=template.id,
        notification_type=template.notification_type,
        title_template_ru=template.title_template_ru,
        title_template_tj=template.title_template_tj,
        message_template_ru=template.message_template_ru,
        message_template_tj=template.message_template_tj,
        icon=template.icon,
        color=template.color,
        default_channels=safe_json_loads(template.default_channels, []),
        priority=template.priority,
        is_active=template.is_active
    )


# ============ Admin: Queue Management ============

@router.get("/admin/queue/stats")
async def get_queue_stats(
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Get notification queue statistics (admin)."""
    return await notification_service.get_queue_stats()


# ============ Admin: Direct Send ============

@router.post("/admin/send/email", response_model=MessageResponse)
async def send_email(
    data: SendEmailRequest,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Queue email for sending (admin)."""
    await notification_service.queue_email(
        to_email=data.to_email,
        to_name=data.to_name,
        subject=data.subject,
        body_html=data.body_html,
        body_text=data.body_text,
        scheduled_at=data.scheduled_at
    )
    return MessageResponse(success=True, message="Email добавлен в очередь")


@router.post("/admin/send/sms", response_model=MessageResponse)
async def send_sms(
    data: SendSMSRequest,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Queue SMS for sending (admin)."""
    await notification_service.queue_sms(
        phone=data.phone,
        message=data.message,
        scheduled_at=data.scheduled_at
    )
    return MessageResponse(success=True, message="SMS добавлен в очередь")


@router.post("/admin/send/push", response_model=MessageResponse)
async def send_push(
    data: SendPushRequest,
    notification_service: NotificationService = Depends(get_notification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Queue push notification (admin)."""
    count = await notification_service.queue_push(
        user_id=data.user_id,
        title=data.title,
        body=data.body,
        data=data.data,
        image_url=data.image_url
    )
    return MessageResponse(success=True, message=f"Push уведомления в очереди: {count}")
