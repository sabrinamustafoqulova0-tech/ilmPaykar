"""
Celery tasks for Telegram bot operations.
"""

import logging
import json
from datetime import datetime
from typing import Optional

from celery import shared_task

from app.core.config import settings
from app.core.database import get_sync_session
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


@shared_task(name="telegram.process_notification_queue")
def process_telegram_notification_queue():
    """Process pending Telegram notifications."""
    if not settings.TELEGRAM_BOT_TOKEN:
        logger.debug("Telegram bot not configured, skipping")
        return {"skipped": True, "reason": "Bot not configured"}

    from telegram import Bot
    from app.models.integrations import TelegramNotificationQueue, TelegramUser

    bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
    sent = 0
    failed = 0

    with get_sync_session() as session:
        # Get pending notifications
        notifications = session.query(TelegramNotificationQueue).filter(
            TelegramNotificationQueue.is_sent == False,
            TelegramNotificationQueue.retry_count < 3
        ).order_by(TelegramNotificationQueue.created_at).limit(100).all()

        for notification in notifications:
            try:
                # Get telegram user
                telegram_user = session.query(TelegramUser).filter(
                    TelegramUser.id == notification.telegram_user_id
                ).first()

                if not telegram_user:
                    notification.is_sent = True  # Mark as sent to skip
                    notification.error_message = "User not found"
                    continue

                # Parse inline keyboard if present
                reply_markup = None
                if notification.inline_keyboard_json:
                    keyboard_data = json.loads(notification.inline_keyboard_json)
                    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
                    keyboard = [
                        [InlineKeyboardButton(**btn) for btn in row]
                        for row in keyboard_data
                    ]
                    reply_markup = InlineKeyboardMarkup(keyboard)

                # Send message
                bot.send_message(
                    chat_id=telegram_user.telegram_id,
                    text=notification.message_text,
                    parse_mode=notification.parse_mode,
                    reply_markup=reply_markup
                )

                notification.is_sent = True
                notification.sent_at = utc_now()
                sent += 1

            except Exception as e:
                logger.error(f"Failed to send telegram notification {notification.id}: {e}")
                notification.retry_count += 1
                notification.error_message = str(e)[:500]
                failed += 1

        session.commit()

    return {"sent": sent, "failed": failed}


@shared_task(name="telegram.send_daily_digest")
def send_daily_digest():
    """Send daily digest to users who enabled it."""
    if not settings.TELEGRAM_BOT_TOKEN:
        return {"skipped": True, "reason": "Bot not configured"}

    from app.models.integrations import TelegramUser, TelegramNotificationQueue
    from app.models.learning_path import Enrollment, EnrollmentStatus
    from app.models.course import Course
    from app.models.microlearning import UserStreak

    queued = 0

    with get_sync_session() as session:
        # Get users with daily digest enabled
        telegram_users = session.query(TelegramUser).filter(
            TelegramUser.notifications_enabled == True,
            TelegramUser.daily_digest_enabled == True
        ).all()

        for telegram_user in telegram_users:
            try:
                # Get user's active courses
                courses = session.query(Enrollment, Course).join(
                    Course, Enrollment.course_id == Course.id
                ).filter(
                    Enrollment.user_id == telegram_user.user_id,
                    Enrollment.status == EnrollmentStatus.IN_PROGRESS
                ).order_by(Enrollment.updated_at.desc()).limit(3).all()

                # Get streak
                streak = session.query(UserStreak).filter(
                    UserStreak.user_id == telegram_user.user_id
                ).first()

                lang = telegram_user.language

                # Build message
                if lang == "tj":
                    message = "🌅 <b>Субҳ ба хайр!</b>\n\n"
                    if courses:
                        message += "📚 <b>Курсҳои фаъоли шумо:</b>\n"
                        for enrollment, course in courses:
                            progress = enrollment.progress_percent or 0
                            message += f"• {course.title_ru}: {progress:.0f}%\n"
                        message += "\n"
                    if streak and streak.current_streak > 0:
                        message += f"🔥 Силсилаи шумо: {streak.current_streak} рӯз\n\n"
                    message += "Имрӯз омӯзишро идома диҳед! 💪"
                else:
                    message = "🌅 <b>Доброе утро!</b>\n\n"
                    if courses:
                        message += "📚 <b>Ваши активные курсы:</b>\n"
                        for enrollment, course in courses:
                            progress = enrollment.progress_percent or 0
                            message += f"• {course.title_ru}: {progress:.0f}%\n"
                        message += "\n"
                    if streak and streak.current_streak > 0:
                        message += f"🔥 Ваша серия: {streak.current_streak} дней\n\n"
                    message += "Продолжайте обучение сегодня! 💪"

                # Queue notification
                notification = TelegramNotificationQueue(
                    telegram_user_id=telegram_user.id,
                    message_type="daily_digest",
                    message_text=message,
                    parse_mode="HTML",
                    inline_keyboard_json=json.dumps([[
                        {"text": "📱 Открыть" if lang == "ru" else "📱 Кушодан",
                         "url": settings.FRONTEND_URL}
                    ]])
                )
                session.add(notification)
                queued += 1

            except Exception as e:
                logger.error(f"Failed to create digest for user {telegram_user.user_id}: {e}")

        session.commit()

    # Process queue immediately
    process_telegram_notification_queue.delay()

    return {"queued": queued}


@shared_task(name="telegram.send_deadline_reminder")
def send_deadline_reminder(user_id: int, course_title: str, days_left: int, lang: str = "ru"):
    """Send deadline reminder to user via Telegram."""
    if not settings.TELEGRAM_BOT_TOKEN:
        return {"skipped": True}

    from app.models.integrations import TelegramUser, TelegramNotificationQueue

    with get_sync_session() as session:
        telegram_user = session.query(TelegramUser).filter(
            TelegramUser.user_id == user_id,
            TelegramUser.notifications_enabled == True
        ).first()

        if not telegram_user:
            return {"skipped": True, "reason": "User not linked or notifications disabled"}

        if lang == "tj":
            if days_left == 0:
                message = f"⚠️ <b>Мӯҳлат имрӯз!</b>\n\nКурс: {course_title}\n\nИмрӯз ба анҷом расонед!"
            else:
                message = f"⏰ <b>Мӯҳлат наздик аст!</b>\n\nКурс: {course_title}\nМонда: {days_left} рӯз"
        else:
            if days_left == 0:
                message = f"⚠️ <b>Дедлайн сегодня!</b>\n\nКурс: {course_title}\n\nЗавершите сегодня!"
            else:
                message = f"⏰ <b>Приближается дедлайн!</b>\n\nКурс: {course_title}\nОсталось: {days_left} дней"

        notification = TelegramNotificationQueue(
            telegram_user_id=telegram_user.id,
            message_type="deadline_reminder",
            message_text=message,
            parse_mode="HTML",
            inline_keyboard_json=json.dumps([[
                {"text": "📖 Продолжить" if lang == "ru" else "📖 Идома додан",
                 "url": settings.FRONTEND_URL}
            ]])
        )
        session.add(notification)
        session.commit()

    return {"queued": True}


@shared_task(name="telegram.send_achievement_notification")
def send_achievement_notification(user_id: int, achievement_name: str, points: int, lang: str = "ru"):
    """Send achievement notification to user via Telegram."""
    if not settings.TELEGRAM_BOT_TOKEN:
        return {"skipped": True}

    from app.models.integrations import TelegramUser, TelegramNotificationQueue

    with get_sync_session() as session:
        telegram_user = session.query(TelegramUser).filter(
            TelegramUser.user_id == user_id,
            TelegramUser.notifications_enabled == True
        ).first()

        if not telegram_user:
            return {"skipped": True}

        if lang == "tj":
            message = f"🏆 <b>Табрик!</b>\n\nШумо дастовард гирифтед:\n<b>{achievement_name}</b>\n\n+{points} балл"
        else:
            message = f"🏆 <b>Поздравляем!</b>\n\nВы получили достижение:\n<b>{achievement_name}</b>\n\n+{points} баллов"

        notification = TelegramNotificationQueue(
            telegram_user_id=telegram_user.id,
            message_type="achievement",
            message_text=message,
            parse_mode="HTML"
        )
        session.add(notification)
        session.commit()

    return {"queued": True}


@shared_task(name="telegram.send_course_completion_notification")
def send_course_completion_notification(user_id: int, course_title: str, score: Optional[float], lang: str = "ru"):
    """Send course completion notification to user via Telegram."""
    if not settings.TELEGRAM_BOT_TOKEN:
        return {"skipped": True}

    from app.models.integrations import TelegramUser, TelegramNotificationQueue

    with get_sync_session() as session:
        telegram_user = session.query(TelegramUser).filter(
            TelegramUser.user_id == user_id,
            TelegramUser.notifications_enabled == True
        ).first()

        if not telegram_user:
            return {"skipped": True}

        score_text = f" с результатом {score:.0f}%" if score else ""

        if lang == "tj":
            score_text = f" бо натиҷаи {score:.0f}%" if score else ""
            message = f"🎉 <b>Табрик!</b>\n\nШумо курсро анҷом додед{score_text}:\n<b>{course_title}</b>"
        else:
            message = f"🎉 <b>Поздравляем!</b>\n\nВы завершили курс{score_text}:\n<b>{course_title}</b>"

        notification = TelegramNotificationQueue(
            telegram_user_id=telegram_user.id,
            message_type="course_completion",
            message_text=message,
            parse_mode="HTML"
        )
        session.add(notification)
        session.commit()

    return {"queued": True}


@shared_task(name="telegram.cleanup_old_notifications")
def cleanup_old_notifications(days: int = 30):
    """Clean up old sent notifications."""
    from app.models.integrations import TelegramNotificationQueue
    from datetime import timedelta

    with get_sync_session() as session:
        cutoff = utc_now() - timedelta(days=days)

        deleted = session.query(TelegramNotificationQueue).filter(
            TelegramNotificationQueue.is_sent == True,
            TelegramNotificationQueue.sent_at < cutoff
        ).delete()

        session.commit()

    return {"deleted": deleted}
