"""
Tests for microlearning endpoints.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, date

from app.models.microlearning import (
    FlashcardDeck, Flashcard, DailyChallenge,
    TipOfTheDay, MicroLesson
)
from app.models.user import User


@pytest.fixture
async def test_deck(test_session: AsyncSession, admin_user: User) -> FlashcardDeck:
    """Create a test flashcard deck."""
    deck = FlashcardDeck(
        title_ru="Тестовая колода",
        title_tj="Колодаи санҷишӣ",
        description_ru="Описание колоды",
        is_active=True,
        is_public=True,
        created_by=admin_user.id,
    )
    test_session.add(deck)
    await test_session.commit()
    await test_session.refresh(deck)
    return deck


@pytest.fixture
async def test_flashcard(
    test_session: AsyncSession,
    test_deck: FlashcardDeck
) -> Flashcard:
    """Create a test flashcard."""
    flashcard = Flashcard(
        deck_id=test_deck.id,
        front_ru="Что такое Python?",
        front_tj="Python чист?",
        back_ru="Язык программирования",
        back_tj="Забони барномасозӣ",
    )
    test_session.add(flashcard)
    await test_session.commit()
    await test_session.refresh(flashcard)
    return flashcard


@pytest.fixture
async def test_daily_challenge(test_session: AsyncSession, admin_user: User) -> DailyChallenge:
    """Create a test daily challenge."""
    import json

    questions = [
        {
            "id": 1,
            "question_ru": "Тестовый вопрос",
            "question_tj": "Саволи санҷишӣ",
            "options": [
                {"id": "a", "text_ru": "Ответ 1"},
                {"id": "b", "text_ru": "Ответ 2"},
            ],
            "correct_index": 0  # Index of correct answer in options array
        }
    ]

    challenge = DailyChallenge(
        challenge_date=date.today(),
        title_ru="Ежедневный вызов",
        title_tj="Челленҷи ҳаррӯза",
        questions_json=json.dumps(questions),
        is_active=True,
        created_by=admin_user.id,
    )
    test_session.add(challenge)
    await test_session.commit()
    await test_session.refresh(challenge)
    return challenge


@pytest.fixture
async def test_tip(test_session: AsyncSession, admin_user: User) -> TipOfTheDay:
    """Create a test tip of the day."""
    tip = TipOfTheDay(
        title_ru="Совет дня",
        title_tj="Маслиҳати рӯз",
        content_ru="Полезный совет для работы",
        content_tj="Маслиҳати муфид барои кор",
        scheduled_date=date.today(),
        is_active=True,
        created_by=admin_user.id,
    )
    test_session.add(tip)
    await test_session.commit()
    await test_session.refresh(tip)
    return tip


@pytest.fixture
async def test_micro_lesson(test_session: AsyncSession, admin_user: User) -> MicroLesson:
    """Create a test micro lesson."""
    from app.models.microlearning import MicroLessonStatus

    lesson = MicroLesson(
        title_ru="Микро-урок",
        title_tj="Микро-дарс",
        content_type="text",
        content_ru="<p>Содержимое урока</p>",
        content_tj="<p>Мундариҷаи дарс</p>",
        estimated_minutes=2,
        status=MicroLessonStatus.PUBLISHED,
        is_public=True,
        created_by=admin_user.id,
    )
    test_session.add(lesson)
    await test_session.commit()
    await test_session.refresh(lesson)
    return lesson


@pytest.mark.asyncio
async def test_list_flashcard_decks_unauthorized(client: AsyncClient):
    """Test listing decks without auth."""
    response = await client.get("/api/v1/micro/flashcards/decks")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_flashcard_decks(
    client: AsyncClient,
    test_deck,
    auth_headers: dict
):
    """Test listing flashcard decks."""
    response = await client.get(
        "/api/v1/micro/flashcards/decks",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    items = data.get("items", data) if isinstance(data, dict) else data
    assert len(items) >= 1


@pytest.mark.asyncio
async def test_get_deck_cards(
    client: AsyncClient,
    test_deck,
    test_flashcard,
    auth_headers: dict
):
    """Test getting cards from a deck."""
    response = await client.get(
        f"/api/v1/micro/flashcards/decks/{test_deck.id}",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert data["id"] == test_deck.id
    assert isinstance(data["cards"], list)
    assert len(data["cards"]) >= 1


@pytest.mark.asyncio
async def test_study_flashcards(
    client: AsyncClient,
    test_deck,
    test_flashcard,
    auth_headers: dict
):
    """Test getting cards for study session."""
    response = await client.get(
        f"/api/v1/micro/flashcards/study/{test_deck.id}",
        headers=auth_headers
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_answer_flashcard(
    client: AsyncClient,
    test_flashcard,
    auth_headers: dict
):
    """Test answering a flashcard."""
    response = await client.post(
        "/api/v1/micro/flashcards/answer",
        headers=auth_headers,
        json={
            "card_id": test_flashcard.id,  # Schema uses card_id, not flashcard_id
            "quality": 4,  # Good recall (0-5 scale)
        }
    )

    assert response.status_code in [200, 201]


@pytest.mark.asyncio
async def test_get_flashcard_stats(
    client: AsyncClient,
    test_flashcard,
    auth_headers: dict
):
    """Test getting flashcard statistics."""
    answer_response = await client.post(
        "/api/v1/micro/flashcards/answer",
        headers=auth_headers,
        json={
            "card_id": test_flashcard.id,
            "quality": 4,
        }
    )
    assert answer_response.status_code in [200, 201]

    response = await client.get(
        "/api/v1/micro/flashcards/stats",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert "total_decks" in data
    assert data["total_decks"] >= 1


@pytest.mark.asyncio
async def test_get_daily_challenge(
    client: AsyncClient,
    test_daily_challenge,
    auth_headers: dict
):
    """Test getting today's challenge."""
    response = await client.get(
        "/api/v1/micro/daily",
        headers=auth_headers
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_submit_daily_challenge(
    client: AsyncClient,
    test_daily_challenge: DailyChallenge,
    auth_headers: dict
):
    """Test submitting daily challenge answers."""
    # Schema expects: answers = list of selected option indices, time_spent_seconds = int
    response = await client.post(
        "/api/v1/micro/daily/submit",
        headers=auth_headers,
        json={
            "answers": [0],  # Index of selected option (first question, option "a")
            "time_spent_seconds": 30
        }
    )

    assert response.status_code in [200, 201]


@pytest.mark.asyncio
async def test_get_streak(client: AsyncClient, auth_headers: dict):
    """Test getting user's streak."""
    response = await client.get(
        "/api/v1/micro/daily/streak",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert "current_streak" in data or "streak" in data


@pytest.mark.asyncio
async def test_get_leaderboard(client: AsyncClient, auth_headers: dict):
    """Test getting daily challenge leaderboard."""
    response = await client.get(
        "/api/v1/micro/daily/leaderboard",
        headers=auth_headers
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_get_tip_of_day(
    client: AsyncClient,
    test_tip,
    auth_headers: dict
):
    """Test getting today's tip."""
    response = await client.get(
        "/api/v1/micro/tips/today",
        headers=auth_headers
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_save_tip(
    client: AsyncClient,
    test_tip,
    auth_headers: dict
):
    """Test saving a tip."""
    response = await client.post(
        f"/api/v1/micro/tips/{test_tip.id}/save",
        headers=auth_headers
    )

    assert response.status_code in [200, 201]


@pytest.mark.asyncio
async def test_list_micro_lessons(
    client: AsyncClient,
    test_micro_lesson,
    auth_headers: dict
):
    """Test listing micro lessons."""
    response = await client.get(
        "/api/v1/micro/lessons",
        headers=auth_headers
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_complete_micro_lesson(
    client: AsyncClient,
    test_micro_lesson,
    auth_headers: dict
):
    """Test completing a micro lesson."""
    response = await client.post(
        f"/api/v1/micro/lessons/{test_micro_lesson.id}/complete",
        headers=auth_headers
    )

    assert response.status_code in [200, 201]


@pytest.mark.asyncio
async def test_deck_not_found(client: AsyncClient, auth_headers: dict):
    """Test getting non-existent deck."""
    response = await client.get(
        "/api/v1/micro/flashcards/decks/99999",
        headers=auth_headers
    )
    assert response.status_code == 404
