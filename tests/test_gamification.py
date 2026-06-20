"""
Tests for gamification endpoints.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.course import Course, CourseStatus, CourseType
from app.models.gamification import (
    Level, Achievement, UserPoints, PointTransaction,
    UserAchievement, Reward, PointTransactionType
)
from app.models.user import User
from app.services.gamification_service import GamificationService


@pytest.fixture
async def test_level(test_session: AsyncSession) -> Level:
    """Create a test level."""
    level = Level(
        level_number=1,
        name_ru="Новичок",
        name_tj="Навкор",
        min_points=0,
        max_points=99,
        icon="star",
        color="#4CAF50",
    )
    test_session.add(level)
    await test_session.commit()
    await test_session.refresh(level)
    return level


@pytest.fixture
async def test_achievement(test_session: AsyncSession) -> Achievement:
    """Create a test achievement."""
    import json
    from app.models.gamification import AchievementCategory

    achievement = Achievement(
        code="FIRST_COURSE",
        name_ru="Первый курс",
        name_tj="Курси аввал",
        description_ru="Завершите свой первый курс",
        description_tj="Курси аввали худро анҷом диҳед",
        category=AchievementCategory.LEARNING,
        requirements_json=json.dumps({"type": "course_count", "value": 1}),
        icon="school",
        points_reward=100,
        is_active=True,
    )
    test_session.add(achievement)
    await test_session.commit()
    await test_session.refresh(achievement)
    return achievement


@pytest.fixture
async def test_reward(test_session: AsyncSession, admin_user: User) -> Reward:
    """Create a test reward."""
    reward = Reward(
        name_ru="Подарочная карта",
        name_tj="Корти тӯҳфа",
        description_ru="Подарочная карта на 500 сомони",
        description_tj="Корти тӯҳфа ба 500 сомонӣ",
        points_cost=500,
        stock=10,
        is_active=True,
        created_by=admin_user.id,
    )
    test_session.add(reward)
    await test_session.commit()
    await test_session.refresh(reward)
    return reward


@pytest.fixture
async def user_with_points(
    test_session: AsyncSession,
    test_user: User,
    test_level: Level
) -> User:
    """Create user points record."""
    points = UserPoints(
        user_id=test_user.id,
        total_earned=150,
        total_spent=0,
        current_balance=150,
        current_level=test_level.level_number,
    )
    test_session.add(points)
    await test_session.commit()
    return test_user


@pytest.mark.asyncio
async def test_get_my_points_unauthorized(client: AsyncClient):
    """Test getting points without auth."""
    response = await client.get("/api/v1/gamification/points/me")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_my_points(
    client: AsyncClient,
    user_with_points,
    auth_headers: dict
):
    """Test getting user's points."""
    response = await client.get(
        "/api/v1/gamification/points/me",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    # Schema uses total_earned, current_balance instead of total_points, available_points
    assert "total_earned" in data or "current_balance" in data or "user_id" in data


@pytest.mark.asyncio
async def test_get_points_transactions(
    client: AsyncClient,
    test_session: AsyncSession,
    test_user: User,
    auth_headers: dict
):
    """Test getting points transactions."""
    # Create a transaction
    transaction = PointTransaction(
        user_id=test_user.id,
        transaction_type=PointTransactionType.COURSE_COMPLETED,
        points=50,
        balance_after=50,
        description_ru="Завершение курса",
    )
    test_session.add(transaction)
    await test_session.commit()

    response = await client.get(
        "/api/v1/gamification/points/transactions",
        headers=auth_headers
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_record_course_completion_uses_course_completion_points(
    test_session: AsyncSession,
    test_user: User,
    admin_user: User,
):
    """Course completion should award the number of points configured on the course."""
    course = Course(
        title_ru="Курс с баллами",
        title_tj="Курс бо холхо",
        description_ru="Описание",
        description_tj="Тавсиф",
        course_type=CourseType.STANDARD,
        status=CourseStatus.PUBLISHED,
        completion_points=175,
        created_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)

    service = GamificationService(test_session)

    awarded = await service.record_course_completion(test_user.id, course.id)
    duplicate_award = await service.record_course_completion(test_user.id, course.id)

    assert awarded is True
    assert duplicate_award is False

    user_points = await service.get_user_points(test_user.id)
    assert user_points.current_balance == 175
    assert user_points.total_earned == 175

    transactions = (
        await test_session.execute(
            select(PointTransaction).where(
                PointTransaction.user_id == test_user.id,
                PointTransaction.transaction_type == PointTransactionType.COURSE_COMPLETED,
                PointTransaction.reference_type == "course",
                PointTransaction.reference_id == course.id,
            )
        )
    ).scalars().all()

    assert len(transactions) == 1
    assert transactions[0].points == 175


@pytest.mark.asyncio
async def test_list_levels(client: AsyncClient, test_level, auth_headers: dict):
    """Test listing levels."""
    response = await client.get(
        "/api/v1/gamification/levels",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert len(data) >= 1
    assert data[0]["level_number"] == test_level.level_number


@pytest.mark.asyncio
async def test_list_achievements(
    client: AsyncClient,
    test_achievement,
    auth_headers: dict
):
    """Test listing achievements."""
    response = await client.get(
        "/api/v1/gamification/achievements",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert len(data) >= 1


@pytest.mark.asyncio
async def test_get_my_achievements(
    client: AsyncClient,
    test_session: AsyncSession,
    test_user: User,
    test_achievement: Achievement,
    auth_headers: dict
):
    """Test getting user's achievements."""
    # Grant achievement to user
    user_achievement = UserAchievement(
        user_id=test_user.id,
        achievement_id=test_achievement.id,
    )
    test_session.add(user_achievement)
    await test_session.commit()

    response = await client.get(
        "/api/v1/gamification/achievements/me",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert len(data) >= 1
    assert data[0]["achievement"]["code"] == test_achievement.code


@pytest.mark.asyncio
async def test_list_rewards(
    client: AsyncClient,
    test_reward,
    auth_headers: dict
):
    """Test listing rewards."""
    response = await client.get(
        "/api/v1/gamification/rewards",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert len(data) >= 1


@pytest.mark.asyncio
async def test_redeem_reward_insufficient_points(
    client: AsyncClient,
    test_reward,
    auth_headers: dict
):
    """Test redeeming reward with insufficient points."""
    response = await client.post(
        f"/api/v1/gamification/rewards/{test_reward.id}/redeem",
        headers=auth_headers
    )

    # Should fail due to insufficient points
    assert response.status_code in [400, 403]
    assert "баллов" in response.json()["detail"].lower() or "points" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_redeem_reward_success(
    client: AsyncClient,
    test_session: AsyncSession,
    test_reward,
    test_user: User,
    test_level: Level,
    auth_headers: dict
):
    """Test successfully redeeming a reward."""
    # Give user enough points
    points = UserPoints(
        user_id=test_user.id,
        total_earned=1000,
        total_spent=0,
        current_balance=1000,
        current_level=test_level.level_number,
    )
    test_session.add(points)
    await test_session.commit()

    response = await client.post(
        f"/api/v1/gamification/rewards/{test_reward.id}/redeem",
        headers=auth_headers
    )

    assert response.status_code in [200, 201]


@pytest.mark.asyncio
async def test_get_leaderboard(client: AsyncClient, auth_headers: dict):
    """Test getting leaderboard."""
    response = await client.get(
        "/api/v1/gamification/leaderboard",
        headers=auth_headers
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_get_my_profile(
    client: AsyncClient,
    user_with_points,
    auth_headers: dict
):
    """Test getting gamification profile."""
    response = await client.get(
        "/api/v1/gamification/profile/me",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    # Schema uses current_balance/total_earned and current_level
    assert "current_balance" in data or "total_earned" in data
    assert "current_level" in data
