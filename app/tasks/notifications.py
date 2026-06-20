"""
Notification-related Celery tasks.
"""

import logging
import json
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any

from app.core.celery_app import celery_app
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.tasks.notifications.send_email",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
)
def send_email(self, to_email: str, subject: str, body: str, html_body: str = None):
    """
    Send email notification.

    Args:
        to_email: Recipient email address
        subject: Email subject
        body: Plain text body
        html_body: Optional HTML body
    """
    try:
        logger.info(f"Sending email to {to_email}: {subject}")

        # Use the email service
        import asyncio
        from app.core.email import email_service

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            result = loop.run_until_complete(
                email_service.send_email(
                    to_email=to_email,
                    subject=subject,
                    template_name=None,  # Using raw body
                    context={"body": body}
                )
            )
        finally:
            loop.close()

        logger.info(f"Email sent successfully to {to_email}")
        return {"status": "sent", "to": to_email}

    except Exception as exc:
        logger.error(f"Failed to send email to {to_email}: {exc}")
        raise self.retry(exc=exc)


@celery_app.task(
    name="app.tasks.notifications.send_sms",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
)
def send_sms(self, phone: str, message: str):
    """
    Send SMS notification.

    Args:
        phone: Phone number
        message: SMS message text
    """
    try:
        logger.info(f"Sending SMS to {phone[:6]}***")

        # Use SMS service
        import asyncio
        from app.services.sms_service import sms_service

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            result = loop.run_until_complete(
                sms_service.send_sms(phone, message)
            )
        finally:
            loop.close()

        logger.info(f"SMS sent successfully to {phone[:6]}***")
        return {"status": "sent", "phone": phone[:6] + "***"}

    except Exception as exc:
        logger.error(f"Failed to send SMS to {phone[:6]}***: {exc}")
        raise self.retry(exc=exc)


@celery_app.task(
    name="app.tasks.notifications.send_push",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
)
def send_push(
    self,
    user_id: int,
    title: str,
    body: str,
    data: dict = None,
    image_url: str = None
):
    """
    Send push notification via Firebase Cloud Messaging.

    Args:
        user_id: Target user ID
        title: Notification title
        body: Notification body
        data: Optional data payload
        image_url: Optional image URL
    """
    import asyncio
    from app.core.firebase import firebase_service

    if not firebase_service.is_available:
        logger.warning(f"Firebase not configured, skipping push for user {user_id}")
        return {"status": "skipped", "reason": "firebase_not_configured"}

    try:
        logger.info(f"Sending push notification to user {user_id}")

        # Get user's push tokens from database
        from sqlmodel import select
        from app.models.notifications import PushToken
        from app.core.database import get_sync_session

        tokens_to_deactivate = []
        success_count = 0
        failure_count = 0

        with get_sync_session() as session:
            # Get active tokens for user
            query = select(PushToken).where(
                PushToken.user_id == user_id,
                PushToken.is_active == True
            )
            result = session.execute(query)
            tokens = result.scalars().all()

            if not tokens:
                logger.info(f"No active push tokens for user {user_id}")
                return {"status": "no_tokens", "user_id": user_id}

            # Send to each token
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                for token in tokens:
                    push_result = loop.run_until_complete(
                        firebase_service.send_notification(
                            token=token.token,
                            title=title,
                            body=body,
                            data=data,
                            image_url=image_url
                        )
                    )

                    if push_result.success:
                        success_count += 1
                        # Update last used
                        token.last_used_at = utc_now()
                        token.failed_count = 0
                    else:
                        failure_count += 1
                        token.failed_count += 1

                        # Deactivate token if it's invalid
                        if push_result.should_deactivate_token:
                            tokens_to_deactivate.append(token.id)
                            token.is_active = False
                            logger.info(f"Deactivating invalid token {token.id}")

                session.commit()
            finally:
                loop.close()

        logger.info(
            f"Push notification to user {user_id}: "
            f"{success_count} success, {failure_count} failed"
        )

        return {
            "status": "sent",
            "user_id": user_id,
            "success_count": success_count,
            "failure_count": failure_count,
            "tokens_deactivated": tokens_to_deactivate
        }

    except Exception as exc:
        logger.error(f"Failed to send push to user {user_id}: {exc}")
        raise self.retry(exc=exc)


@celery_app.task(
    name="app.tasks.notifications.send_push_to_token",
    bind=True,
    max_retries=2,
    default_retry_delay=10,
)
def send_push_to_token(
    self,
    token: str,
    token_id: int,
    title: str,
    body: str,
    data: dict = None,
    image_url: str = None,
    push_queue_id: int = None
):
    """
    Send push notification to a specific FCM token.

    Args:
        token: FCM device token
        token_id: PushToken record ID
        title: Notification title
        body: Notification body
        data: Optional data payload
        image_url: Optional image URL
        push_queue_id: PushQueue record ID for status update
    """
    import asyncio
    from app.core.firebase import firebase_service

    if not firebase_service.is_available:
        logger.warning("Firebase not configured, skipping push")
        return {"status": "skipped", "reason": "firebase_not_configured"}

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            result = loop.run_until_complete(
                firebase_service.send_notification(
                    token=token,
                    title=title,
                    body=body,
                    data=data,
                    image_url=image_url
                )
            )
        finally:
            loop.close()

        # Update database records
        from sqlmodel import select
        from app.models.notifications import PushToken, PushQueue
        from app.core.database import get_sync_session

        with get_sync_session() as session:
            # Update PushToken
            token_record = session.get(PushToken, token_id)
            if token_record:
                if result.success:
                    token_record.last_used_at = utc_now()
                    token_record.failed_count = 0
                else:
                    token_record.failed_count += 1
                    if result.should_deactivate_token:
                        token_record.is_active = False

            # Update PushQueue if provided
            if push_queue_id:
                queue_record = session.get(PushQueue, push_queue_id)
                if queue_record:
                    queue_record.attempts += 1
                    if result.success:
                        queue_record.status = "sent"
                        queue_record.sent_at = utc_now()
                    else:
                        queue_record.status = "failed"
                        queue_record.error_message = result.error[:500] if result.error else None

            session.commit()

        return {
            "status": "sent" if result.success else "failed",
            "token_id": token_id,
            "message_id": result.message_id,
            "error": result.error
        }

    except Exception as exc:
        logger.error(f"Failed to send push to token {token_id}: {exc}")
        raise self.retry(exc=exc)


@celery_app.task(name="app.tasks.notifications.send_push_multicast")
def send_push_multicast(
    tokens: List[str],
    title: str,
    body: str,
    data: dict = None,
    image_url: str = None
) -> Dict[str, Any]:
    """
    Send push notification to multiple tokens efficiently.

    Args:
        tokens: List of FCM device tokens (max 500)
        title: Notification title
        body: Notification body
        data: Optional data payload
        image_url: Optional image URL

    Returns:
        Dict with success/failure counts
    """
    import asyncio
    from app.core.firebase import firebase_service

    if not firebase_service.is_available:
        logger.warning("Firebase not configured, skipping multicast push")
        return {"status": "skipped", "reason": "firebase_not_configured"}

    if not tokens:
        return {"status": "no_tokens", "success_count": 0, "failure_count": 0}

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            results = loop.run_until_complete(
                firebase_service.send_multicast(
                    tokens=tokens,
                    title=title,
                    body=body,
                    data=data,
                    image_url=image_url
                )
            )
        finally:
            loop.close()

        success_count = sum(1 for r in results.values() if r.success)
        failure_count = sum(1 for r in results.values() if not r.success)

        # Find tokens to deactivate
        tokens_to_deactivate = [
            token for token, r in results.items()
            if r.should_deactivate_token
        ]

        if tokens_to_deactivate:
            _deactivate_tokens(tokens_to_deactivate)

        logger.info(
            f"Multicast push: {success_count} success, {failure_count} failed, "
            f"{len(tokens_to_deactivate)} deactivated"
        )

        return {
            "status": "completed",
            "success_count": success_count,
            "failure_count": failure_count,
            "tokens_deactivated": len(tokens_to_deactivate)
        }

    except Exception as e:
        logger.error(f"Multicast push failed: {e}")
        return {"status": "failed", "error": str(e)}


def _deactivate_tokens(tokens: List[str]):
    """Deactivate invalid tokens in database."""
    from sqlmodel import select
    from app.models.notifications import PushToken
    from app.core.database import get_sync_session

    try:
        with get_sync_session() as session:
            query = select(PushToken).where(PushToken.token.in_(tokens))
            result = session.execute(query)
            token_records = result.scalars().all()

            for record in token_records:
                record.is_active = False

            session.commit()
            logger.info(f"Deactivated {len(token_records)} invalid tokens")
    except Exception as e:
        logger.error(f"Failed to deactivate tokens: {e}")


@celery_app.task(name="app.tasks.notifications.send_bulk_notification")
def send_bulk_notification(
    user_ids: list[int],
    title: str,
    body: str,
    channels: list[str] = None,
    data: dict = None
):
    """
    Send notification to multiple users.

    Args:
        user_ids: List of user IDs
        title: Notification title
        body: Notification body
        channels: List of channels ["push", "email", "sms"]
        data: Optional data payload
    """
    channels = channels or ["push"]
    results = {"success": 0, "failed": 0, "by_channel": {}}

    for channel in channels:
        results["by_channel"][channel] = {"queued": 0, "failed": 0}

    for user_id in user_ids:
        try:
            if "push" in channels:
                send_push.delay(user_id, title, body, data)
                results["by_channel"]["push"]["queued"] += 1

            results["success"] += 1
        except Exception as e:
            logger.error(f"Failed to queue notification for user {user_id}: {e}")
            results["failed"] += 1

    logger.info(f"Bulk notification queued: {results}")
    return results


@celery_app.task(name="app.tasks.notifications.process_push_queue")
def process_push_queue(batch_size: int = 100):
    """
    Process pending items in the push notification queue.
    Runs periodically via Celery Beat.
    """
    from sqlmodel import select
    from app.models.notifications import PushQueue, PushToken
    from app.core.database import get_sync_session

    processed = 0
    failed = 0

    try:
        with get_sync_session() as session:
            # Get pending items
            query = select(PushQueue, PushToken).join(
                PushToken, PushQueue.token_id == PushToken.id
            ).where(
                PushQueue.status == "pending",
                PushToken.is_active == True
            ).order_by(
                PushQueue.created_at
            ).limit(batch_size)

            result = session.execute(query)
            items = result.all()

            for queue_item, token in items:
                try:
                    # Parse data JSON
                    data = None
                    if queue_item.data_json:
                        try:
                            data = json.loads(queue_item.data_json)
                        except json.JSONDecodeError:
                            pass

                    # Queue the push task
                    send_push_to_token.delay(
                        token=token.token,
                        token_id=token.id,
                        title=queue_item.title,
                        body=queue_item.body,
                        data=data,
                        image_url=queue_item.image_url,
                        push_queue_id=queue_item.id
                    )

                    # Mark as processing
                    queue_item.status = "processing"
                    queue_item.attempts += 1
                    processed += 1

                except Exception as e:
                    logger.error(f"Failed to process push queue item {queue_item.id}: {e}")
                    queue_item.status = "failed"
                    queue_item.error_message = str(e)[:500]
                    failed += 1

            session.commit()

    except Exception as e:
        logger.error(f"Push queue processing failed: {e}")

    logger.info(f"Push queue processed: {processed} queued, {failed} failed")
    return {"processed": processed, "failed": failed}


@celery_app.task(name="app.tasks.notifications.send_topic_notification")
def send_topic_notification(
    topic: str,
    title: str,
    body: str,
    data: dict = None,
    image_url: str = None
):
    """
    Send push notification to a Firebase topic.

    Args:
        topic: Topic name (e.g., "news", "store_123")
        title: Notification title
        body: Notification body
        data: Optional data payload
        image_url: Optional image URL
    """
    import asyncio
    from app.core.firebase import firebase_service

    if not firebase_service.is_available:
        logger.warning("Firebase not configured, skipping topic push")
        return {"status": "skipped", "reason": "firebase_not_configured"}

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            success = loop.run_until_complete(
                firebase_service.send_topic(
                    topic=topic,
                    title=title,
                    body=body,
                    data=data,
                    image_url=image_url
                )
            )
        finally:
            loop.close()

        return {"status": "sent" if success else "failed", "topic": topic}

    except Exception as e:
        logger.error(f"Topic push to '{topic}' failed: {e}")
        return {"status": "failed", "topic": topic, "error": str(e)}


@celery_app.task(name="app.tasks.notifications.send_daily_challenge_reminder")
def send_daily_challenge_reminder():
    """
    Send daily challenge reminder to all active users.
    Runs daily at 9:00 AM via Celery Beat.
    """
    logger.info("Sending daily challenge reminders")

    # Send to "daily_challenge" topic
    send_topic_notification.delay(
        topic="daily_challenge",
        title="Ежедневный челлендж",
        body="Новый челлендж уже ждёт вас! Заработайте баллы за правильные ответы.",
        data={"action": "open_daily_challenge"}
    )

    return {"status": "completed", "timestamp": datetime.now(timezone.utc).isoformat()}


@celery_app.task(name="app.tasks.notifications.send_deadline_reminder")
def send_deadline_reminder(enrollment_id: int, days_remaining: int):
    """
    Send deadline reminder for course enrollment.

    Args:
        enrollment_id: Enrollment ID
        days_remaining: Days until deadline
    """
    logger.info(f"Sending deadline reminder for enrollment {enrollment_id}")

    from sqlmodel import select
    from app.core.database import get_sync_session

    try:
        from app.models.learning_path import Enrollment
        from app.models.course import Course
        from app.models.user import User

        with get_sync_session() as session:
            query = select(Enrollment, User).join(
                User, Enrollment.user_id == User.id
            ).where(Enrollment.id == enrollment_id)

            result = session.execute(query)
            row = result.first()

            if not row:
                return {"status": "not_found", "enrollment_id": enrollment_id}

            enrollment, user = row

            # Determine title based on days
            if days_remaining == 0:
                title = "Срок сдачи сегодня!"
                body = f"Последний день для завершения курса."
            elif days_remaining == 1:
                title = "Завтра истекает срок"
                body = f"Осталось 24 часа для завершения курса."
            else:
                title = f"До дедлайна {days_remaining} дней"
                body = "Не забудьте завершить курс вовремя."

            # Send push
            send_push.delay(
                user_id=user.id,
                title=title,
                body=body,
                data={
                    "action": "open_enrollment",
                    "enrollment_id": str(enrollment_id)
                }
            )

            return {"status": "sent", "enrollment_id": enrollment_id, "days_remaining": days_remaining}

    except Exception as e:
        logger.error(f"Failed to send deadline reminder: {e}")
        return {"status": "failed", "error": str(e)}


@celery_app.task(name="app.tasks.notifications.cleanup_old_push_queue")
def cleanup_old_push_queue(days: int = 7):
    """
    Clean up old processed items from push queue.
    Runs weekly.
    """
    from sqlmodel import select, delete
    from app.models.notifications import PushQueue
    from app.core.database import get_sync_session

    cutoff = utc_now() - timedelta(days=days)

    try:
        with get_sync_session() as session:
            # Delete sent/failed items older than cutoff
            stmt = delete(PushQueue).where(
                PushQueue.created_at < cutoff,
                PushQueue.status.in_(["sent", "failed"])
            )
            result = session.execute(stmt)
            deleted = result.rowcount
            session.commit()

            logger.info(f"Cleaned up {deleted} old push queue items")
            return {"deleted": deleted}

    except Exception as e:
        logger.error(f"Push queue cleanup failed: {e}")
        return {"status": "failed", "error": str(e)}
