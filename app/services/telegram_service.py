"""
Telegram Bot service for notifications and user interaction.
"""

import logging
import secrets
import json
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from app.utils.datetime_utils import utc_now
from sqlalchemy import select, update, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.integrations import (
    TelegramUser, TelegramLinkCode, TelegramNotificationQueue,
    TelegramLinkStatus
)
from app.models.user import User
from app.models.learning_path import Enrollment, EnrollmentStatus
from app.models.course import Course
from app.models.microlearning import DailyChallenge, UserStreak

logger = logging.getLogger(__name__)


class TelegramService:
    """Service for Telegram bot operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Link Code Management ============

    async def generate_link_code(self, user_id: int) -> str:
        """Generate a code for linking Telegram account."""
        # Invalidate existing codes
        await self.session.execute(
            update(TelegramLinkCode)
            .where(
                and_(
                    TelegramLinkCode.user_id == user_id,
                    TelegramLinkCode.status == TelegramLinkStatus.PENDING
                )
            )
            .values(status=TelegramLinkStatus.EXPIRED)
        )

        # Generate new code
        code = secrets.token_hex(4).upper()  # 8 characters
        expires_at = utc_now() + timedelta(
            minutes=settings.TELEGRAM_LINK_CODE_EXPIRE_MINUTES
        )

        link_code = TelegramLinkCode(
            user_id=user_id,
            code=code,
            expires_at=expires_at
        )
        self.session.add(link_code)
        await self.session.commit()

        return code

    async def verify_link_code(
        self,
        code: str,
        telegram_id: int,
        telegram_username: Optional[str] = None,
        telegram_first_name: Optional[str] = None,
        telegram_last_name: Optional[str] = None
    ) -> Optional[int]:
        """Verify link code and create TelegramUser. Returns user_id if successful."""
        # Find valid code
        result = await self.session.execute(
            select(TelegramLinkCode).where(
                and_(
                    TelegramLinkCode.code == code.upper(),
                    TelegramLinkCode.status == TelegramLinkStatus.PENDING,
                    TelegramLinkCode.expires_at > utc_now()
                )
            )
        )
        link_code = result.scalar_one_or_none()

        if not link_code:
            return None

        # Check if telegram_id is already linked
        existing = await self.session.execute(
            select(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
        )
        if existing.scalar_one_or_none():
            # Already linked to another account
            return None

        # Check if user already has telegram linked
        existing_user = await self.session.execute(
            select(TelegramUser).where(TelegramUser.user_id == link_code.user_id)
        )
        if existing_user.scalar_one_or_none():
            # User already has telegram linked
            return None

        # Create TelegramUser
        telegram_user = TelegramUser(
            user_id=link_code.user_id,
            telegram_id=telegram_id,
            telegram_username=telegram_username,
            telegram_first_name=telegram_first_name,
            telegram_last_name=telegram_last_name
        )
        self.session.add(telegram_user)

        # Mark code as used
        link_code.status = TelegramLinkStatus.LINKED
        link_code.used_at = utc_now()

        await self.session.commit()

        return link_code.user_id

    async def get_telegram_user_by_telegram_id(self, telegram_id: int) -> Optional[TelegramUser]:
        """Get TelegramUser by Telegram ID."""
        result = await self.session.execute(
            select(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
        )
        return result.scalar_one_or_none()

    async def get_telegram_user_by_user_id(self, user_id: int) -> Optional[TelegramUser]:
        """Get TelegramUser by LMS user ID."""
        result = await self.session.execute(
            select(TelegramUser).where(TelegramUser.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def unlink_telegram(self, user_id: int) -> bool:
        """Unlink Telegram account from user."""
        result = await self.session.execute(
            select(TelegramUser).where(TelegramUser.user_id == user_id)
        )
        telegram_user = result.scalar_one_or_none()

        if telegram_user:
            await self.session.delete(telegram_user)
            await self.session.commit()
            return True
        return False

    async def update_telegram_settings(
        self,
        user_id: int,
        notifications_enabled: Optional[bool] = None,
        daily_digest_enabled: Optional[bool] = None,
        language: Optional[str] = None
    ) -> Optional[TelegramUser]:
        """Update Telegram notification settings."""
        result = await self.session.execute(
            select(TelegramUser).where(TelegramUser.user_id == user_id)
        )
        telegram_user = result.scalar_one_or_none()

        if not telegram_user:
            return None

        if notifications_enabled is not None:
            telegram_user.notifications_enabled = notifications_enabled
        if daily_digest_enabled is not None:
            telegram_user.daily_digest_enabled = daily_digest_enabled
        if language is not None:
            telegram_user.language = language

        telegram_user.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(telegram_user)

        return telegram_user

    async def update_last_interaction(self, telegram_id: int) -> None:
        """Update last interaction timestamp."""
        await self.session.execute(
            update(TelegramUser)
            .where(TelegramUser.telegram_id == telegram_id)
            .values(last_interaction_at=utc_now())
        )
        await self.session.commit()

    # ============ User Data for Bot ============

    async def get_user_courses(self, user_id: int, limit: int = 5) -> List[Dict[str, Any]]:
        """Get user's active courses for bot display."""
        result = await self.session.execute(
            select(Enrollment, Course)
            .join(Course, Enrollment.course_id == Course.id)
            .where(
                and_(
                    Enrollment.user_id == user_id,
                    Enrollment.status == EnrollmentStatus.IN_PROGRESS
                )
            )
            .order_by(Enrollment.updated_at.desc())
            .limit(limit)
        )
        rows = result.all()

        courses = []
        for enrollment, course in rows:
            courses.append({
                "id": course.id,
                "title": course.title_ru,
                "progress": enrollment.progress_percent or 0,
                "deadline": enrollment.deadline.isoformat() if enrollment.deadline else None
            })

        return courses

    async def get_user_stats(self, user_id: int) -> Dict[str, Any]:
        """Get user statistics for bot display."""
        # Get enrollments count
        result = await self.session.execute(
            select(Enrollment).where(Enrollment.user_id == user_id)
        )
        enrollments = result.scalars().all()

        completed = sum(1 for e in enrollments if e.status == EnrollmentStatus.COMPLETED)
        in_progress = sum(1 for e in enrollments if e.status == EnrollmentStatus.IN_PROGRESS)

        # Get streak
        result = await self.session.execute(
            select(UserStreak).where(UserStreak.user_id == user_id)
        )
        streak = result.scalar_one_or_none()

        return {
            "courses_completed": completed,
            "courses_in_progress": in_progress,
            "current_streak": streak.current_streak if streak else 0,
            "max_streak": streak.max_streak if streak else 0
        }

    async def get_daily_challenge_info(self, user_id: int) -> Optional[Dict[str, Any]]:
        """Get today's daily challenge info."""
        today = utc_now().date()

        result = await self.session.execute(
            select(DailyChallenge).where(DailyChallenge.challenge_date == today)
        )
        challenge = result.scalar_one_or_none()

        if not challenge:
            return None

        return {
            "id": challenge.id,
            "title": challenge.title_ru,
            "description": challenge.description_ru,
            "points": challenge.points_reward,
            "question_count": challenge.question_count
        }

    # ============ Notification Queue ============

    async def queue_notification(
        self,
        telegram_user_id: int,
        message_type: str,
        message_text: str,
        parse_mode: str = "HTML",
        inline_keyboard: Optional[List[List[Dict]]] = None,
        scheduled_at: Optional[datetime] = None
    ) -> TelegramNotificationQueue:
        """Add notification to queue."""
        notification = TelegramNotificationQueue(
            telegram_user_id=telegram_user_id,
            message_type=message_type,
            message_text=message_text,
            parse_mode=parse_mode,
            inline_keyboard_json=json.dumps(inline_keyboard) if inline_keyboard else None,
            scheduled_at=scheduled_at
        )
        self.session.add(notification)
        await self.session.commit()
        await self.session.refresh(notification)

        return notification

    async def queue_notification_for_user(
        self,
        user_id: int,
        message_type: str,
        message_text: str,
        parse_mode: str = "HTML",
        inline_keyboard: Optional[List[List[Dict]]] = None
    ) -> Optional[TelegramNotificationQueue]:
        """Queue notification for user by their LMS user_id."""
        telegram_user = await self.get_telegram_user_by_user_id(user_id)

        if not telegram_user or not telegram_user.notifications_enabled:
            return None

        return await self.queue_notification(
            telegram_user_id=telegram_user.id,
            message_type=message_type,
            message_text=message_text,
            parse_mode=parse_mode,
            inline_keyboard=inline_keyboard
        )

    async def get_pending_notifications(
        self,
        limit: int = 100
    ) -> List[TelegramNotificationQueue]:
        """Get pending notifications to send."""
        now = utc_now()

        result = await self.session.execute(
            select(TelegramNotificationQueue)
            .where(
                and_(
                    TelegramNotificationQueue.is_sent == False,
                    TelegramNotificationQueue.retry_count < 3,
                    (
                        (TelegramNotificationQueue.scheduled_at == None) |
                        (TelegramNotificationQueue.scheduled_at <= now)
                    )
                )
            )
            .order_by(TelegramNotificationQueue.created_at)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def mark_notification_sent(
        self,
        notification_id: int,
        success: bool,
        error_message: Optional[str] = None
    ) -> None:
        """Mark notification as sent or failed."""
        result = await self.session.execute(
            select(TelegramNotificationQueue)
            .where(TelegramNotificationQueue.id == notification_id)
        )
        notification = result.scalar_one_or_none()

        if notification:
            if success:
                notification.is_sent = True
                notification.sent_at = utc_now()
            else:
                notification.retry_count += 1
                notification.error_message = error_message

            await self.session.commit()

    async def get_users_for_daily_digest(self) -> List[TelegramUser]:
        """Get users who have daily digest enabled."""
        result = await self.session.execute(
            select(TelegramUser).where(
                and_(
                    TelegramUser.notifications_enabled == True,
                    TelegramUser.daily_digest_enabled == True
                )
            )
        )
        return list(result.scalars().all())

    # ============ Notification Formatting ============

    def format_courses_message(
        self,
        courses: List[Dict[str, Any]],
        lang: str = "ru"
    ) -> str:
        """Format courses list for Telegram message."""
        if not courses:
            if lang == "tj":
                return "Шумо курсҳои фаъол надоред."
            return "У вас нет активных курсов."

        if lang == "tj":
            header = "<b>📚 Курсҳои шумо:</b>\n\n"
        else:
            header = "<b>📚 Ваши курсы:</b>\n\n"

        lines = [header]
        for i, course in enumerate(courses, 1):
            progress = course["progress"]
            progress_bar = self._progress_bar(progress)

            lines.append(f"{i}. <b>{course['title']}</b>")
            lines.append(f"   {progress_bar} {progress:.0f}%")

            if course.get("deadline"):
                deadline_str = course["deadline"][:10]
                if lang == "tj":
                    lines.append(f"   ⏰ Мӯҳлат: {deadline_str}")
                else:
                    lines.append(f"   ⏰ Дедлайн: {deadline_str}")
            lines.append("")

        return "\n".join(lines)

    def format_stats_message(
        self,
        stats: Dict[str, Any],
        lang: str = "ru"
    ) -> str:
        """Format user stats for Telegram message."""
        if lang == "tj":
            return f"""<b>📊 Омори шумо:</b>

✅ Курсҳои анҷомдода: {stats['courses_completed']}
📖 Дар раванд: {stats['courses_in_progress']}
🔥 Силсилаи ҷорӣ: {stats['current_streak']} рӯз
🏆 Силсилаи максималӣ: {stats['max_streak']} рӯз"""
        else:
            return f"""<b>📊 Ваша статистика:</b>

✅ Курсов завершено: {stats['courses_completed']}
📖 В процессе: {stats['courses_in_progress']}
🔥 Текущая серия: {stats['current_streak']} дней
🏆 Максимальная серия: {stats['max_streak']} дней"""

    def format_daily_challenge_message(
        self,
        challenge: Dict[str, Any],
        lang: str = "ru"
    ) -> str:
        """Format daily challenge message."""
        if lang == "tj":
            return f"""<b>🎯 Челленҷи имрӯз:</b>

<b>{challenge['title']}</b>
{challenge['description']}

❓ Саволҳо: {challenge['question_count']}
⭐ Ҷойза: {challenge['points']} балл

Барои иштирок ба барнома равед!"""
        else:
            return f"""<b>🎯 Ежедневный челлендж:</b>

<b>{challenge['title']}</b>
{challenge['description']}

❓ Вопросов: {challenge['question_count']}
⭐ Награда: {challenge['points']} баллов

Зайдите в приложение, чтобы участвовать!"""

    def _progress_bar(self, percent: float, length: int = 10) -> str:
        """Generate text progress bar."""
        filled = int(percent / 100 * length)
        empty = length - filled
        return "█" * filled + "░" * empty
