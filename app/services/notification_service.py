"""
Notification service - in-app, push, email, SMS notifications.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple
from app.utils.datetime_utils import utc_now
from sqlmodel import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notifications import (
    Notification, NotificationSetting, PushToken,
    NotificationTemplate, EmailQueue, SMSQueue, PushQueue,
    NotificationType, NotificationChannel, NotificationPriority
)
from app.models.user import User
from app.core.websocket import manager

logger = logging.getLogger(__name__)


class NotificationService:
    """Service for managing notifications."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Notifications ============

    async def get_user_notifications(
        self,
        user_id: int,
        is_read: Optional[bool] = None,
        notification_type: Optional[NotificationType] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Tuple[List[Notification], int]:
        """Get user's notifications with pagination."""
        # Build query
        query = select(Notification).where(
            Notification.user_id == user_id,
            Notification.is_archived == False
        )

        if is_read is not None:
            query = query.where(Notification.is_read == is_read)

        if notification_type:
            query = query.where(Notification.notification_type == notification_type)

        # Count total
        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        # Get paginated results
        query = query.order_by(Notification.created_at.desc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        notifications = result.scalars().all()

        return list(notifications), total

    async def get_notification(self, notification_id: int, user_id: int) -> Optional[Notification]:
        """Get single notification."""
        query = select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id
        )
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def create_notification(
        self,
        user_id: int,
        notification_type: NotificationType,
        title_ru: str,
        message_ru: str,
        title_tj: Optional[str] = None,
        message_tj: Optional[str] = None,
        icon: Optional[str] = None,
        image_url: Optional[str] = None,
        action_url: Optional[str] = None,
        action_type: Optional[str] = None,
        action_data: Optional[dict] = None,
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None,
        priority: NotificationPriority = NotificationPriority.NORMAL,
        channels: List[NotificationChannel] = None
    ) -> Notification:
        """Create a notification and queue for delivery."""
        if channels is None:
            channels = [NotificationChannel.IN_APP]

        # Check user settings
        settings = await self.get_or_create_settings(user_id)

        # Filter channels based on user settings
        allowed_channels = self._filter_channels(channels, settings, notification_type)

        # Create notification
        notification = Notification(
            user_id=user_id,
            notification_type=notification_type,
            title_ru=title_ru,
            title_tj=title_tj,
            message_ru=message_ru,
            message_tj=message_tj,
            icon=icon,
            image_url=image_url,
            action_url=action_url,
            action_type=action_type,
            action_data=json.dumps(action_data) if action_data else None,
            reference_type=reference_type,
            reference_id=reference_id,
            priority=priority,
            channels_sent=json.dumps([c.value for c in allowed_channels])
        )

        self.session.add(notification)
        await self.session.flush()

        try:
            # Queue for other channels
            await self._queue_delivery(notification, allowed_channels, settings)
        except Exception as e:
            logger.error(f"Failed to queue notification delivery for user {user_id}: {e}")
            # Rollback the delivery but keep the notification
            await self.session.rollback()
            # Re-add the notification to the session
            self.session.add(notification)
            await self.session.commit()
            # Update channels_sent to reflect only IN_APP
            notification.channels_sent = json.dumps([NotificationChannel.IN_APP.value])
            await self.session.commit()
            await self.session.refresh(notification)
            return notification

        await self.session.commit()
        await self.session.refresh(notification)

        return notification

    async def create_notification_from_template(
        self,
        user_id: int,
        notification_type: NotificationType,
        template_vars: Dict[str, Any],
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None,
        channels: List[NotificationChannel] = None
    ) -> Optional[Notification]:
        """Create notification using template."""
        template = await self.get_template(notification_type)
        if not template or not template.is_active:
            return None

        # Render templates
        title_ru = template.title_template_ru.format(**template_vars)
        title_tj = template.title_template_tj.format(**template_vars)
        message_ru = template.message_template_ru.format(**template_vars)
        message_tj = template.message_template_tj.format(**template_vars)

        # Use template defaults if not specified
        if channels is None:
            channels = [NotificationChannel(c) for c in json.loads(template.default_channels)]

        return await self.create_notification(
            user_id=user_id,
            notification_type=notification_type,
            title_ru=title_ru,
            title_tj=title_tj,
            message_ru=message_ru,
            message_tj=message_tj,
            icon=template.icon,
            reference_type=reference_type,
            reference_id=reference_id,
            priority=template.priority,
            channels=channels
        )

    async def mark_as_read(self, notification_id: int, user_id: int) -> bool:
        """Mark notification as read."""
        notification = await self.get_notification(notification_id, user_id)
        if not notification:
            return False

        notification.is_read = True
        notification.read_at = utc_now()
        await self.session.commit()
        return True

    async def mark_all_as_read(self, user_id: int) -> int:
        """Mark all notifications as read."""
        query = select(Notification).where(
            Notification.user_id == user_id,
            Notification.is_read == False
        )
        result = await self.session.execute(query)
        notifications = result.scalars().all()

        now = utc_now()
        count = 0
        for n in notifications:
            n.is_read = True
            n.read_at = now
            count += 1

        await self.session.commit()
        return count

    async def archive_notification(self, notification_id: int, user_id: int) -> bool:
        """Archive (soft delete) notification."""
        notification = await self.get_notification(notification_id, user_id)
        if not notification:
            return False

        notification.is_archived = True
        await self.session.commit()
        return True

    async def get_unread_count(self, user_id: int) -> int:
        """Get unread notification count."""
        query = select(func.count(Notification.id)).where(
            Notification.user_id == user_id,
            Notification.is_read == False,
            Notification.is_archived == False
        )
        result = await self.session.execute(query)
        return result.scalar() or 0

    async def get_notification_stats(self, user_id: int) -> Dict[str, Any]:
        """Get notification statistics."""
        # Total and unread
        total_query = select(func.count(Notification.id)).where(
            Notification.user_id == user_id,
            Notification.is_archived == False
        )
        unread_query = select(func.count(Notification.id)).where(
            Notification.user_id == user_id,
            Notification.is_read == False,
            Notification.is_archived == False
        )

        total = (await self.session.execute(total_query)).scalar() or 0
        unread = (await self.session.execute(unread_query)).scalar() or 0

        # By type
        type_query = select(
            Notification.notification_type,
            func.count(Notification.id)
        ).where(
            Notification.user_id == user_id,
            Notification.is_archived == False
        ).group_by(Notification.notification_type)

        result = await self.session.execute(type_query)
        by_type = {row[0].value: row[1] for row in result.all()}

        return {
            "total": total,
            "unread": unread,
            "by_type": by_type
        }

    # ============ Bulk Notifications ============

    async def create_bulk_notifications(
        self,
        user_ids: List[int],
        notification_type: NotificationType,
        title_ru: str,
        message_ru: str,
        title_tj: Optional[str] = None,
        message_tj: Optional[str] = None,
        icon: Optional[str] = None,
        action_url: Optional[str] = None,
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None,
        priority: NotificationPriority = NotificationPriority.NORMAL,
        channels: List[NotificationChannel] = None
    ) -> int:
        """Create notifications for multiple users."""
        if channels is None:
            channels = [NotificationChannel.IN_APP]

        created = 0
        for user_id in user_ids:
            try:
                await self.create_notification(
                    user_id=user_id,
                    notification_type=notification_type,
                    title_ru=title_ru,
                    title_tj=title_tj,
                    message_ru=message_ru,
                    message_tj=message_tj,
                    icon=icon,
                    action_url=action_url,
                    reference_type=reference_type,
                    reference_id=reference_id,
                    priority=priority,
                    channels=channels
                )
                created += 1
            except Exception as e:
                logger.error(f"Failed to create notification for user {user_id}: {e}")
                continue

        return created

    async def broadcast(
        self,
        notification_type: NotificationType,
        title_ru: str,
        message_ru: str,
        title_tj: Optional[str] = None,
        message_tj: Optional[str] = None,
        channels: List[NotificationChannel] = None,
        target_all: bool = False,
        target_roles: Optional[List[int]] = None,
        target_stores: Optional[List[int]] = None,
        target_user_ids: Optional[List[int]] = None,
        priority: NotificationPriority = NotificationPriority.NORMAL,
        action_url: Optional[str] = None
    ) -> Dict[str, int]:
        """Broadcast notification to multiple users based on targeting."""
        # Build user query based on targeting
        query = select(User.id).where(User.is_active == True)

        if target_user_ids:
            query = query.where(User.id.in_(target_user_ids))
        elif target_roles:
            query = query.where(User.role_id.in_(target_roles))
        elif target_stores:
            query = query.where(User.store_id.in_(target_stores))
        elif not target_all:
            # No targeting specified and not target_all
            return {"total_users": 0, "notifications_created": 0,
                    "push_queued": 0, "email_queued": 0, "sms_queued": 0}

        result = await self.session.execute(query)
        user_ids = [row[0] for row in result.all()]

        if not user_ids:
            return {"total_users": 0, "notifications_created": 0,
                    "push_queued": 0, "email_queued": 0, "sms_queued": 0}

        # Create notifications
        notifications_created = await self.create_bulk_notifications(
            user_ids=user_ids,
            notification_type=notification_type,
            title_ru=title_ru,
            title_tj=title_tj,
            message_ru=message_ru,
            message_tj=message_tj,
            priority=priority,
            action_url=action_url,
            channels=channels
        )

        # Count queued items
        push_count = await self._count_pending_push()
        email_count = await self._count_pending_email()
        sms_count = await self._count_pending_sms()

        return {
            "total_users": len(user_ids),
            "notifications_created": notifications_created,
            "push_queued": push_count,
            "email_queued": email_count,
            "sms_queued": sms_count
        }

    # ============ Settings ============

    async def get_or_create_settings(self, user_id: int) -> NotificationSetting:
        """Get or create user notification settings."""
        query = select(NotificationSetting).where(NotificationSetting.user_id == user_id)
        result = await self.session.execute(query)
        settings = result.scalar_one_or_none()

        if not settings:
            settings = NotificationSetting(user_id=user_id)
            self.session.add(settings)
            await self.session.commit()
            await self.session.refresh(settings)

        return settings

    async def update_settings(
        self,
        user_id: int,
        **kwargs
    ) -> NotificationSetting:
        """Update notification settings."""
        settings = await self.get_or_create_settings(user_id)

        for key, value in kwargs.items():
            if value is not None and hasattr(settings, key):
                setattr(settings, key, value)

        settings.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(settings)

        return settings

    async def update_channel_preferences(
        self,
        user_id: int,
        notification_type: NotificationType,
        channels: List[NotificationChannel]
    ) -> NotificationSetting:
        """Update channel preferences for a notification type."""
        settings = await self.get_or_create_settings(user_id)

        # Parse existing preferences
        prefs = {}
        if settings.channel_preferences:
            prefs = json.loads(settings.channel_preferences)

        # Update for this type
        prefs[notification_type.value] = [c.value for c in channels]

        settings.channel_preferences = json.dumps(prefs)
        settings.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(settings)

        return settings

    # ============ Push Tokens ============

    async def register_push_token(
        self,
        user_id: int,
        token: str,
        platform: str,
        device_id: Optional[str] = None,
        device_name: Optional[str] = None,
        device_model: Optional[str] = None,
        app_version: Optional[str] = None
    ) -> PushToken:
        """Register or update push token."""
        # Check if token exists
        query = select(PushToken).where(PushToken.token == token)
        result = await self.session.execute(query)
        existing = result.scalar_one_or_none()

        if existing:
            # Update existing token
            existing.user_id = user_id
            existing.platform = platform
            existing.device_id = device_id
            existing.device_name = device_name
            existing.device_model = device_model
            existing.app_version = app_version
            existing.is_active = True
            existing.failed_count = 0
            existing.updated_at = utc_now()
            await self.session.commit()
            await self.session.refresh(existing)
            return existing

        # Create new token
        push_token = PushToken(
            user_id=user_id,
            token=token,
            platform=platform,
            device_id=device_id,
            device_name=device_name,
            device_model=device_model,
            app_version=app_version
        )
        self.session.add(push_token)
        await self.session.commit()
        await self.session.refresh(push_token)

        return push_token

    async def get_user_push_tokens(self, user_id: int) -> List[PushToken]:
        """Get user's active push tokens."""
        query = select(PushToken).where(
            PushToken.user_id == user_id,
            PushToken.is_active == True
        )
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def deactivate_push_token(self, token: str) -> bool:
        """Deactivate a push token."""
        query = select(PushToken).where(PushToken.token == token)
        result = await self.session.execute(query)
        push_token = result.scalar_one_or_none()

        if not push_token:
            return False

        push_token.is_active = False
        await self.session.commit()
        return True

    async def remove_push_token(self, token_id: int, user_id: int) -> bool:
        """Remove push token."""
        query = select(PushToken).where(
            PushToken.id == token_id,
            PushToken.user_id == user_id
        )
        result = await self.session.execute(query)
        push_token = result.scalar_one_or_none()

        if not push_token:
            return False

        await self.session.delete(push_token)
        await self.session.commit()
        return True

    # ============ Templates ============

    async def get_templates(self) -> List[NotificationTemplate]:
        """Get all notification templates."""
        query = select(NotificationTemplate).order_by(NotificationTemplate.notification_type)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_template(self, notification_type: NotificationType) -> Optional[NotificationTemplate]:
        """Get template by notification type."""
        query = select(NotificationTemplate).where(
            NotificationTemplate.notification_type == notification_type
        )
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def update_template(
        self,
        notification_type: NotificationType,
        **kwargs
    ) -> Optional[NotificationTemplate]:
        """Update notification template."""
        template = await self.get_template(notification_type)
        if not template:
            return None

        for key, value in kwargs.items():
            if value is not None and hasattr(template, key):
                if key == 'default_channels' and isinstance(value, list):
                    value = json.dumps([c.value if isinstance(c, NotificationChannel) else c for c in value])
                setattr(template, key, value)

        template.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(template)

        return template

    # ============ Email Queue ============

    async def queue_email(
        self,
        to_email: str,
        subject: str,
        body_html: str,
        body_text: Optional[str] = None,
        to_name: Optional[str] = None,
        user_id: Optional[int] = None,
        notification_id: Optional[int] = None,
        scheduled_at: Optional[datetime] = None,
        priority: int = 0
    ) -> EmailQueue:
        """Add email to queue."""
        email = EmailQueue(
            user_id=user_id,
            to_email=to_email,
            to_name=to_name,
            subject=subject,
            body_html=body_html,
            body_text=body_text,
            notification_id=notification_id,
            scheduled_at=scheduled_at,
            priority=priority
        )
        self.session.add(email)
        await self.session.commit()
        await self.session.refresh(email)
        return email

    async def get_pending_emails(self, limit: int = 50) -> List[EmailQueue]:
        """Get pending emails for sending."""
        now = utc_now()
        query = select(EmailQueue).where(
            EmailQueue.status == "pending",
            or_(
                EmailQueue.scheduled_at == None,
                EmailQueue.scheduled_at <= now
            )
        ).order_by(
            EmailQueue.priority.desc(),
            EmailQueue.created_at
        ).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_email_status(
        self,
        email_id: int,
        status: str,
        error_message: Optional[str] = None
    ):
        """Update email status."""
        query = select(EmailQueue).where(EmailQueue.id == email_id)
        result = await self.session.execute(query)
        email = result.scalar_one_or_none()

        if email:
            email.status = status
            email.attempts += 1
            email.last_attempt_at = utc_now()
            if status == "sent":
                email.sent_at = utc_now()
            if error_message:
                email.error_message = error_message
            await self.session.commit()

    # ============ SMS Queue ============

    async def queue_sms(
        self,
        phone: str,
        message: str,
        user_id: Optional[int] = None,
        notification_id: Optional[int] = None,
        scheduled_at: Optional[datetime] = None,
        priority: int = 0
    ) -> SMSQueue:
        """Add SMS to queue."""
        sms = SMSQueue(
            user_id=user_id,
            phone=phone,
            message=message,
            notification_id=notification_id,
            scheduled_at=scheduled_at,
            priority=priority
        )
        self.session.add(sms)
        await self.session.commit()
        await self.session.refresh(sms)
        return sms

    async def get_pending_sms(self, limit: int = 50) -> List[SMSQueue]:
        """Get pending SMS for sending."""
        now = utc_now()
        query = select(SMSQueue).where(
            SMSQueue.status == "pending",
            or_(
                SMSQueue.scheduled_at == None,
                SMSQueue.scheduled_at <= now
            )
        ).order_by(
            SMSQueue.priority.desc(),
            SMSQueue.created_at
        ).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_sms_status(
        self,
        sms_id: int,
        status: str,
        provider_message_id: Optional[str] = None,
        error_message: Optional[str] = None
    ):
        """Update SMS status."""
        query = select(SMSQueue).where(SMSQueue.id == sms_id)
        result = await self.session.execute(query)
        sms = result.scalar_one_or_none()

        if sms:
            sms.status = status
            sms.attempts += 1
            sms.last_attempt_at = utc_now()
            if status == "sent":
                sms.sent_at = utc_now()
            if status == "delivered":
                sms.delivered_at = utc_now()
            if provider_message_id:
                sms.provider_message_id = provider_message_id
            if error_message:
                sms.error_message = error_message
            await self.session.commit()

    # ============ Push Queue ============

    async def queue_push(
        self,
        user_id: int,
        title: str,
        body: str,
        data: Optional[dict] = None,
        image_url: Optional[str] = None,
        notification_id: Optional[int] = None
    ) -> int:
        """Queue push notification for all user's devices."""
        tokens = await self.get_user_push_tokens(user_id)
        queued = 0

        for token in tokens:
            push = PushQueue(
                user_id=user_id,
                token_id=token.id,
                title=title,
                body=body,
                data_json=json.dumps(data) if data else None,
                image_url=image_url,
                notification_id=notification_id
            )
            self.session.add(push)
            queued += 1

        if queued > 0:
            await self.session.commit()

        return queued

    async def get_pending_push(self, limit: int = 100) -> List[PushQueue]:
        """Get pending push notifications."""
        query = select(PushQueue).where(
            PushQueue.status == "pending"
        ).order_by(PushQueue.created_at).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_push_status(
        self,
        push_id: int,
        status: str,
        error_message: Optional[str] = None
    ):
        """Update push notification status."""
        query = select(PushQueue).where(PushQueue.id == push_id)
        result = await self.session.execute(query)
        push = result.scalar_one_or_none()

        if push:
            push.status = status
            push.attempts += 1
            if status == "sent":
                push.sent_at = utc_now()
            if error_message:
                push.error_message = error_message
            await self.session.commit()

            # Update token failed count if failed
            if status == "failed":
                token_query = select(PushToken).where(PushToken.id == push.token_id)
                token_result = await self.session.execute(token_query)
                token = token_result.scalar_one_or_none()
                if token:
                    token.failed_count += 1
                    # Deactivate after 3 consecutive failures
                    if token.failed_count >= 3:
                        token.is_active = False
                    await self.session.commit()

    # ============ Queue Statistics ============

    async def get_queue_stats(self) -> Dict[str, Any]:
        """Get queue statistics."""
        email_pending = await self._count_pending_email()
        sms_pending = await self._count_pending_sms()
        push_pending = await self._count_pending_push()

        # Failed counts
        email_failed = await self._count_failed_email()
        sms_failed = await self._count_failed_sms()
        push_failed = await self._count_failed_push()

        return {
            "email": {"pending": email_pending, "failed": email_failed},
            "sms": {"pending": sms_pending, "failed": sms_failed},
            "push": {"pending": push_pending, "failed": push_failed}
        }

    # ============ Private Helpers ============

    def _filter_channels(
        self,
        channels: List[NotificationChannel],
        settings: NotificationSetting,
        notification_type: NotificationType
    ) -> List[NotificationChannel]:
        """Filter channels based on user settings."""
        allowed = []

        # Check user preferences for this notification type
        prefs = {}
        if settings.channel_preferences:
            prefs = json.loads(settings.channel_preferences)

        type_channels = prefs.get(notification_type.value)
        if type_channels:
            # Use user's specific preferences
            channels = [NotificationChannel(c) for c in type_channels]

        for channel in channels:
            if channel == NotificationChannel.IN_APP and settings.in_app_enabled:
                allowed.append(channel)
            elif channel == NotificationChannel.PUSH and settings.push_enabled:
                allowed.append(channel)
            elif channel == NotificationChannel.EMAIL and settings.email_enabled:
                allowed.append(channel)
            elif channel == NotificationChannel.SMS and settings.sms_enabled:
                allowed.append(channel)
            elif channel == NotificationChannel.TELEGRAM and settings.telegram_enabled:
                allowed.append(channel)

        # Always include IN_APP if nothing else
        if not allowed:
            allowed = [NotificationChannel.IN_APP]

        return allowed

    async def _queue_delivery(
        self,
        notification: Notification,
        channels: List[NotificationChannel],
        settings: NotificationSetting
    ):
        """Queue notification for delivery on various channels."""
        # Check quiet hours
        if settings.quiet_hours_enabled and self._is_quiet_hours(settings):
            # Only queue non-urgent during quiet hours
            if notification.priority != NotificationPriority.URGENT:
                return

        # Get user for email/phone lookup
        user_query = select(User).where(User.id == notification.user_id)
        user_result = await self.session.execute(user_query)
        user = user_result.scalar_one_or_none()

        for channel in channels:
            if channel == NotificationChannel.IN_APP:
                # Send via WebSocket for real-time delivery
                try:
                    await manager.send_personal(
                        user_id=notification.user_id,
                        message={
                            "type": "notification",
                            "data": {
                                "id": notification.id,
                                "type": notification.notification_type.value,
                                "title": notification.get_title(),
                                "message": notification.get_message(),
                                "icon": notification.icon,
                                "image_url": notification.image_url,
                                "color": notification.color,
                                "action_url": notification.action_url,
                                "action_type": notification.action_type,
                                "reference_type": notification.reference_type,
                                "reference_id": notification.reference_id,
                                "priority": notification.priority.value,
                                "created_at": notification.created_at.isoformat()
                            }
                        }
                    )
                except Exception as e:
                    logger.error(f"Failed to send WebSocket notification: {e}")

            elif channel == NotificationChannel.PUSH:
                await self.queue_push(
                    user_id=notification.user_id,
                    title=notification.title_ru,
                    body=notification.message_ru,
                    data={
                        "notification_id": notification.id,
                        "type": notification.notification_type.value,
                        "action_url": notification.action_url
                    },
                    image_url=notification.image_url,
                    notification_id=notification.id
                )

            elif channel == NotificationChannel.EMAIL and user and user.email:
                # Queue email notification
                await self.queue_email(
                    to_email=user.email,
                    to_name=user.first_name,
                    subject=notification.title_ru,
                    body_html=f"<p>{notification.message_ru}</p>",
                    body_text=notification.message_ru,
                    user_id=notification.user_id,
                    notification_id=notification.id
                )

            elif channel == NotificationChannel.SMS and user and user.phone:
                # Queue SMS notification
                # Limit message to 160 characters (SMS limit)
                sms_message = notification.message_ru[:160]
                if len(notification.message_ru) > 160:
                    sms_message += "..."
                await self.queue_sms(
                    phone=user.phone,
                    message=sms_message,
                    user_id=notification.user_id,
                    notification_id=notification.id
                )

            elif channel == NotificationChannel.TELEGRAM:
                # Queue Telegram notification
                try:
                    from app.services.telegram_service import TelegramService
                    telegram_service = TelegramService(self.session)
                    await telegram_service.queue_notification_for_user(
                        user_id=notification.user_id,
                        message_type=notification.notification_type.value,
                        message_text=f"<b>{notification.title_ru}</b>\n\n{notification.message_ru}",
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.error(f"Failed to queue Telegram notification: {e}")

    def _is_quiet_hours(self, settings: NotificationSetting) -> bool:
        """Check if current time is within quiet hours."""
        if not settings.quiet_hours_start or not settings.quiet_hours_end:
            return False

        try:
            now = utc_now().time()
            start_parts = settings.quiet_hours_start.split(":")
            end_parts = settings.quiet_hours_end.split(":")

            from datetime import time
            start = time(int(start_parts[0]), int(start_parts[1]))
            end = time(int(end_parts[0]), int(end_parts[1]))

            if start <= end:
                return start <= now <= end
            else:
                # Overnight quiet hours (e.g., 22:00 - 07:00)
                return now >= start or now <= end
        except Exception as e:
            logger.error(f"Failed to parse quiet hours config: {e}")
            return False

    async def _count_pending_email(self) -> int:
        query = select(func.count(EmailQueue.id)).where(EmailQueue.status == "pending")
        return (await self.session.execute(query)).scalar() or 0

    async def _count_pending_sms(self) -> int:
        query = select(func.count(SMSQueue.id)).where(SMSQueue.status == "pending")
        return (await self.session.execute(query)).scalar() or 0

    async def _count_pending_push(self) -> int:
        query = select(func.count(PushQueue.id)).where(PushQueue.status == "pending")
        return (await self.session.execute(query)).scalar() or 0

    async def _count_failed_email(self) -> int:
        query = select(func.count(EmailQueue.id)).where(EmailQueue.status == "failed")
        return (await self.session.execute(query)).scalar() or 0

    async def _count_failed_sms(self) -> int:
        query = select(func.count(SMSQueue.id)).where(SMSQueue.status == "failed")
        return (await self.session.execute(query)).scalar() or 0

    async def _count_failed_push(self) -> int:
        query = select(func.count(PushQueue.id)).where(PushQueue.status == "failed")
        return (await self.session.execute(query)).scalar() or 0
