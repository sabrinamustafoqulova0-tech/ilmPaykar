"""
Gamification schemas.
"""

from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List
from app.models.gamification import (
    PointTransactionType, AchievementCategory, AchievementRarity
)


# ============ Level Schemas ============

class LevelRead(BaseModel):
    id: int
    level_number: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    min_points: int
    max_points: int
    icon: Optional[str] = None
    color: Optional[str] = None
    badge_image_url: Optional[str] = None

    class Config:
        from_attributes = True


class LevelCreate(BaseModel):
    level_number: int
    name_ru: str = Field(max_length=100)
    name_tj: str = Field(max_length=100)
    description_ru: Optional[str] = Field(default=None, max_length=255)
    description_tj: Optional[str] = Field(default=None, max_length=255)
    min_points: int
    max_points: int
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    badge_image_url: Optional[str] = Field(default=None, max_length=500)


# ============ Achievement Schemas ============

class AchievementRequirements(BaseModel):
    """Achievement unlock requirements."""
    type: str = Field(description="course_count, quiz_score, streak_days, etc.")
    value: int = Field(description="Target value")
    count: Optional[int] = Field(default=None, description="Number of times needed")


class AchievementBase(BaseModel):
    code: str = Field(max_length=50)
    name_ru: str = Field(max_length=100)
    name_tj: str = Field(max_length=100)
    description_ru: str = Field(max_length=500)
    description_tj: str = Field(max_length=500)
    category: AchievementCategory
    rarity: AchievementRarity = AchievementRarity.COMMON
    icon: Optional[str] = Field(default=None, max_length=50)
    badge_image_url: Optional[str] = Field(default=None, max_length=500)
    color: Optional[str] = Field(default=None, max_length=20)
    points_reward: int = Field(default=0)
    is_hidden: bool = False


class AchievementCreate(AchievementBase):
    requirements: AchievementRequirements


class AchievementRead(AchievementBase):
    id: int
    is_active: bool
    sort_order: int
    created_at: datetime

    class Config:
        from_attributes = True


class UserAchievementRead(BaseModel):
    """User's achievement with progress."""
    id: int
    achievement_id: int
    achievement: AchievementRead
    progress: int
    target: int
    progress_percent: float
    is_completed: bool
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AchievementProgress(BaseModel):
    """Achievement progress update."""
    achievement_code: str
    progress: int
    target: int
    progress_percent: float
    is_completed: bool
    is_new_completion: bool = False
    points_earned: int = 0


# ============ Points Schemas ============

class UserPointsRead(BaseModel):
    """User's point summary."""
    user_id: int
    total_earned: int
    total_spent: int
    current_balance: int
    current_level: int
    level_name: Optional[str] = None
    level_progress: float
    points_to_next_level: int
    next_level_name: Optional[str] = None
    courses_completed: int
    quizzes_passed: int
    achievements_count: int

    class Config:
        from_attributes = True


class PointTransactionRead(BaseModel):
    """Point transaction record."""
    id: int
    transaction_type: PointTransactionType
    points: int
    balance_after: int
    reference_type: Optional[str] = None
    reference_id: Optional[int] = None
    description_ru: str
    description_tj: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class PointsAward(BaseModel):
    """Award points to user (admin)."""
    user_id: int
    points: int = Field(gt=0)
    description_ru: str = Field(max_length=255)
    description_tj: Optional[str] = Field(default=None, max_length=255)


class PointsAdjust(BaseModel):
    """Adjust user points (admin)."""
    user_id: int
    points: int = Field(description="Can be positive or negative")
    reason: str = Field(max_length=255)


# ============ Reward Schemas ============

class RewardBase(BaseModel):
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    image_url: Optional[str] = Field(default=None, max_length=500)
    points_cost: int = Field(gt=0)
    category: Optional[str] = Field(default=None, max_length=100)
    min_level: int = Field(default=1, ge=1)
    max_per_user: Optional[int] = Field(default=None, ge=1)


class RewardCreate(RewardBase):
    quantity_available: Optional[int] = Field(default=None, ge=0)
    available_from: Optional[datetime] = None
    available_until: Optional[datetime] = None


class RewardUpdate(BaseModel):
    name_ru: Optional[str] = Field(default=None, max_length=255)
    name_tj: Optional[str] = Field(default=None, max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    image_url: Optional[str] = Field(default=None, max_length=500)
    points_cost: Optional[int] = Field(default=None, gt=0)
    category: Optional[str] = Field(default=None, max_length=100)
    min_level: Optional[int] = Field(default=None, ge=1)
    quantity_available: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


class RewardRead(RewardBase):
    id: int
    quantity_available: Optional[int] = None
    quantity_redeemed: int
    quantity_remaining: Optional[int] = None
    is_active: bool
    can_redeem: bool = True
    reason_cannot_redeem: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class RewardRedemptionCreate(BaseModel):
    reward_id: int


class RewardRedemptionRead(BaseModel):
    id: int
    reward_id: int
    reward_name: str
    points_spent: int
    status: str
    status_note: Optional[str] = None
    created_at: datetime
    fulfilled_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class RewardRedemptionUpdate(BaseModel):
    """Update redemption status (admin)."""
    status: str = Field(pattern="^(approved|fulfilled|rejected)$")
    status_note: Optional[str] = Field(default=None, max_length=500)


# ============ Leaderboard Schemas ============

class LeaderboardEntry(BaseModel):
    rank: int
    user_id: int
    user_name: str
    avatar_url: Optional[str] = None
    store_id: Optional[int] = None
    store_name: Optional[str] = None
    points: int
    level: int
    achievements_count: int


class LeaderboardResponse(BaseModel):
    period: str  # daily, weekly, monthly, all_time
    scope: str   # global, store
    scope_id: Optional[int] = None
    entries: List[LeaderboardEntry]
    my_rank: Optional[int] = None
    my_entry: Optional[LeaderboardEntry] = None
    total_participants: int
    computed_at: datetime


# ============ Profile/Dashboard Schemas ============

class GamificationProfile(BaseModel):
    """User's full gamification profile."""
    user_id: int
    user_name: str

    # Points
    current_balance: int
    total_earned: int
    total_spent: int

    # Level
    current_level: int
    level_name: str
    level_name_tj: Optional[str] = None
    level_icon: Optional[str] = None
    level_color: Optional[str] = None
    level_progress: float
    points_to_next_level: int
    next_level_min_points: Optional[int] = None
    next_level_name: Optional[str] = None

    # Achievements
    achievements_unlocked: int
    achievements_total: int
    recent_achievements: List[UserAchievementRead] = []

    # Stats
    courses_completed: int
    quizzes_passed: int
    current_streak: int

    # Rank
    global_rank: Optional[int] = None
    store_rank: Optional[int] = None


class GamificationStats(BaseModel):
    """Overall gamification statistics (admin)."""
    total_points_awarded: int
    total_points_spent: int
    total_achievements_unlocked: int
    total_rewards_redeemed: int
    active_users_this_week: int
    top_achievers: List[LeaderboardEntry]
    popular_rewards: List[dict]
    achievement_completion_rates: List[dict]
