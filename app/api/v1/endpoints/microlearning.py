"""
Microlearning endpoints - flashcards, daily challenges, tips, micro lessons.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from datetime import date

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.microlearning import MicroLessonStatus
from app.services.microlearning_service import MicrolearningService
from app.schemas.microlearning import (
    # Flashcard schemas
    FlashcardDeckCreate, FlashcardDeckUpdate, FlashcardDeckRead, FlashcardDeckDetail,
    FlashcardCreate, FlashcardUpdate, FlashcardRead, FlashcardWithProgress,
    FlashcardAnswer, FlashcardStudyResult, FlashcardStats,
    # Daily challenge schemas
    DailyChallengeCreate, DailyChallengeRead, DailyChallengeDetail,
    DailyChallengeSubmit, DailyChallengeResult,
    UserStreakRead, LeaderboardEntry, LeaderboardResponse,
    # Tip schemas
    TipOfTheDayCreate, TipOfTheDayUpdate, TipOfTheDayRead,
    # Micro lesson schemas
    MicroLessonCreate, MicroLessonUpdate, MicroLessonListItem, MicroLessonDetail,
    MicroLessonProgress, MicroLessonQuizSubmit, MicroLessonCompleteResult,
)
from app.schemas.common import PaginatedResponse, MessageResponse

router = APIRouter()


def get_micro_service(session: AsyncSession = Depends(get_session)) -> MicrolearningService:
    return MicrolearningService(session)


# ============ Flashcard Deck Endpoints ============

@router.get("/flashcards/decks", response_model=PaginatedResponse[FlashcardDeckRead])
async def list_decks(
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    category: Optional[str] = None,
    search: Optional[str] = None,
):
    """List flashcard decks."""
    decks, total = await micro_service.list_decks(
        user_role_id=current_user.role_id,
        category=category,
        search=search,
        limit=page_size,
        offset=(page - 1) * page_size
    )

    items = [FlashcardDeckRead.model_validate(d) for d in decks]
    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.post("/flashcards/decks", response_model=FlashcardDeckRead, status_code=status.HTTP_201_CREATED)
async def create_deck(
    data: FlashcardDeckCreate,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create flashcard deck."""
    deck = await micro_service.create_deck(
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        created_by=current_user.id,
        **data.model_dump(exclude={'title_ru', 'title_tj'})
    )
    return FlashcardDeckRead.model_validate(deck)


@router.get("/flashcards/decks/{deck_id}", response_model=FlashcardDeckDetail)
async def get_deck_cards(
    deck_id: int,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get deck with all cards and user progress."""
    deck = await micro_service.get_deck(deck_id)
    if not deck:
        raise HTTPException(status_code=404, detail="Колода не найдена")

    cards = await micro_service.get_deck_cards(deck_id, current_user.id)
    return FlashcardDeckDetail(
        **deck.__dict__,
        cards=[FlashcardWithProgress(**c) for c in cards]
    )


@router.post("/flashcards/decks/{deck_id}/cards", response_model=FlashcardRead, status_code=status.HTTP_201_CREATED)
async def add_card(
    deck_id: int,
    data: FlashcardCreate,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Add card to deck."""
    deck = await micro_service.get_deck(deck_id)
    if not deck:
        raise HTTPException(status_code=404, detail="Колода не найдена")

    card = await micro_service.add_card(
        deck_id=deck_id,
        **data.model_dump()
    )
    return FlashcardRead.model_validate(card)


@router.get("/flashcards/study/{deck_id}", response_model=list[FlashcardWithProgress])
async def get_cards_for_study(
    deck_id: int,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
    limit: int = Query(20, ge=1, le=50),
):
    """Get cards due for review (spaced repetition)."""
    cards = await micro_service.get_cards_for_study(
        deck_id=deck_id,
        user_id=current_user.id,
        limit=limit
    )
    return [FlashcardWithProgress(**c) for c in cards]


@router.post("/flashcards/answer", response_model=MessageResponse)
async def answer_flashcard(
    data: FlashcardAnswer,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Record flashcard answer (SM-2 algorithm)."""
    await micro_service.record_card_answer(
        card_id=data.card_id,
        user_id=current_user.id,
        quality=data.quality
    )
    return MessageResponse(success=True, message="Ответ записан")


@router.get("/flashcards/stats", response_model=FlashcardStats)
async def get_flashcard_stats(
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get user's flashcard statistics."""
    stats = await micro_service.get_flashcard_stats(current_user.id)
    return FlashcardStats(**stats)


# ============ Daily Challenge Endpoints ============

@router.get("/daily", response_model=Optional[DailyChallengeDetail])
async def get_today_challenge(
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get today's daily challenge."""
    challenge = await micro_service.get_today_challenge(current_user.id)
    if not challenge:
        return None
    return DailyChallengeDetail(**challenge)


@router.post("/daily", response_model=DailyChallengeRead, status_code=status.HTTP_201_CREATED)
async def create_challenge(
    data: DailyChallengeCreate,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create daily challenge."""
    # Convert questions to dict format
    questions = [q.model_dump() for q in data.questions]

    challenge = await micro_service.create_challenge(
        challenge_date=data.challenge_date,
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        questions=questions,
        created_by=current_user.id,
        **data.model_dump(exclude={'challenge_date', 'title_ru', 'title_tj', 'questions'})
    )
    return DailyChallengeRead(
        id=challenge.id,
        challenge_date=challenge.challenge_date,
        title_ru=challenge.title_ru,
        title_tj=challenge.title_tj,
        description_ru=challenge.description_ru,
        description_tj=challenge.description_tj,
        time_limit_seconds=challenge.time_limit_seconds,
        points_reward=challenge.points_reward,
        questions_count=len(questions),
        is_completed=False
    )


@router.post("/daily/submit", response_model=DailyChallengeResult)
async def submit_challenge(
    data: DailyChallengeSubmit,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Submit daily challenge answers."""
    # Get today's challenge
    challenge = await micro_service.get_today_challenge(current_user.id)
    if not challenge:
        raise HTTPException(status_code=404, detail="Челлендж не найден")

    if challenge.get('is_completed'):
        raise HTTPException(status_code=400, detail="Челлендж уже пройден")

    result = await micro_service.submit_challenge(
        challenge_id=challenge['id'],
        user_id=current_user.id,
        answers=data.answers,
        time_spent_seconds=data.time_spent_seconds
    )

    if 'error' in result:
        raise HTTPException(status_code=400, detail=result['error'])

    return DailyChallengeResult(**result)


@router.get("/daily/streak", response_model=UserStreakRead)
async def get_streak(
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get user's streak info."""
    streak = await micro_service.get_user_streak(current_user.id)
    if not streak:
        return UserStreakRead(
            current_streak=0,
            longest_streak=0,
            total_challenges_completed=0,
            total_points_earned=0
        )
    return UserStreakRead.model_validate(streak)


@router.get("/daily/leaderboard", response_model=LeaderboardResponse)
async def get_leaderboard(
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
    period: str = Query("week", pattern="^(day|week|month|all)$"),
    limit: int = Query(50, ge=1, le=100),
):
    """Get challenge leaderboard."""
    entries = await micro_service.get_leaderboard(period=period, limit=limit)

    # Find user's rank
    my_rank = None
    my_score = None
    for entry in entries:
        if entry['user_id'] == current_user.id:
            my_rank = entry['rank']
            my_score = entry['score']
            break

    return LeaderboardResponse(
        period=period,
        entries=[LeaderboardEntry(**e) for e in entries],
        my_rank=my_rank,
        my_score=my_score
    )


# ============ Tip of the Day Endpoints ============

@router.get("/tips/today", response_model=Optional[TipOfTheDayRead])
async def get_today_tip(
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get tip of the day."""
    tip = await micro_service.get_today_tip(
        user_id=current_user.id,
        user_role_id=current_user.role_id
    )
    if not tip:
        return None
    return TipOfTheDayRead(**tip)


@router.post("/tips", response_model=TipOfTheDayRead, status_code=status.HTTP_201_CREATED)
async def create_tip(
    data: TipOfTheDayCreate,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create tip of the day."""
    tip = await micro_service.create_tip(
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        content_ru=data.content_ru,
        content_tj=data.content_tj,
        created_by=current_user.id,
        **data.model_dump(exclude={'title_ru', 'title_tj', 'content_ru', 'content_tj'})
    )
    return TipOfTheDayRead(**tip.__dict__, is_saved=False)


@router.post("/tips/{tip_id}/save", response_model=MessageResponse)
async def save_tip(
    tip_id: int,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Save a tip."""
    await micro_service.save_tip(tip_id, current_user.id)
    return MessageResponse(success=True, message="Совет сохранён")


@router.delete("/tips/{tip_id}/save", response_model=MessageResponse)
async def unsave_tip(
    tip_id: int,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Unsave a tip."""
    await micro_service.unsave_tip(tip_id, current_user.id)
    return MessageResponse(success=True, message="Совет удалён из сохранённых")


@router.get("/tips/saved", response_model=list[TipOfTheDayRead])
async def get_saved_tips(
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get user's saved tips."""
    tips = await micro_service.get_saved_tips(
        user_id=current_user.id,
        limit=limit,
        offset=offset
    )
    return [TipOfTheDayRead(**t.__dict__, is_saved=True) for t in tips]


# ============ Micro Lesson Endpoints ============

@router.get("/lessons", response_model=PaginatedResponse[MicroLessonListItem])
async def list_lessons(
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    category: Optional[str] = None,
    search: Optional[str] = None,
    status_filter: Optional[MicroLessonStatus] = None,
):
    """List micro lessons."""
    # Regular users only see published
    is_admin = current_user.system_role in [
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    ]
    if not is_admin:
        status_filter = MicroLessonStatus.PUBLISHED

    lessons, total = await micro_service.list_lessons(
        user_id=current_user.id,
        status=status_filter,
        category=category,
        search=search,
        limit=page_size,
        offset=(page - 1) * page_size
    )

    items = [MicroLessonListItem(**l) for l in lessons]
    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.post("/lessons", response_model=MicroLessonDetail, status_code=status.HTTP_201_CREATED)
async def create_lesson(
    data: MicroLessonCreate,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create micro lesson."""
    # Convert quiz questions to dict format
    quiz_questions = None
    if data.quiz_questions:
        quiz_questions = [q.model_dump() for q in data.quiz_questions]

    lesson = await micro_service.create_lesson(
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        content_type=data.content_type,
        created_by=current_user.id,
        publish_now=data.publish_now,
        quiz_questions=quiz_questions,
        **data.model_dump(exclude={'title_ru', 'title_tj', 'content_type', 'publish_now', 'quiz_questions'})
    )

    detail = await micro_service.get_lesson_detail(lesson.id, current_user.id)
    return MicroLessonDetail(**detail)


@router.get("/lessons/{lesson_id}", response_model=MicroLessonDetail)
async def get_lesson(
    lesson_id: int,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get micro lesson details."""
    detail = await micro_service.get_lesson_detail(lesson_id, current_user.id)
    if not detail:
        raise HTTPException(status_code=404, detail="Урок не найден")

    # Check access
    if detail['status'] != MicroLessonStatus.PUBLISHED:
        if current_user.system_role not in [
            SystemRoles.SYS_ADMIN,
            SystemRoles.LD_ADMIN
        ]:
            raise HTTPException(status_code=403, detail="Нет доступа к этому уроку")

    return MicroLessonDetail(**detail)


@router.post("/lessons/{lesson_id}/progress", response_model=MessageResponse)
async def update_progress(
    lesson_id: int,
    data: MicroLessonProgress,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Update lesson progress (watch percent)."""
    await micro_service.update_lesson_progress(
        lesson_id=lesson_id,
        user_id=current_user.id,
        watch_percent=data.watch_percent
    )
    return MessageResponse(success=True, message="Прогресс обновлён")


@router.post("/lessons/{lesson_id}/complete", response_model=MicroLessonCompleteResult)
async def complete_lesson(
    lesson_id: int,
    data: Optional[MicroLessonQuizSubmit] = None,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(get_current_user_required),
):
    """Complete micro lesson (with optional quiz)."""
    quiz_answers = data.answers if data else None

    result = await micro_service.complete_lesson(
        lesson_id=lesson_id,
        user_id=current_user.id,
        quiz_answers=quiz_answers
    )

    if 'error' in result:
        raise HTTPException(status_code=400, detail=result['error'])

    return MicroLessonCompleteResult(**result)


@router.post("/lessons/{lesson_id}/publish", response_model=MessageResponse)
async def publish_lesson(
    lesson_id: int,
    micro_service: MicrolearningService = Depends(get_micro_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Publish micro lesson."""
    success, message = await micro_service.publish_lesson(lesson_id)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return MessageResponse(success=True, message=message)
