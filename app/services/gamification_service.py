"""
Gamification Service - points, achievements, levels, rewards.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Tuple

from app.utils.datetime_utils import utc_now
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, or_, and_

from app.models.course import Course
from app.models.gamification import (
    Level, Achievement, UserAchievement, UserPoints, PointTransaction,
    Reward, RewardRedemption, LeaderboardCache,
    PointTransactionType, AchievementCategory, AchievementRarity
)
from app.models.user import User
from app.models.microlearning import UserStreak
from app.models.notifications import NotificationType, NotificationChannel, NotificationPriority

logger = logging.getLogger(__name__)


# Point values for different actions
POINT_VALUES = {
    PointTransactionType.COURSE_COMPLETED: 100,
    PointTransactionType.MODULE_COMPLETED: 10,
    PointTransactionType.QUIZ_PASSED: 20,
    PointTransactionType.QUIZ_PERFECT: 50,
    PointTransactionType.DAILY_CHALLENGE: 10,
    PointTransactionType.DAILY_CHALLENGE_PERFECT: 15,
    PointTransactionType.STREAK_BONUS: 100,  # Per 7-day streak
    PointTransactionType.FIRST_IN_STORE: 200,
    PointTransactionType.MICRO_LESSON: 5,
    PointTransactionType.FLASHCARD_SESSION: 5,
}


class GamificationService:
    """Service for gamification features."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Level Methods ============

    async def get_levels(self) -> List[Level]:
        """Get all levels."""
        result = await self.session.execute(
            select(Level).order_by(Level.level_number)
        )
        return list(result.scalars().all())

    async def get_level_by_points(self, points: int) -> Optional[Level]:
        """Get level for given points."""
        result = await self.session.execute(
            select(Level).where(
                Level.min_points <= points,
                Level.max_points > points
            )
        )
        return result.scalar_one_or_none()

    async def create_level(self, **kwargs) -> Level:
        """Create a level."""
        level = Level(**kwargs)
        self.session.add(level)
        await self.session.commit()
        await self.session.refresh(level)
        return level

    # ============ Points Methods ============

    async def get_user_points(self, user_id: int, for_update: bool = False) -> UserPoints:
        """Get or create user points record."""
        query = select(UserPoints).where(UserPoints.user_id == user_id)
        if for_update:
            query = query.with_for_update()
        result = await self.session.execute(query)
        user_points = result.scalar_one_or_none()

        if not user_points:
            user_points = UserPoints(user_id=user_id)
            self.session.add(user_points)
            await self.session.commit()
            await self.session.refresh(user_points)

        return user_points

    async def award_points(
        self,
        user_id: int,
        transaction_type: PointTransactionType,
        points: Optional[int] = None,
        description_ru: Optional[str] = None,
        description_tj: Optional[str] = None,
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None,
        created_by: Optional[int] = None
    ) -> PointTransaction:
        """Award points to user."""
        if points is None:
            points = POINT_VALUES.get(transaction_type, 0)

        if points < 0:
            raise ValueError("Points must be non-negative")

        user_points = await self.get_user_points(user_id, for_update=True)
        transaction = await self._build_point_award(
            user_points=user_points,
            user_id=user_id,
            transaction_type=transaction_type,
            points=points,
            description_ru=description_ru,
            description_tj=description_tj,
            reference_type=reference_type,
            reference_id=reference_id,
            created_by=created_by,
        )
        await self.session.commit()
        await self.session.refresh(transaction)
        return transaction

    async def award_points_once(
        self,
        user_id: int,
        transaction_type: PointTransactionType,
        points: Optional[int] = None,
        description_ru: Optional[str] = None,
        description_tj: Optional[str] = None,
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None,
        created_by: Optional[int] = None,
    ) -> Tuple[PointTransaction, bool]:
        """Award points only once for the given reference and transaction type."""
        if points is None:
            points = POINT_VALUES.get(transaction_type, 0)

        if points < 0:
            raise ValueError("Points must be non-negative")

        user_points = await self.get_user_points(user_id, for_update=True)
        existing = await self._get_existing_transaction(
            user_id=user_id,
            transaction_type=transaction_type,
            reference_type=reference_type,
            reference_id=reference_id,
        )
        if existing:
            return existing, False

        transaction = await self._build_point_award(
            user_points=user_points,
            user_id=user_id,
            transaction_type=transaction_type,
            points=points,
            description_ru=description_ru,
            description_tj=description_tj,
            reference_type=reference_type,
            reference_id=reference_id,
            created_by=created_by,
        )
        await self.session.commit()
        await self.session.refresh(transaction)
        return transaction, True

    async def record_module_completion(self, user_id: int, module_id: int) -> bool:
        """Award module completion points once per module."""
        _, awarded = await self.award_points_once(
            user_id=user_id,
            transaction_type=PointTransactionType.MODULE_COMPLETED,
            reference_type="course_module",
            reference_id=module_id,
        )
        return awarded

    async def record_course_completion(self, user_id: int, course_id: int) -> bool:
        """Award course completion points and achievements once per course."""
        course_result = await self.session.execute(
            select(Course.completion_points).where(Course.id == course_id)
        )
        completion_points = course_result.scalar_one_or_none()
        if completion_points is None:
            completion_points = POINT_VALUES[PointTransactionType.COURSE_COMPLETED]

        _, awarded = await self.award_points_once(
            user_id=user_id,
            transaction_type=PointTransactionType.COURSE_COMPLETED,
            points=completion_points,
            reference_type="course",
            reference_id=course_id,
        )
        if awarded:
            await self.check_and_award_achievements(
                user_id=user_id,
                event_type="course_completed",
                event_data={"course_id": course_id},
            )
        return awarded

    async def record_quiz_pass(
        self,
        user_id: int,
        quiz_id: int,
        score_percent: int,
    ) -> bool:
        """Award quiz pass points once per quiz and update achievements."""
        _, pass_awarded = await self.award_points_once(
            user_id=user_id,
            transaction_type=PointTransactionType.QUIZ_PASSED,
            reference_type="quiz",
            reference_id=quiz_id,
        )

        perfect_awarded = False
        if score_percent == 100:
            _, perfect_awarded = await self.award_points_once(
                user_id=user_id,
                transaction_type=PointTransactionType.QUIZ_PERFECT,
                reference_type="quiz",
                reference_id=quiz_id,
            )

        if pass_awarded:
            await self.check_and_award_achievements(
                user_id=user_id,
                event_type="quiz_passed",
                event_data={"quiz_id": quiz_id, "score": score_percent},
            )
        elif perfect_awarded:
            await self.update_achievement_progress(user_id, "perfect_quiz")
            await self.update_achievement_progress(user_id, "perfect_quizzes_10")
            await self.session.commit()

        return pass_awarded or perfect_awarded

    async def spend_points(
        self,
        user_id: int,
        points: int,
        transaction_type: PointTransactionType,
        description_ru: str,
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None
    ) -> Tuple[bool, Optional[PointTransaction], str]:
        """Spend user points."""
        user_points = await self.get_user_points(user_id, for_update=True)

        if user_points.current_balance < points:
            return False, None, "Недостаточно баллов"

        # Update balance
        user_points.total_spent += points
        user_points.current_balance -= points
        user_points.updated_at = utc_now()

        # Create transaction
        transaction = PointTransaction(
            user_id=user_id,
            transaction_type=transaction_type,
            points=-points,
            balance_after=user_points.current_balance,
            reference_type=reference_type,
            reference_id=reference_id,
            description_ru=description_ru
        )
        self.session.add(transaction)

        await self.session.commit()
        await self.session.refresh(transaction)
        return True, transaction, "Баллы списаны"

    async def adjust_points(
        self,
        user_id: int,
        points: int,
        reason: str,
        adjusted_by: int
    ) -> PointTransaction:
        """Admin point adjustment."""
        user_points = await self.get_user_points(user_id, for_update=True)

        # Check that balance doesn't go negative
        new_balance = user_points.current_balance + points
        if new_balance < 0:
            raise ValueError(f"Недостаточно баллов. Текущий баланс: {user_points.current_balance}")

        user_points.current_balance = new_balance
        if points > 0:
            user_points.total_earned += points
        user_points.updated_at = utc_now()

        transaction = PointTransaction(
            user_id=user_id,
            transaction_type=PointTransactionType.ADMIN_ADJUSTMENT,
            points=points,
            balance_after=user_points.current_balance,
            description_ru=f"Корректировка: {reason}",
            created_by=adjusted_by
        )
        self.session.add(transaction)

        # Check level up if points increased
        if points > 0:
            await self._check_level_up(user_points)

        await self.session.commit()
        await self.session.refresh(transaction)
        return transaction

    async def get_transactions(
        self,
        user_id: int,
        transaction_type: Optional[PointTransactionType] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[PointTransaction]:
        """Get user's point transactions."""
        query = select(PointTransaction).where(
            PointTransaction.user_id == user_id
        )

        if transaction_type:
            query = query.where(PointTransaction.transaction_type == transaction_type)

        query = query.order_by(PointTransaction.created_at.desc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def _check_level_up(self, user_points: UserPoints) -> Optional[Level]:
        """Check and update user level. Returns new level if leveled up."""
        new_level = await self.get_level_by_points(user_points.total_earned)

        if new_level and new_level.level_number > user_points.current_level:
            old_level = user_points.current_level
            # Level up!
            user_points.current_level = new_level.level_number

            # Calculate progress to next level
            points_in_level = user_points.total_earned - new_level.min_points
            level_range = new_level.max_points - new_level.min_points
            user_points.level_progress = (points_in_level / level_range * 100) if level_range > 0 else 0

            # Create level-up notification
            await self._create_level_up_notification(user_points.user_id, new_level, old_level)

            return new_level
        return None

    async def _create_level_up_notification(
        self,
        user_id: int,
        new_level: Level,
        old_level: int
    ):
        """Create notification for level up."""
        from app.models.notifications import Notification

        notification = Notification(
            user_id=user_id,
            notification_type=NotificationType.LEVEL_UP,
            title_ru=f"Новый уровень: {new_level.name_ru}!",
            title_tj=f"Сатҳи нав: {new_level.name_tj or new_level.name_ru}!",
            message_ru=f"Поздравляем! Вы достигли уровня {new_level.level_number}. Продолжайте в том же духе!",
            message_tj=f"Табрик! Шумо ба сатҳи {new_level.level_number} расидед. Идома диҳед!",
            icon=new_level.icon or "trophy",
            priority=NotificationPriority.HIGH,
            reference_type="level",
            reference_id=new_level.id,
            action_url="/profile/achievements",
            channels_json=json.dumps([NotificationChannel.IN_APP.value, NotificationChannel.PUSH.value])
        )
        self.session.add(notification)
        logger.info(f"Level up notification created for user {user_id}: level {old_level} -> {new_level.level_number}")

    async def _get_existing_transaction(
        self,
        user_id: int,
        transaction_type: PointTransactionType,
        reference_type: Optional[str],
        reference_id: Optional[int],
    ) -> Optional[PointTransaction]:
        """Get an existing transaction for the same user, type, and reference."""
        query = select(PointTransaction).where(
            PointTransaction.user_id == user_id,
            PointTransaction.transaction_type == transaction_type,
        )

        if reference_type is None:
            query = query.where(PointTransaction.reference_type.is_(None))
        else:
            query = query.where(PointTransaction.reference_type == reference_type)

        if reference_id is None:
            query = query.where(PointTransaction.reference_id.is_(None))
        else:
            query = query.where(PointTransaction.reference_id == reference_id)

        result = await self.session.execute(query.limit(1))
        return result.scalar_one_or_none()

    async def _build_point_award(
        self,
        user_points: UserPoints,
        user_id: int,
        transaction_type: PointTransactionType,
        points: int,
        description_ru: Optional[str] = None,
        description_tj: Optional[str] = None,
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None,
        created_by: Optional[int] = None,
    ) -> PointTransaction:
        """Apply an award to the locked user points row and create a transaction."""
        user_points.total_earned += points
        user_points.current_balance += points
        user_points.updated_at = utc_now()

        if not description_ru:
            description_ru = self._get_transaction_description(transaction_type, points)

        transaction = PointTransaction(
            user_id=user_id,
            transaction_type=transaction_type,
            points=points,
            balance_after=user_points.current_balance,
            reference_type=reference_type,
            reference_id=reference_id,
            description_ru=description_ru,
            description_tj=description_tj,
            created_by=created_by,
        )
        self.session.add(transaction)

        await self._check_level_up(user_points)
        return transaction

    def _get_transaction_description(
        self,
        transaction_type: PointTransactionType,
        points: int
    ) -> str:
        """Get description for transaction type."""
        descriptions = {
            PointTransactionType.COURSE_COMPLETED: f"Завершение курса (+{points})",
            PointTransactionType.MODULE_COMPLETED: f"Завершение модуля (+{points})",
            PointTransactionType.QUIZ_PASSED: f"Тест сдан (+{points})",
            PointTransactionType.QUIZ_PERFECT: f"Тест на 100% (+{points})",
            PointTransactionType.DAILY_CHALLENGE: f"Ежедневный челлендж (+{points})",
            PointTransactionType.DAILY_CHALLENGE_PERFECT: f"Идеальный челлендж (+{points})",
            PointTransactionType.STREAK_BONUS: f"Бонус за серию (+{points})",
            PointTransactionType.FIRST_IN_STORE: f"Первый в магазине (+{points})",
            PointTransactionType.ACHIEVEMENT_UNLOCKED: f"Достижение получено (+{points})",
            PointTransactionType.MICRO_LESSON: f"Микро-урок (+{points})",
            PointTransactionType.FLASHCARD_SESSION: f"Изучение карточек (+{points})",
            PointTransactionType.REWARD_REDEEMED: f"Получение награды ({points})",
            PointTransactionType.BONUS: f"Бонус (+{points})",
        }
        return descriptions.get(transaction_type, f"Транзакция ({points})")

    # ============ Achievement Methods ============

    async def get_achievements(
        self,
        category: Optional[AchievementCategory] = None,
        include_hidden: bool = False
    ) -> List[Achievement]:
        """Get all achievements."""
        query = select(Achievement).where(Achievement.is_active == True)

        if category:
            query = query.where(Achievement.category == category)

        if not include_hidden:
            query = query.where(Achievement.is_hidden == False)

        query = query.order_by(Achievement.sort_order, Achievement.rarity)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_user_achievements(
        self,
        user_id: int,
        include_incomplete: bool = True
    ) -> List[dict]:
        """Get user's achievements with progress."""
        # Get all achievements
        achievements = await self.get_achievements(include_hidden=True)

        # Batch fetch all user achievements for this user (avoid N+1)
        achievement_ids = [a.id for a in achievements]
        user_ach_map = {}
        if achievement_ids:
            result = await self.session.execute(
                select(UserAchievement).where(
                    UserAchievement.user_id == user_id,
                    UserAchievement.achievement_id.in_(achievement_ids)
                )
            )
            for ua in result.scalars().all():
                user_ach_map[ua.achievement_id] = ua

        user_achievements = []
        for achievement in achievements:
            user_ach = user_ach_map.get(achievement.id)

            if user_ach:
                user_achievements.append({
                    'id': user_ach.id,
                    'achievement_id': achievement.id,
                    'achievement': achievement,
                    'progress': user_ach.progress,
                    'target': user_ach.target,
                    'progress_percent': user_ach.progress_percent,
                    'is_completed': user_ach.is_completed,
                    'completed_at': user_ach.completed_at
                })
            elif include_incomplete and not achievement.is_hidden:
                # Parse requirements to get target
                requirements = json.loads(achievement.requirements_json)
                target = requirements.get('value', 1)

                user_achievements.append({
                    'id': None,
                    'achievement_id': achievement.id,
                    'achievement': achievement,
                    'progress': 0,
                    'target': target,
                    'progress_percent': 0,
                    'is_completed': False,
                    'completed_at': None
                })

        return user_achievements

    async def create_achievement(
        self,
        code: str,
        name_ru: str,
        name_tj: str,
        description_ru: str,
        description_tj: str,
        category: AchievementCategory,
        requirements: dict,
        **kwargs
    ) -> Achievement:
        """Create an achievement."""
        achievement = Achievement(
            code=code,
            name_ru=name_ru,
            name_tj=name_tj,
            description_ru=description_ru,
            description_tj=description_tj,
            category=category,
            requirements_json=json.dumps(requirements),
            **kwargs
        )
        self.session.add(achievement)
        await self.session.commit()
        await self.session.refresh(achievement)
        return achievement

    async def update_achievement_progress(
        self,
        user_id: int,
        achievement_code: str,
        progress_increment: int = 1
    ) -> Optional[dict]:
        """Update user's progress on an achievement."""
        # Get achievement
        result = await self.session.execute(
            select(Achievement).where(Achievement.code == achievement_code)
        )
        achievement = result.scalar_one_or_none()
        if not achievement:
            return None

        # Parse requirements
        requirements = json.loads(achievement.requirements_json)
        target = requirements.get('value', 1)

        # Get or create user achievement
        result = await self.session.execute(
            select(UserAchievement).where(
                UserAchievement.user_id == user_id,
                UserAchievement.achievement_id == achievement.id
            )
        )
        user_ach = result.scalar_one_or_none()

        if not user_ach:
            user_ach = UserAchievement(
                user_id=user_id,
                achievement_id=achievement.id,
                target=target
            )
            self.session.add(user_ach)

        # Already completed
        if user_ach.is_completed:
            return {
                'achievement_code': achievement_code,
                'progress': user_ach.progress,
                'target': target,
                'progress_percent': 100,
                'is_completed': True,
                'is_new_completion': False,
                'points_earned': 0
            }

        # Update progress
        user_ach.progress += progress_increment
        user_ach.progress_percent = min(100, (user_ach.progress / target * 100)) if target > 0 else 0
        user_ach.updated_at = utc_now()

        is_new_completion = False
        points_earned = 0

        # Check completion
        if user_ach.progress >= target:
            user_ach.is_completed = True
            user_ach.completed_at = utc_now()
            is_new_completion = True

            # Award points
            if achievement.points_reward > 0:
                await self.award_points(
                    user_id=user_id,
                    transaction_type=PointTransactionType.ACHIEVEMENT_UNLOCKED,
                    points=achievement.points_reward,
                    description_ru=f"Достижение: {achievement.name_ru}",
                    reference_type="achievement",
                    reference_id=achievement.id
                )
                points_earned = achievement.points_reward

            # Update user achievements count
            user_points = await self.get_user_points(user_id)
            user_points.achievements_count += 1

        await self.session.commit()

        return {
            'achievement_code': achievement_code,
            'progress': user_ach.progress,
            'target': target,
            'progress_percent': user_ach.progress_percent,
            'is_completed': user_ach.is_completed,
            'is_new_completion': is_new_completion,
            'points_earned': points_earned
        }

    async def check_and_award_achievements(
        self,
        user_id: int,
        event_type: str,
        event_data: dict = None
    ):
        """Check and award achievements based on event."""
        # Map event types to achievement checks
        if event_type == "course_completed":
            await self.update_achievement_progress(user_id, "first_course")
            await self.update_achievement_progress(user_id, "courses_10")
            await self.update_achievement_progress(user_id, "courses_50")

            # Update user stats
            user_points = await self.get_user_points(user_id)
            user_points.courses_completed += 1

        elif event_type == "quiz_passed":
            await self.update_achievement_progress(user_id, "quizzes_10")
            await self.update_achievement_progress(user_id, "quizzes_50")

            if event_data and event_data.get('score') == 100:
                await self.update_achievement_progress(user_id, "perfect_quiz")
                await self.update_achievement_progress(user_id, "perfect_quizzes_10")

            # Update user stats
            user_points = await self.get_user_points(user_id)
            user_points.quizzes_passed += 1

        elif event_type == "streak_milestone":
            streak_days = event_data.get('streak_days', 0) if event_data else 0
            if streak_days >= 7:
                await self.update_achievement_progress(user_id, "streak_7")
            if streak_days >= 30:
                await self.update_achievement_progress(user_id, "streak_30")

        await self.session.commit()

    # ============ Reward Methods ============

    async def get_rewards(
        self,
        user_id: Optional[int] = None,
        category: Optional[str] = None,
        active_only: bool = True
    ) -> List[dict]:
        """Get available rewards."""
        query = select(Reward)

        if active_only:
            query = query.where(Reward.is_active == True)
            now = utc_now()
            query = query.where(
                or_(
                    Reward.available_from == None,
                    Reward.available_from <= now
                )
            )
            query = query.where(
                or_(
                    Reward.available_until == None,
                    Reward.available_until > now
                )
            )

        if category:
            query = query.where(Reward.category == category)

        query = query.order_by(Reward.points_cost)

        result = await self.session.execute(query)
        rewards = list(result.scalars().all())

        # Add user-specific info
        rewards_with_info = []
        user_level = 1
        user_balance = 0

        if user_id:
            user_points = await self.get_user_points(user_id)
            user_level = user_points.current_level
            user_balance = user_points.current_balance

        for reward in rewards:
            reward_dict = reward.__dict__.copy()

            # Calculate remaining quantity
            if reward.quantity_available is not None:
                reward_dict['quantity_remaining'] = reward.quantity_available - reward.quantity_redeemed
            else:
                reward_dict['quantity_remaining'] = None

            # Check if user can redeem
            can_redeem = True
            reason = None

            if user_level < reward.min_level:
                can_redeem = False
                reason = f"Требуется уровень {reward.min_level}"
            elif user_balance < reward.points_cost:
                can_redeem = False
                reason = "Недостаточно баллов"
            elif reward.quantity_available is not None and reward_dict['quantity_remaining'] <= 0:
                can_redeem = False
                reason = "Нет в наличии"
            elif reward.max_per_user and user_id:
                # Check user's redemption count
                count_result = await self.session.execute(
                    select(func.count(RewardRedemption.id)).where(
                        RewardRedemption.user_id == user_id,
                        RewardRedemption.reward_id == reward.id
                    )
                )
                user_redemptions = count_result.scalar() or 0
                if user_redemptions >= reward.max_per_user:
                    can_redeem = False
                    reason = "Достигнут лимит"

            reward_dict['can_redeem'] = can_redeem
            reward_dict['reason_cannot_redeem'] = reason

            rewards_with_info.append(reward_dict)

        return rewards_with_info

    async def create_reward(self, created_by: int, **kwargs) -> Reward:
        """Create a reward."""
        reward = Reward(created_by=created_by, **kwargs)
        self.session.add(reward)
        await self.session.commit()
        await self.session.refresh(reward)
        return reward

    async def redeem_reward(
        self,
        user_id: int,
        reward_id: int
    ) -> Tuple[bool, Optional[RewardRedemption], str]:
        """Redeem a reward."""
        # Get reward
        result = await self.session.execute(
            select(Reward).where(Reward.id == reward_id)
        )
        reward = result.scalar_one_or_none()

        if not reward:
            return False, None, "Награда не найдена"

        if not reward.is_active:
            return False, None, "Награда недоступна"

        # Get user points
        user_points = await self.get_user_points(user_id)

        # Check level
        if user_points.current_level < reward.min_level:
            return False, None, f"Требуется уровень {reward.min_level}"

        # Check balance
        if user_points.current_balance < reward.points_cost:
            return False, None, "Недостаточно баллов"

        # Check quantity
        if reward.quantity_available is not None:
            if reward.quantity_redeemed >= reward.quantity_available:
                return False, None, "Нет в наличии"

        # Check max per user
        if reward.max_per_user:
            count_result = await self.session.execute(
                select(func.count(RewardRedemption.id)).where(
                    RewardRedemption.user_id == user_id,
                    RewardRedemption.reward_id == reward_id
                )
            )
            user_redemptions = count_result.scalar() or 0
            if user_redemptions >= reward.max_per_user:
                return False, None, "Достигнут лимит"

        # Spend points
        success, transaction, message = await self.spend_points(
            user_id=user_id,
            points=reward.points_cost,
            transaction_type=PointTransactionType.REWARD_REDEEMED,
            description_ru=f"Получение: {reward.name_ru}",
            reference_type="reward",
            reference_id=reward_id
        )

        if not success:
            return False, None, message

        # Create redemption
        redemption = RewardRedemption(
            user_id=user_id,
            reward_id=reward_id,
            points_spent=reward.points_cost,
            transaction_id=transaction.id
        )
        self.session.add(redemption)

        # Update reward quantity
        reward.quantity_redeemed += 1

        await self.session.commit()
        await self.session.refresh(redemption)

        return True, redemption, "Награда получена"

    async def get_user_redemptions(
        self,
        user_id: int,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[dict]:
        """Get user's reward redemptions."""
        query = select(RewardRedemption, Reward).join(
            Reward, RewardRedemption.reward_id == Reward.id
        ).where(RewardRedemption.user_id == user_id)

        if status:
            query = query.where(RewardRedemption.status == status)

        query = query.order_by(RewardRedemption.created_at.desc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        rows = result.all()

        return [{
            'id': redemption.id,
            'reward_id': redemption.reward_id,
            'reward_name': reward.name_ru,
            'points_spent': redemption.points_spent,
            'status': redemption.status,
            'status_note': redemption.status_note,
            'created_at': redemption.created_at,
            'fulfilled_at': redemption.fulfilled_at
        } for redemption, reward in rows]

    async def update_redemption_status(
        self,
        redemption_id: int,
        status: str,
        status_note: Optional[str] = None,
        updated_by: int = None
    ) -> Optional[RewardRedemption]:
        """Update redemption status (admin)."""
        result = await self.session.execute(
            select(RewardRedemption).where(RewardRedemption.id == redemption_id)
        )
        redemption = result.scalar_one_or_none()

        if not redemption:
            return None

        redemption.status = status
        redemption.status_note = status_note
        redemption.updated_at = utc_now()

        if status == "fulfilled":
            redemption.fulfilled_by = updated_by
            redemption.fulfilled_at = utc_now()

        await self.session.commit()
        await self.session.refresh(redemption)
        return redemption

    # ============ Leaderboard Methods ============

    async def get_leaderboard(
        self,
        period: str = "weekly",
        scope: str = "global",
        scope_id: Optional[int] = None,
        limit: int = 50,
        current_user_id: Optional[int] = None
    ) -> dict:
        """Get leaderboard."""
        # Try to get from cache
        cache_result = await self.session.execute(
            select(LeaderboardCache).where(
                LeaderboardCache.period == period,
                LeaderboardCache.scope_type == scope,
                LeaderboardCache.scope_id == scope_id,
                LeaderboardCache.valid_until > utc_now()
            )
        )
        cached = cache_result.scalar_one_or_none()

        if cached:
            data = json.loads(cached.data_json)
            entries = data['entries'][:limit]
        else:
            # Build leaderboard from scratch
            entries = await self._build_leaderboard(period, scope, scope_id, limit)

            # Cache it
            await self._cache_leaderboard(period, scope, scope_id, entries)

        # Find current user's rank
        my_rank = None
        my_entry = None

        if current_user_id:
            for entry in entries:
                if entry['user_id'] == current_user_id:
                    my_rank = entry['rank']
                    my_entry = entry
                    break

        return {
            'period': period,
            'scope': scope,
            'scope_id': scope_id,
            'entries': entries[:limit],
            'my_rank': my_rank,
            'my_entry': my_entry,
            'total_participants': len(entries),
            'computed_at': utc_now()
        }

    async def _build_leaderboard(
        self,
        period: str,
        scope: str,
        scope_id: Optional[int],
        limit: int = 100
    ) -> List[dict]:
        """Build leaderboard from database."""
        # Calculate date range
        now = utc_now()
        if period == "daily":
            start_date = now.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == "weekly":
            start_date = now - timedelta(days=7)
        elif period == "monthly":
            start_date = now - timedelta(days=30)
        else:  # all_time
            start_date = None

        # Build query
        query = select(
            PointTransaction.user_id,
            func.sum(PointTransaction.points).label('total_points')
        ).where(PointTransaction.points > 0)

        if start_date:
            query = query.where(PointTransaction.created_at >= start_date)

        # Filter by scope
        if scope == "store" and scope_id:
            query = query.join(User, PointTransaction.user_id == User.id)
            query = query.where(User.store_id == scope_id)

        query = query.group_by(PointTransaction.user_id)
        query = query.order_by(func.sum(PointTransaction.points).desc())
        query = query.limit(limit)

        result = await self.session.execute(query)
        rows = result.all()

        # Batch fetch all users and user_points to avoid N+1
        user_ids = [row.user_id for row in rows]

        # Batch fetch users
        users_map = {}
        if user_ids:
            users_result = await self.session.execute(
                select(User).where(User.id.in_(user_ids))
            )
            for user in users_result.scalars().all():
                users_map[user.id] = user

        # Batch fetch user points
        user_points_map = {}
        if user_ids:
            points_result = await self.session.execute(
                select(UserPoints).where(UserPoints.user_id.in_(user_ids))
            )
            for up in points_result.scalars().all():
                user_points_map[up.user_id] = up

        # Batch fetch stores for store names
        store_ids = {u.store_id for u in users_map.values() if u.store_id}
        stores_map = {}
        if store_ids:
            from app.models.store import Store
            stores_result = await self.session.execute(
                select(Store).where(Store.id.in_(store_ids))
            )
            for store in stores_result.scalars().all():
                stores_map[store.id] = store.name_ru

        entries = []
        for rank, row in enumerate(rows, 1):
            user = users_map.get(row.user_id)
            user_points = user_points_map.get(row.user_id)

            entries.append({
                'rank': rank,
                'user_id': row.user_id,
                'user_name': user.full_name if user else 'Unknown',
                'avatar_url': None,
                'store_id': user.store_id if user else None,
                'store_name': stores_map.get(user.store_id) if user and user.store_id else None,
                'points': row.total_points,
                'level': user_points.current_level if user_points else 1,
                'achievements_count': user_points.achievements_count if user_points else 0
            })

        return entries

    async def _cache_leaderboard(
        self,
        period: str,
        scope: str,
        scope_id: Optional[int],
        entries: List[dict]
    ):
        """Cache leaderboard data."""
        from sqlalchemy import delete

        # Delete existing cache
        await self.session.execute(
            delete(LeaderboardCache).where(
                LeaderboardCache.period == period,
                LeaderboardCache.scope_type == scope,
                LeaderboardCache.scope_id == scope_id
            )
        )

        # Calculate validity
        if period == "daily":
            valid_for = timedelta(minutes=15)
        elif period == "weekly":
            valid_for = timedelta(hours=1)
        else:
            valid_for = timedelta(hours=6)

        cache = LeaderboardCache(
            period=period,
            scope_type=scope,
            scope_id=scope_id,
            data_json=json.dumps({'entries': entries}, default=str),
            valid_until=utc_now() + valid_for
        )
        self.session.add(cache)
        await self.session.commit()

    # ============ Profile Methods ============

    async def get_gamification_profile(self, user_id: int) -> dict:
        """Get user's complete gamification profile."""
        # Get user
        user_result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = user_result.scalar_one_or_none()

        # Get points
        user_points = await self.get_user_points(user_id)

        # Get current level info
        current_level = await self.get_level_by_points(user_points.total_earned)
        next_level = None
        points_to_next = 0
        level_progress = 0.0

        if current_level:
            next_level_result = await self.session.execute(
                select(Level).where(Level.level_number == current_level.level_number + 1)
            )
            next_level = next_level_result.scalar_one_or_none()
            if next_level:
                points_to_next = next_level.min_points - user_points.total_earned

            # Recalculate level progress
            level_range = current_level.max_points - current_level.min_points
            if level_range > 0:
                points_in_level = user_points.total_earned - current_level.min_points
                level_progress = min(100.0, max(0.0, points_in_level / level_range * 100))

        # Get recent achievements
        achievements = await self.get_user_achievements(user_id, include_incomplete=False)
        recent = sorted(
            [a for a in achievements if a['is_completed']],
            key=lambda x: x['completed_at'] or datetime.min,
            reverse=True
        )[:5]

        # Get streak
        streak_result = await self.session.execute(
            select(UserStreak).where(UserStreak.user_id == user_id)
        )
        streak = streak_result.scalar_one_or_none()
        current_streak = streak.current_streak if streak else 0

        # Get total achievements
        total_achievements = await self.session.execute(
            select(func.count(Achievement.id)).where(Achievement.is_active == True)
        )
        total_ach_count = total_achievements.scalar() or 0

        # Calculate global rank (users with more points + 1)
        global_rank_result = await self.session.execute(
            select(func.count(UserPoints.user_id) + 1).where(
                UserPoints.total_earned > user_points.total_earned
            )
        )
        global_rank = global_rank_result.scalar() or 1

        # Calculate store rank (if user has store)
        store_rank = None
        if user and user.store_id:
            store_rank_result = await self.session.execute(
                select(func.count(UserPoints.user_id) + 1)
                .select_from(UserPoints)
                .join(User, UserPoints.user_id == User.id)
                .where(
                    User.store_id == user.store_id,
                    UserPoints.total_earned > user_points.total_earned
                )
            )
            store_rank = store_rank_result.scalar() or 1

        return {
            'user_id': user_id,
            'user_name': user.full_name if user else 'Unknown',
            'current_balance': user_points.current_balance,
            'total_earned': user_points.total_earned,
            'total_spent': user_points.total_spent,
            'current_level': user_points.current_level,
            'level_name': current_level.name_ru if current_level else f"Уровень {user_points.current_level}",
            'level_name_tj': current_level.name_tj if current_level else None,
            'level_icon': current_level.icon if current_level else None,
            'level_color': current_level.color if current_level else None,
            'level_progress': level_progress,
            'points_to_next_level': max(0, points_to_next),
            'next_level_min_points': next_level.min_points if next_level else None,
            'next_level_name': next_level.name_ru if next_level else None,
            'achievements_unlocked': user_points.achievements_count,
            'achievements_total': total_ach_count,
            'recent_achievements': recent,
            'courses_completed': user_points.courses_completed,
            'quizzes_passed': user_points.quizzes_passed,
            'current_streak': current_streak,
            'global_rank': global_rank,
            'store_rank': store_rank
        }

    # ============ Admin CRUD Methods ============

    async def get_level_by_id(self, level_id: int) -> Optional[Level]:
        """Get level by ID."""
        result = await self.session.execute(
            select(Level).where(Level.id == level_id)
        )
        return result.scalar_one_or_none()

    async def update_level(self, level_id: int, **kwargs) -> Optional[Level]:
        """Update level."""
        result = await self.session.execute(
            select(Level).where(Level.id == level_id)
        )
        level = result.scalar_one_or_none()
        if not level:
            return None

        for key, value in kwargs.items():
            if hasattr(level, key) and value is not None:
                setattr(level, key, value)

        level.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(level)
        return level

    async def delete_level(self, level_id: int) -> bool:
        """Delete level."""
        result = await self.session.execute(
            select(Level).where(Level.id == level_id)
        )
        level = result.scalar_one_or_none()
        if not level:
            return False

        await self.session.delete(level)
        await self.session.commit()
        return True

    async def get_achievement_by_id(self, achievement_id: int) -> Optional[Achievement]:
        """Get achievement by ID."""
        result = await self.session.execute(
            select(Achievement).where(Achievement.id == achievement_id)
        )
        return result.scalar_one_or_none()

    async def update_achievement(self, achievement_id: int, **kwargs) -> Optional[Achievement]:
        """Update achievement."""
        result = await self.session.execute(
            select(Achievement).where(Achievement.id == achievement_id)
        )
        achievement = result.scalar_one_or_none()
        if not achievement:
            return None

        for key, value in kwargs.items():
            if key == 'requirements' and value is not None:
                achievement.requirements_json = json.dumps(value)
            elif hasattr(achievement, key) and value is not None:
                setattr(achievement, key, value)

        achievement.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(achievement)
        return achievement

    async def delete_achievement(self, achievement_id: int) -> bool:
        """Delete achievement (soft delete by deactivating)."""
        result = await self.session.execute(
            select(Achievement).where(Achievement.id == achievement_id)
        )
        achievement = result.scalar_one_or_none()
        if not achievement:
            return False

        achievement.is_active = False
        achievement.updated_at = utc_now()
        await self.session.commit()
        return True

    async def grant_achievement(
        self,
        user_id: int,
        achievement_id: int,
        granted_by: int
    ) -> bool:
        """Manually grant achievement to user."""
        # Get achievement
        result = await self.session.execute(
            select(Achievement).where(Achievement.id == achievement_id)
        )
        achievement = result.scalar_one_or_none()
        if not achievement:
            return False

        # Check if already has achievement
        existing = await self.session.execute(
            select(UserAchievement).where(
                UserAchievement.user_id == user_id,
                UserAchievement.achievement_id == achievement_id,
                UserAchievement.is_completed == True
            )
        )
        if existing.scalar_one_or_none():
            return False  # Already has it

        # Parse requirements for target
        requirements = json.loads(achievement.requirements_json)
        target = requirements.get('value', 1)

        # Create or update user achievement
        result = await self.session.execute(
            select(UserAchievement).where(
                UserAchievement.user_id == user_id,
                UserAchievement.achievement_id == achievement_id
            )
        )
        user_ach = result.scalar_one_or_none()

        if user_ach:
            user_ach.progress = target
            user_ach.progress_percent = 100
            user_ach.is_completed = True
            user_ach.completed_at = utc_now()
        else:
            user_ach = UserAchievement(
                user_id=user_id,
                achievement_id=achievement_id,
                target=target,
                progress=target,
                progress_percent=100,
                is_completed=True,
                completed_at=utc_now()
            )
            self.session.add(user_ach)

        # Award points
        if achievement.points_reward > 0:
            await self.award_points(
                user_id=user_id,
                transaction_type=PointTransactionType.ACHIEVEMENT_UNLOCKED,
                points=achievement.points_reward,
                description_ru=f"Достижение (вручено): {achievement.name_ru}",
                reference_type="achievement",
                reference_id=achievement_id,
                created_by=granted_by
            )

        # Update user achievements count
        user_points = await self.get_user_points(user_id)
        user_points.achievements_count += 1

        await self.session.commit()
        return True

    async def get_reward_by_id(self, reward_id: int) -> Optional[Reward]:
        """Get reward by ID."""
        result = await self.session.execute(
            select(Reward).where(Reward.id == reward_id)
        )
        return result.scalar_one_or_none()

    async def update_reward(self, reward_id: int, **kwargs) -> Optional[Reward]:
        """Update reward."""
        result = await self.session.execute(
            select(Reward).where(Reward.id == reward_id)
        )
        reward = result.scalar_one_or_none()
        if not reward:
            return None

        for key, value in kwargs.items():
            if hasattr(reward, key) and value is not None:
                setattr(reward, key, value)

        reward.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(reward)
        return reward

    async def delete_reward(self, reward_id: int) -> bool:
        """Delete reward (soft delete)."""
        result = await self.session.execute(
            select(Reward).where(Reward.id == reward_id)
        )
        reward = result.scalar_one_or_none()
        if not reward:
            return False

        reward.is_active = False
        reward.updated_at = utc_now()
        await self.session.commit()
        return True

    async def get_all_redemptions(
        self,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Tuple[List[dict], int]:
        """Get all reward redemptions (admin)."""
        query = select(RewardRedemption, Reward, User).join(
            Reward, RewardRedemption.reward_id == Reward.id
        ).join(
            User, RewardRedemption.user_id == User.id
        )

        if status:
            query = query.where(RewardRedemption.status == status)

        # Count total
        count_query = select(func.count(RewardRedemption.id))
        if status:
            count_query = count_query.where(RewardRedemption.status == status)
        total_result = await self.session.execute(count_query)
        total = total_result.scalar() or 0

        query = query.order_by(RewardRedemption.created_at.desc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        rows = result.all()

        redemptions = [{
            'id': redemption.id,
            'reward_id': redemption.reward_id,
            'reward_name': reward.name_ru,
            'user_id': redemption.user_id,
            'user_name': user.full_name,
            'points_spent': redemption.points_spent,
            'status': redemption.status,
            'status_note': redemption.status_note,
            'created_at': redemption.created_at,
            'fulfilled_at': redemption.fulfilled_at
        } for redemption, reward, user in rows]

        return redemptions, total

    async def get_stats(self) -> dict:
        """Get gamification system statistics."""
        # Total points distributed
        total_points_result = await self.session.execute(
            select(func.sum(PointTransaction.points)).where(
                PointTransaction.points > 0
            )
        )
        total_points = total_points_result.scalar() or 0

        # Total users with points
        users_with_points_result = await self.session.execute(
            select(func.count(UserPoints.user_id))
        )
        users_with_points = users_with_points_result.scalar() or 0

        # Achievements stats
        total_achievements_result = await self.session.execute(
            select(func.count(Achievement.id)).where(Achievement.is_active == True)
        )
        total_achievements = total_achievements_result.scalar() or 0

        achievements_unlocked_result = await self.session.execute(
            select(func.count(UserAchievement.id)).where(
                UserAchievement.is_completed == True
            )
        )
        achievements_unlocked = achievements_unlocked_result.scalar() or 0

        # Rewards stats
        total_rewards_result = await self.session.execute(
            select(func.count(Reward.id)).where(Reward.is_active == True)
        )
        total_rewards = total_rewards_result.scalar() or 0

        total_redemptions_result = await self.session.execute(
            select(func.count(RewardRedemption.id))
        )
        total_redemptions = total_redemptions_result.scalar() or 0

        pending_redemptions_result = await self.session.execute(
            select(func.count(RewardRedemption.id)).where(
                RewardRedemption.status == "pending"
            )
        )
        pending_redemptions = pending_redemptions_result.scalar() or 0

        # Top level distribution
        level_dist_result = await self.session.execute(
            select(
                UserPoints.current_level,
                func.count(UserPoints.user_id)
            ).group_by(UserPoints.current_level).order_by(UserPoints.current_level)
        )
        level_distribution = {row[0]: row[1] for row in level_dist_result.all()}

        return {
            'total_points_distributed': total_points,
            'users_with_points': users_with_points,
            'total_achievements': total_achievements,
            'achievements_unlocked': achievements_unlocked,
            'total_rewards': total_rewards,
            'total_redemptions': total_redemptions,
            'pending_redemptions': pending_redemptions,
            'level_distribution': level_distribution
        }

    async def bulk_award_points(
        self,
        user_ids: List[int],
        points: int,
        description_ru: str,
        description_tj: Optional[str] = None,
        created_by: int = None
    ) -> int:
        """Bulk award points to multiple users."""
        count = 0
        for user_id in user_ids:
            try:
                await self.award_points(
                    user_id=user_id,
                    transaction_type=PointTransactionType.BONUS,
                    points=points,
                    description_ru=description_ru,
                    description_tj=description_tj,
                    created_by=created_by
                )
                count += 1
            except Exception as e:
                logger.error(f"Failed to award points to user {user_id}: {e}")
                continue

        return count
