"""
Gamification endpoints - points, achievements, levels, rewards.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Any, Optional

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.gamification import AchievementCategory, PointTransactionType
from app.schemas.gamification import (
    LevelRead, LevelCreate,
    AchievementRead, AchievementCreate, UserAchievementRead,
    UserPointsRead, PointTransactionRead, PointsAward, PointsAdjust,
    RewardRead, RewardCreate, RewardUpdate,
    RewardRedemptionCreate, RewardRedemptionRead, RewardRedemptionUpdate,
    LeaderboardResponse, GamificationProfile,
)
from app.schemas.common import PaginatedResponse, MessageResponse

router = APIRouter()


def get_gamification_service(session: AsyncSession = Depends(get_session)) -> Any:
    from app.services.gamification_service import GamificationService

    return GamificationService(session)


# ============ Level Endpoints ============

@router.get("/levels", response_model=list[LevelRead])
async def list_levels(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get all levels."""
    levels = await gamification_service.get_levels()
    return [LevelRead.model_validate(l) for l in levels]


@router.post("/levels", response_model=LevelRead, status_code=status.HTTP_201_CREATED)
async def create_level(
    data: LevelCreate,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Create a level (admin only)."""
    level = await gamification_service.create_level(**data.model_dump())
    return LevelRead.model_validate(level)


@router.get("/levels/{level_id}", response_model=LevelRead)
async def get_level(
    level_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Get level by ID (admin only)."""
    level = await gamification_service.get_level_by_id(level_id)
    if not level:
        raise HTTPException(status_code=404, detail="Уровень не найден")
    return LevelRead.model_validate(level)


@router.patch("/levels/{level_id}", response_model=LevelRead)
async def update_level(
    level_id: int,
    data: LevelCreate,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Update level (admin only)."""
    level = await gamification_service.update_level(level_id, **data.model_dump())
    if not level:
        raise HTTPException(status_code=404, detail="Уровень не найден")
    return LevelRead.model_validate(level)


@router.delete("/levels/{level_id}", response_model=MessageResponse)
async def delete_level(
    level_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Delete level (admin only)."""
    success = await gamification_service.delete_level(level_id)
    if not success:
        raise HTTPException(status_code=404, detail="Уровень не найден")
    return MessageResponse(success=True, message="Уровень удалён")


# ============ Points Endpoints ============

@router.get("/points/me", response_model=UserPointsRead)
async def get_my_points(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's points."""
    user_points = await gamification_service.get_user_points(current_user.id)

    # Get level info
    levels = await gamification_service.get_levels()
    current_level = next((l for l in levels if l.level_number == user_points.current_level), None)
    next_level = next((l for l in levels if l.level_number == user_points.current_level + 1), None)

    points_to_next = 0
    if next_level:
        points_to_next = max(0, next_level.min_points - user_points.total_earned)

    return UserPointsRead(
        user_id=user_points.user_id,
        total_earned=user_points.total_earned,
        total_spent=user_points.total_spent,
        current_balance=user_points.current_balance,
        current_level=user_points.current_level,
        level_name=current_level.name_ru if current_level else None,
        level_progress=user_points.level_progress,
        points_to_next_level=points_to_next,
        next_level_name=next_level.name_ru if next_level else None,
        courses_completed=user_points.courses_completed,
        quizzes_passed=user_points.quizzes_passed,
        achievements_count=user_points.achievements_count
    )


@router.get("/points/transactions", response_model=list[PointTransactionRead])
async def get_my_transactions(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get current user's point transactions."""
    transactions = await gamification_service.get_transactions(
        user_id=current_user.id,
        limit=limit,
        offset=offset
    )
    return [PointTransactionRead.model_validate(t) for t in transactions]


@router.post("/points/award", response_model=PointTransactionRead)
async def award_points(
    data: PointsAward,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Award bonus points to user (admin)."""
    transaction = await gamification_service.award_points(
        user_id=data.user_id,
        transaction_type=PointTransactionType.BONUS,
        points=data.points,
        description_ru=data.description_ru,
        description_tj=data.description_tj,
        created_by=current_user.id
    )
    return PointTransactionRead.model_validate(transaction)


@router.post("/points/adjust", response_model=PointTransactionRead)
async def adjust_points(
    data: PointsAdjust,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Adjust user points (admin only)."""
    transaction = await gamification_service.adjust_points(
        user_id=data.user_id,
        points=data.points,
        reason=data.reason,
        adjusted_by=current_user.id
    )
    return PointTransactionRead.model_validate(transaction)


# ============ Achievement Endpoints ============

@router.get("/achievements", response_model=list[AchievementRead])
async def list_achievements(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
    category: Optional[AchievementCategory] = None,
):
    """Get all achievements."""
    achievements = await gamification_service.get_achievements(category=category)
    return [AchievementRead.model_validate(a) for a in achievements]


@router.get("/achievements/me", response_model=list[UserAchievementRead])
async def get_my_achievements(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
    completed_only: bool = Query(False),
):
    """Get current user's achievements with progress."""
    achievements = await gamification_service.get_user_achievements(
        user_id=current_user.id,
        include_incomplete=not completed_only
    )

    result = []
    for ach in achievements:
        result.append(UserAchievementRead(
            id=ach['id'] or 0,
            achievement_id=ach['achievement_id'],
            achievement=AchievementRead.model_validate(ach['achievement']),
            progress=ach['progress'],
            target=ach['target'],
            progress_percent=ach['progress_percent'],
            is_completed=ach['is_completed'],
            completed_at=ach['completed_at']
        ))

    return result


@router.post("/achievements", response_model=AchievementRead, status_code=status.HTTP_201_CREATED)
async def create_achievement(
    data: AchievementCreate,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Create an achievement (admin only)."""
    achievement = await gamification_service.create_achievement(
        code=data.code,
        name_ru=data.name_ru,
        name_tj=data.name_tj,
        description_ru=data.description_ru,
        description_tj=data.description_tj,
        category=data.category,
        requirements=data.requirements.model_dump(),
        rarity=data.rarity,
        icon=data.icon,
        badge_image_url=data.badge_image_url,
        color=data.color,
        points_reward=data.points_reward,
        is_hidden=data.is_hidden
    )
    return AchievementRead.model_validate(achievement)


@router.get("/achievements/{achievement_id}", response_model=AchievementRead)
async def get_achievement(
    achievement_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Get achievement by ID (admin only)."""
    achievement = await gamification_service.get_achievement_by_id(achievement_id)
    if not achievement:
        raise HTTPException(status_code=404, detail="Достижение не найдено")
    return AchievementRead.model_validate(achievement)


@router.patch("/achievements/{achievement_id}", response_model=AchievementRead)
async def update_achievement(
    achievement_id: int,
    data: AchievementCreate,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Update achievement (admin only)."""
    achievement = await gamification_service.update_achievement(
        achievement_id,
        code=data.code,
        name_ru=data.name_ru,
        name_tj=data.name_tj,
        description_ru=data.description_ru,
        description_tj=data.description_tj,
        category=data.category,
        requirements=data.requirements.model_dump() if data.requirements else None,
        rarity=data.rarity,
        icon=data.icon,
        badge_image_url=data.badge_image_url,
        color=data.color,
        points_reward=data.points_reward,
        is_hidden=data.is_hidden
    )
    if not achievement:
        raise HTTPException(status_code=404, detail="Достижение не найдено")
    return AchievementRead.model_validate(achievement)


@router.delete("/achievements/{achievement_id}", response_model=MessageResponse)
async def delete_achievement(
    achievement_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Delete achievement (admin only)."""
    success = await gamification_service.delete_achievement(achievement_id)
    if not success:
        raise HTTPException(status_code=404, detail="Достижение не найдено")
    return MessageResponse(success=True, message="Достижение удалено")


@router.post("/achievements/{achievement_id}/grant", response_model=MessageResponse)
async def grant_achievement(
    achievement_id: int,
    user_id: int = Query(..., description="ID пользователя"),
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Manually grant achievement to user (admin only)."""
    success = await gamification_service.grant_achievement(
        user_id=user_id,
        achievement_id=achievement_id,
        granted_by=current_user.id
    )
    if not success:
        raise HTTPException(status_code=400, detail="Не удалось выдать достижение")
    return MessageResponse(success=True, message="Достижение выдано пользователю")


# ============ Reward Endpoints ============

@router.get("/rewards", response_model=list[RewardRead])
async def list_rewards(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
    category: Optional[str] = None,
):
    """Get available rewards."""
    rewards = await gamification_service.get_rewards(
        user_id=current_user.id,
        category=category
    )
    return [RewardRead(**r) for r in rewards]


@router.post("/rewards", response_model=RewardRead, status_code=status.HTTP_201_CREATED)
async def create_reward(
    data: RewardCreate,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create a reward (admin)."""
    reward = await gamification_service.create_reward(
        created_by=current_user.id,
        **data.model_dump()
    )
    return RewardRead(
        **reward.__dict__,
        quantity_remaining=reward.quantity_available,
        can_redeem=True
    )


@router.get("/rewards/redemptions", response_model=list[RewardRedemptionRead])
async def get_my_redemptions(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
    status_filter: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get current user's reward redemptions."""
    redemptions = await gamification_service.get_user_redemptions(
        user_id=current_user.id,
        status=status_filter,
        limit=limit,
        offset=offset
    )
    return [RewardRedemptionRead(**r) for r in redemptions]


@router.patch("/rewards/redemptions/{redemption_id}", response_model=MessageResponse)
async def update_redemption(
    redemption_id: int,
    data: RewardRedemptionUpdate,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Update redemption status (admin)."""
    redemption = await gamification_service.update_redemption_status(
        redemption_id=redemption_id,
        status=data.status,
        status_note=data.status_note,
        updated_by=current_user.id
    )

    if not redemption:
        raise HTTPException(status_code=404, detail="Запрос не найден")

    return MessageResponse(success=True, message=f"Статус обновлён: {data.status}")


@router.get("/rewards/{reward_id}", response_model=RewardRead)
async def get_reward(
    reward_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get reward by ID (admin)."""
    reward = await gamification_service.get_reward_by_id(reward_id)
    if not reward:
        raise HTTPException(status_code=404, detail="Награда не найдена")
    return RewardRead(
        **reward.__dict__,
        quantity_remaining=reward.quantity_available,
        can_redeem=True
    )


@router.patch("/rewards/{reward_id}", response_model=RewardRead)
async def update_reward(
    reward_id: int,
    data: RewardUpdate,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Update reward (admin)."""
    update_data = data.model_dump(exclude_unset=True)
    reward = await gamification_service.update_reward(reward_id, **update_data)
    if not reward:
        raise HTTPException(status_code=404, detail="Награда не найдена")
    return RewardRead(
        **reward.__dict__,
        quantity_remaining=reward.quantity_available,
        can_redeem=True
    )


@router.delete("/rewards/{reward_id}", response_model=MessageResponse)
async def delete_reward(
    reward_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Delete reward (admin only)."""
    success = await gamification_service.delete_reward(reward_id)
    if not success:
        raise HTTPException(status_code=404, detail="Награда не найдена")
    return MessageResponse(success=True, message="Награда удалена")


@router.post("/rewards/{reward_id}/redeem", response_model=RewardRedemptionRead)
async def redeem_reward(
    reward_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Redeem a reward."""
    success, redemption, message = await gamification_service.redeem_reward(
        user_id=current_user.id,
        reward_id=reward_id
    )

    if not success:
        raise HTTPException(status_code=400, detail=message)

    # Get reward name
    rewards = await gamification_service.get_rewards(user_id=current_user.id)
    reward_name = next((r['name_ru'] for r in rewards if r['id'] == reward_id), 'Unknown')

    return RewardRedemptionRead(
        id=redemption.id,
        reward_id=redemption.reward_id,
        reward_name=reward_name,
        points_spent=redemption.points_spent,
        status=redemption.status,
        created_at=redemption.created_at
    )


# ============ Leaderboard Endpoints ============

@router.get("/leaderboard", response_model=LeaderboardResponse)
async def get_leaderboard(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
    period: str = Query("weekly", pattern="^(daily|weekly|monthly|all_time)$"),
    scope: str = Query("global", pattern="^(global|store)$"),
    limit: int = Query(50, ge=1, le=100),
):
    """Get leaderboard."""
    scope_id = current_user.store_id if scope == "store" else None

    leaderboard = await gamification_service.get_leaderboard(
        period=period,
        scope=scope,
        scope_id=scope_id,
        limit=limit,
        current_user_id=current_user.id
    )

    return LeaderboardResponse(**leaderboard)


# ============ Profile Endpoints ============

@router.get("/profile/me", response_model=GamificationProfile)
async def get_my_profile(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's gamification profile."""
    profile = await gamification_service.get_gamification_profile(current_user.id)
    return GamificationProfile(**profile)


@router.get("/profile/{user_id}", response_model=GamificationProfile)
async def get_user_profile(
    user_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get another user's gamification profile (public info)."""
    profile = await gamification_service.get_gamification_profile(user_id)
    return GamificationProfile(**profile)


# ============ Admin Endpoints ============

@router.get("/admin/points/{user_id}", response_model=UserPointsRead)
async def get_user_points_admin(
    user_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get user's points (admin only)."""
    user_points = await gamification_service.get_user_points(user_id)
    if not user_points:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    levels = await gamification_service.get_levels()
    current_level = next((l for l in levels if l.level_number == user_points.current_level), None)
    next_level = next((l for l in levels if l.level_number == user_points.current_level + 1), None)

    points_to_next = 0
    if next_level:
        points_to_next = max(0, next_level.min_points - user_points.total_earned)

    return UserPointsRead(
        user_id=user_points.user_id,
        total_earned=user_points.total_earned,
        total_spent=user_points.total_spent,
        current_balance=user_points.current_balance,
        current_level=user_points.current_level,
        level_name=current_level.name_ru if current_level else None,
        level_progress=user_points.level_progress,
        points_to_next_level=points_to_next,
        next_level_name=next_level.name_ru if next_level else None,
        courses_completed=user_points.courses_completed,
        quizzes_passed=user_points.quizzes_passed,
        achievements_count=user_points.achievements_count
    )


@router.get("/admin/transactions/{user_id}", response_model=list[PointTransactionRead])
async def get_user_transactions_admin(
    user_id: int,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get user's point transactions (admin only)."""
    transactions = await gamification_service.get_transactions(
        user_id=user_id,
        limit=limit,
        offset=offset
    )
    return [PointTransactionRead.model_validate(t) for t in transactions]


@router.get("/admin/redemptions", response_model=PaginatedResponse)
async def list_all_redemptions(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
    status_filter: Optional[str] = Query(None, description="Фильтр по статусу"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get all reward redemptions (admin only)."""
    redemptions, total = await gamification_service.get_all_redemptions(
        status=status_filter,
        limit=limit,
        offset=offset
    )
    return PaginatedResponse(
        items=[RewardRedemptionRead(**r) for r in redemptions],
        total=total,
        limit=limit,
        offset=offset
    )


@router.get("/admin/stats")
async def get_gamification_stats(
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get gamification system statistics (admin only)."""
    stats = await gamification_service.get_stats()
    return stats


@router.post("/admin/points/bulk-award", response_model=MessageResponse)
async def bulk_award_points(
    user_ids: list[int],
    points: int = Query(..., gt=0, le=10000),
    description_ru: str = Query(..., min_length=1, max_length=500),
    description_tj: Optional[str] = None,
    gamification_service: Any = Depends(get_gamification_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Bulk award points to multiple users (admin only)."""
    if len(user_ids) > 100:
        raise HTTPException(status_code=400, detail="Максимум 100 пользователей за раз")

    count = await gamification_service.bulk_award_points(
        user_ids=user_ids,
        points=points,
        description_ru=description_ru,
        description_tj=description_tj,
        created_by=current_user.id
    )
    return MessageResponse(
        success=True,
        message=f"Баллы начислены {count} пользователям"
    )
