"""
Gamification models - points, achievements, levels, leaderboards.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from sqlalchemy import Column, String
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class PointTransactionType(str, Enum):
    """Types of point transactions."""
    # Earning
    COURSE_COMPLETED = "course_completed"
    MODULE_COMPLETED = "module_completed"
    QUIZ_PASSED = "quiz_passed"
    QUIZ_PERFECT = "quiz_perfect"
    DAILY_CHALLENGE = "daily_challenge"
    DAILY_CHALLENGE_PERFECT = "daily_challenge_perfect"
    STREAK_BONUS = "streak_bonus"
    FIRST_IN_STORE = "first_in_store"
    ACHIEVEMENT_UNLOCKED = "achievement_unlocked"
    MICRO_LESSON = "micro_lesson"
    FLASHCARD_SESSION = "flashcard_session"
    REFERRAL = "referral"
    BONUS = "bonus"  # Manual bonus from admin

    # Spending
    REWARD_REDEEMED = "reward_redeemed"

    # Adjustments
    ADMIN_ADJUSTMENT = "admin_adjustment"
    EXPIRATION = "expiration"


class AchievementCategory(str, Enum):
    """Achievement categories."""
    LEARNING = "learning"       # Course/module completion
    QUIZZES = "quizzes"        # Quiz performance
    STREAK = "streak"          # Daily activity streaks
    SOCIAL = "social"          # Comments, reactions
    MILESTONES = "milestones"  # Time-based milestones
    SPECIAL = "special"        # Special achievements


class AchievementRarity(str, Enum):
    """Achievement rarity/difficulty."""
    COMMON = "common"
    UNCOMMON = "uncommon"
    RARE = "rare"
    EPIC = "epic"
    LEGENDARY = "legendary"


class Level(SQLModel, table=True):
    """User level definitions."""

    __tablename__ = "levels"

    id: Optional[int] = Field(default=None, primary_key=True)
    level_number: int = Field(unique=True, index=True)
    name_ru: str = Field(max_length=100)
    name_tj: str = Field(max_length=100)
    description_ru: Optional[str] = Field(default=None, max_length=255)
    description_tj: Optional[str] = Field(default=None, max_length=255)

    # Requirements
    min_points: int = Field(description="Points required to reach this level")
    max_points: int = Field(description="Points to reach next level")

    # Visual
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    badge_image_url: Optional[str] = Field(default=None, max_length=500)

    # Perks (JSON)
    perks_json: Optional[str] = Field(default=None, description="JSON array of perks")

    created_at: datetime = Field(default_factory=utc_now)

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class Achievement(SQLModel, table=True):
    """Achievement/badge definitions."""

    __tablename__ = "achievements"

    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(max_length=50, unique=True, index=True)

    # Basic info
    name_ru: str = Field(max_length=100)
    name_tj: str = Field(max_length=100)
    description_ru: str = Field(max_length=500)
    description_tj: str = Field(max_length=500)

    # Categorization
    category: str = Field(sa_column=Column(String(50), index=True, nullable=False))
    rarity: str = Field(sa_column=Column(String(20), nullable=False, server_default='common'))

    # Visual
    icon: Optional[str] = Field(default=None, max_length=50)
    badge_image_url: Optional[str] = Field(default=None, max_length=500)
    color: Optional[str] = Field(default=None, max_length=20)

    # Requirements (JSON for flexibility)
    requirements_json: str = Field(description="JSON object with achievement criteria")
    # Example: {"type": "course_count", "value": 10}
    # Example: {"type": "streak_days", "value": 7}
    # Example: {"type": "quiz_score", "value": 100, "count": 5}

    # Rewards
    points_reward: int = Field(default=0)

    # Settings
    is_hidden: bool = Field(default=False, description="Hidden until unlocked")
    is_active: bool = Field(default=True)
    sort_order: int = Field(default=0)

    created_at: datetime = Field(default_factory=utc_now)

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru

    def get_description(self, lang: str = "ru") -> str:
        if lang == "tj" and self.description_tj:
            return self.description_tj
        return self.description_ru


class UserAchievement(SQLModel, table=True):
    """User's unlocked achievements."""

    __tablename__ = "user_achievements"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    achievement_id: int = Field(foreign_key="achievements.id", index=True)

    # Progress (for progressive achievements)
    progress: int = Field(default=0, description="Current progress")
    target: int = Field(default=1, description="Target value")
    progress_percent: float = Field(default=0.0)

    # Status
    is_completed: bool = Field(default=False)
    completed_at: Optional[datetime] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class UserPoints(SQLModel, table=True):
    """User's point balance (denormalized for performance)."""

    __tablename__ = "user_points"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)

    # Balances
    total_earned: int = Field(default=0, description="Total points ever earned")
    total_spent: int = Field(default=0, description="Total points spent")
    current_balance: int = Field(default=0, description="Available points")

    # Level info (denormalized)
    current_level: int = Field(default=1)
    level_progress: float = Field(default=0.0, description="Progress to next level (0-100)")

    # Stats
    courses_completed: int = Field(default=0)
    quizzes_passed: int = Field(default=0)
    achievements_count: int = Field(default=0)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class PointTransaction(SQLModel, table=True):
    """Point transaction history."""

    __tablename__ = "point_transactions"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Transaction details
    transaction_type: PointTransactionType = Field(index=True)
    points: int = Field(description="Positive for earning, negative for spending")
    balance_after: int = Field(description="Balance after transaction")

    # Reference
    reference_type: Optional[str] = Field(default=None, max_length=50, description="course, quiz, reward, etc.")
    reference_id: Optional[int] = Field(default=None)

    # Description
    description_ru: str = Field(max_length=255)
    description_tj: Optional[str] = Field(default=None, max_length=255)

    # Metadata
    metadata_json: Optional[str] = Field(default=None, description="Additional data")

    # Audit
    created_by: Optional[int] = Field(default=None, foreign_key="users.id", description="For admin adjustments")
    created_at: datetime = Field(default_factory=utc_now, index=True)


class Reward(SQLModel, table=True):
    """Rewards available in the gift shop."""

    __tablename__ = "rewards"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)

    # Media
    image_url: Optional[str] = Field(default=None, max_length=500)

    # Pricing
    points_cost: int = Field(description="Points required to redeem")

    # Inventory
    quantity_available: Optional[int] = Field(default=None, description="None = unlimited")
    quantity_redeemed: int = Field(default=0)

    # Restrictions
    min_level: int = Field(default=1, description="Minimum level to redeem")
    max_per_user: Optional[int] = Field(default=None, description="Max redemptions per user")

    # Categorization
    category: Optional[str] = Field(default=None, max_length=100)

    # Status
    is_active: bool = Field(default=True)
    available_from: Optional[datetime] = Field(default=None)
    available_until: Optional[datetime] = Field(default=None)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class RewardRedemption(SQLModel, table=True):
    """Reward redemption history."""

    __tablename__ = "reward_redemptions"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    reward_id: int = Field(foreign_key="rewards.id", index=True)

    # Transaction
    points_spent: int
    transaction_id: int = Field(foreign_key="point_transactions.id")

    # Status
    status: str = Field(default="pending", max_length=20, description="pending, approved, fulfilled, rejected")
    status_note: Optional[str] = Field(default=None, max_length=500)

    # Fulfillment
    fulfilled_by: Optional[int] = Field(default=None, foreign_key="users.id")
    fulfilled_at: Optional[datetime] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class LeaderboardCache(SQLModel, table=True):
    """Cached leaderboard data for performance."""

    __tablename__ = "leaderboard_cache"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Scope
    period: str = Field(max_length=20, description="daily, weekly, monthly, all_time")
    scope_type: str = Field(max_length=20, description="global, store")
    scope_id: Optional[int] = Field(default=None, description="store_id if scope_type=store")

    # Data
    data_json: str = Field(description="JSON array of leaderboard entries")

    # Validity
    computed_at: datetime = Field(default_factory=utc_now)
    valid_until: datetime

    class Config:
        # Composite unique on period + scope_type + scope_id
        pass
