"""
Microlearning Service - flashcards, daily challenges, tips, micro lessons.
"""

import json
import logging
import math
from datetime import datetime, date, timedelta
from typing import Optional, List, Tuple

from app.utils.datetime_utils import utc_now
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, or_, and_

from app.models.microlearning import (
    FlashcardDeck, Flashcard, FlashcardProgress, FlashcardStudySession,
    DailyChallenge, DailyChallengeAttempt, UserStreak,
    TipOfTheDay, SavedTip,
    MicroLesson, MicroLessonProgress, MicroLessonStatus
)
from app.models.user import User

logger = logging.getLogger(__name__)


class MicrolearningService:
    """Service for microlearning features."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Flashcard Deck Methods ============

    async def create_deck(
        self,
        title_ru: str,
        title_tj: str,
        created_by: int,
        **kwargs
    ) -> FlashcardDeck:
        """Create a flashcard deck."""
        tags = kwargs.pop('tags', None)
        target_roles = kwargs.pop('target_roles', None)

        deck = FlashcardDeck(
            title_ru=title_ru,
            title_tj=title_tj,
            created_by=created_by,
            tags=json.dumps(tags) if tags else None,
            target_roles=json.dumps(target_roles) if target_roles else None,
            **kwargs
        )
        self.session.add(deck)
        await self.session.commit()
        await self.session.refresh(deck)
        return deck

    async def get_deck(self, deck_id: int) -> Optional[FlashcardDeck]:
        """Get deck by ID."""
        result = await self.session.execute(
            select(FlashcardDeck).where(FlashcardDeck.id == deck_id)
        )
        return result.scalar_one_or_none()

    async def list_decks(
        self,
        user_role_id: Optional[int] = None,
        category: Optional[str] = None,
        search: Optional[str] = None,
        active_only: bool = True,
        limit: int = 20,
        offset: int = 0
    ) -> Tuple[List[FlashcardDeck], int]:
        """List flashcard decks."""
        query = select(FlashcardDeck)
        count_query = select(func.count(FlashcardDeck.id))

        if active_only:
            query = query.where(FlashcardDeck.is_active == True)
            count_query = count_query.where(FlashcardDeck.is_active == True)

        if category:
            query = query.where(FlashcardDeck.category == category)
            count_query = count_query.where(FlashcardDeck.category == category)

        if search:
            search_pattern = f"%{search}%"
            query = query.where(
                or_(
                    FlashcardDeck.title_ru.ilike(search_pattern),
                    FlashcardDeck.title_tj.ilike(search_pattern)
                )
            )
            count_query = count_query.where(
                or_(
                    FlashcardDeck.title_ru.ilike(search_pattern),
                    FlashcardDeck.title_tj.ilike(search_pattern)
                )
            )

        query = query.order_by(FlashcardDeck.created_at.desc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        decks = list(result.scalars().all())

        count_result = await self.session.execute(count_query)
        total = count_result.scalar()

        return decks, total

    async def update_deck(self, deck_id: int, **kwargs) -> Optional[FlashcardDeck]:
        """Update deck."""
        deck = await self.get_deck(deck_id)
        if not deck:
            return None

        tags = kwargs.pop('tags', None)
        if tags is not None:
            deck.tags = json.dumps(tags) if tags else None

        for key, value in kwargs.items():
            if hasattr(deck, key) and value is not None:
                setattr(deck, key, value)

        deck.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(deck)
        return deck

    # ============ Flashcard Methods ============

    async def add_card(
        self,
        deck_id: int,
        front_ru: str,
        front_tj: str,
        back_ru: str,
        back_tj: str,
        **kwargs
    ) -> Flashcard:
        """Add card to deck."""
        card = Flashcard(
            deck_id=deck_id,
            front_ru=front_ru,
            front_tj=front_tj,
            back_ru=back_ru,
            back_tj=back_tj,
            **kwargs
        )
        self.session.add(card)

        # Update deck card count
        deck = await self.get_deck(deck_id)
        if deck:
            deck.cards_count += 1

        await self.session.commit()
        await self.session.refresh(card)
        return card

    async def get_deck_cards(
        self,
        deck_id: int,
        user_id: Optional[int] = None
    ) -> List[dict]:
        """Get cards with user progress."""
        result = await self.session.execute(
            select(Flashcard)
            .where(Flashcard.deck_id == deck_id, Flashcard.is_active == True)
            .order_by(Flashcard.sort_order)
        )
        cards = list(result.scalars().all())

        cards_with_progress = []
        for card in cards:
            card_dict = card.__dict__.copy()

            if user_id:
                progress_result = await self.session.execute(
                    select(FlashcardProgress).where(
                        FlashcardProgress.card_id == card.id,
                        FlashcardProgress.user_id == user_id
                    )
                )
                progress = progress_result.scalar_one_or_none()
                if progress:
                    card_dict.update({
                        'easiness_factor': progress.easiness_factor,
                        'interval_days': progress.interval_days,
                        'times_seen': progress.times_seen,
                        'times_correct': progress.times_correct,
                        'is_learned': progress.is_learned,
                        'next_review_at': progress.next_review_at
                    })
                else:
                    card_dict.update({
                        'easiness_factor': 2.5,
                        'interval_days': 1,
                        'times_seen': 0,
                        'times_correct': 0,
                        'is_learned': False,
                        'next_review_at': None
                    })

            cards_with_progress.append(card_dict)

        return cards_with_progress

    async def get_cards_for_study(
        self,
        deck_id: int,
        user_id: int,
        limit: int = 20
    ) -> List[dict]:
        """Get cards due for review using spaced repetition."""
        now = utc_now()

        # Get cards that need review (next_review_at <= now or never seen)
        # First, get all cards in deck
        cards_result = await self.session.execute(
            select(Flashcard)
            .where(Flashcard.deck_id == deck_id, Flashcard.is_active == True)
        )
        all_cards = list(cards_result.scalars().all())

        cards_to_study = []
        for card in all_cards:
            progress_result = await self.session.execute(
                select(FlashcardProgress).where(
                    FlashcardProgress.card_id == card.id,
                    FlashcardProgress.user_id == user_id
                )
            )
            progress = progress_result.scalar_one_or_none()

            # Include if: no progress (new card) or due for review
            if not progress or not progress.next_review_at or progress.next_review_at <= now:
                card_dict = card.__dict__.copy()
                if progress:
                    card_dict['is_new'] = False
                    card_dict['times_seen'] = progress.times_seen
                else:
                    card_dict['is_new'] = True
                    card_dict['times_seen'] = 0
                cards_to_study.append(card_dict)

        # Sort: new cards first, then by next_review_at
        cards_to_study.sort(key=lambda x: (not x.get('is_new', True), x.get('times_seen', 0)))

        return cards_to_study[:limit]

    async def record_card_answer(
        self,
        card_id: int,
        user_id: int,
        quality: int
    ) -> FlashcardProgress:
        """Record user's answer and update spaced repetition schedule.

        Quality: 0-5 (SM-2 algorithm)
        0 - complete blackout
        1 - incorrect, remembered upon seeing answer
        2 - incorrect, easy recall after seeing answer
        3 - correct with difficulty
        4 - correct with hesitation
        5 - perfect response
        """
        # Get or create progress
        result = await self.session.execute(
            select(FlashcardProgress).where(
                FlashcardProgress.card_id == card_id,
                FlashcardProgress.user_id == user_id
            )
        )
        progress = result.scalar_one_or_none()

        if not progress:
            progress = FlashcardProgress(
                card_id=card_id,
                user_id=user_id
            )
            self.session.add(progress)

        # SM-2 Algorithm
        progress.times_seen += 1

        if quality >= 3:
            # Correct response
            progress.times_correct += 1

            if progress.repetitions == 0:
                progress.interval_days = 1
            elif progress.repetitions == 1:
                progress.interval_days = 6
            else:
                progress.interval_days = round(progress.interval_days * progress.easiness_factor)

            progress.repetitions += 1
        else:
            # Incorrect response
            progress.times_incorrect += 1
            progress.repetitions = 0
            progress.interval_days = 1

        # Update easiness factor
        progress.easiness_factor = max(
            1.3,
            progress.easiness_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
        )

        # Schedule next review
        progress.last_reviewed_at = utc_now()
        progress.next_review_at = utc_now() + timedelta(days=progress.interval_days)

        # Mark as learned if interval is > 21 days
        if progress.interval_days >= 21:
            progress.is_learned = True

        progress.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(progress)
        return progress

    async def start_study_session(
        self,
        deck_id: int,
        user_id: int
    ) -> FlashcardStudySession:
        """Start a study session."""
        session = FlashcardStudySession(
            deck_id=deck_id,
            user_id=user_id
        )
        self.session.add(session)
        await self.session.commit()
        await self.session.refresh(session)
        return session

    async def end_study_session(
        self,
        session_id: int,
        cards_studied: int,
        cards_correct: int,
        cards_incorrect: int
    ) -> FlashcardStudySession:
        """End a study session."""
        result = await self.session.execute(
            select(FlashcardStudySession).where(FlashcardStudySession.id == session_id)
        )
        session = result.scalar_one_or_none()
        if session:
            session.cards_studied = cards_studied
            session.cards_correct = cards_correct
            session.cards_incorrect = cards_incorrect
            session.completed_at = utc_now()
            session.duration_seconds = int((session.completed_at - session.started_at).total_seconds())
            await self.session.commit()
            await self.session.refresh(session)
        return session

    async def get_flashcard_stats(self, user_id: int) -> dict:
        """Get user's flashcard statistics."""
        # Total decks user has interacted with
        decks_result = await self.session.execute(
            select(func.count(func.distinct(Flashcard.deck_id)))
            .select_from(FlashcardProgress)
            .join(Flashcard, FlashcardProgress.card_id == Flashcard.id)
            .where(FlashcardProgress.user_id == user_id)
        )
        total_decks = decks_result.scalar() or 0

        # Cards stats
        progress_result = await self.session.execute(
            select(FlashcardProgress).where(FlashcardProgress.user_id == user_id)
        )
        all_progress = list(progress_result.scalars().all())

        cards_learned = sum(1 for p in all_progress if p.is_learned)
        cards_in_progress = sum(1 for p in all_progress if p.times_seen > 0 and not p.is_learned)

        # Study sessions
        sessions_result = await self.session.execute(
            select(func.count(FlashcardStudySession.id))
            .where(
                FlashcardStudySession.user_id == user_id,
                FlashcardStudySession.completed_at.is_not(None)
            )
        )
        total_sessions = sessions_result.scalar() or 0

        # Get streak from user_streaks
        streak_result = await self.session.execute(
            select(UserStreak).where(UserStreak.user_id == user_id)
        )
        streak = streak_result.scalar_one_or_none()
        current_streak = streak.current_streak if streak else 0

        return {
            'total_decks': total_decks,
            'total_cards': len(all_progress),
            'cards_learned': cards_learned,
            'cards_in_progress': cards_in_progress,
            'cards_new': 0,  # Would need to calculate from total available
            'current_streak': current_streak,
            'total_study_sessions': total_sessions
        }

    # ============ Daily Challenge Methods ============

    async def create_challenge(
        self,
        challenge_date: date,
        title_ru: str,
        title_tj: str,
        questions: List[dict],
        created_by: int,
        **kwargs
    ) -> DailyChallenge:
        """Create a daily challenge."""
        target_roles = kwargs.pop('target_roles', None)

        challenge = DailyChallenge(
            challenge_date=challenge_date,
            title_ru=title_ru,
            title_tj=title_tj,
            questions_json=json.dumps(questions, ensure_ascii=False),
            created_by=created_by,
            target_roles=json.dumps(target_roles) if target_roles else None,
            **kwargs
        )
        self.session.add(challenge)
        await self.session.commit()
        await self.session.refresh(challenge)
        return challenge

    async def get_today_challenge(
        self,
        user_id: int
    ) -> Optional[dict]:
        """Get today's challenge with user's status."""
        today = date.today()

        result = await self.session.execute(
            select(DailyChallenge).where(
                DailyChallenge.challenge_date == today,
                DailyChallenge.is_active == True
            )
        )
        challenge = result.scalar_one_or_none()

        if not challenge:
            return None

        # Check if user already completed
        attempt_result = await self.session.execute(
            select(DailyChallengeAttempt).where(
                DailyChallengeAttempt.challenge_id == challenge.id,
                DailyChallengeAttempt.user_id == user_id,
                DailyChallengeAttempt.is_completed == True
            )
        )
        attempt = attempt_result.scalar_one_or_none()

        questions = json.loads(challenge.questions_json)

        # Remove correct answers for user view
        questions_for_user = []
        for q in questions:
            q_copy = q.copy()
            q_copy.pop('correct_index', None)
            questions_for_user.append(q_copy)

        return {
            'id': challenge.id,
            'challenge_date': challenge.challenge_date,
            'title_ru': challenge.title_ru,
            'title_tj': challenge.title_tj,
            'description_ru': challenge.description_ru,
            'description_tj': challenge.description_tj,
            'time_limit_seconds': challenge.time_limit_seconds,
            'points_reward': challenge.points_reward,
            'bonus_points_perfect': challenge.bonus_points_perfect,
            'questions': questions_for_user,
            'questions_count': len(questions),
            'is_completed': attempt is not None,
            'user_score': attempt.score if attempt else None
        }

    async def submit_challenge(
        self,
        challenge_id: int,
        user_id: int,
        answers: List[int],
        time_spent_seconds: int
    ) -> dict:
        """Submit daily challenge answers."""
        # Get challenge
        result = await self.session.execute(
            select(DailyChallenge).where(DailyChallenge.id == challenge_id)
        )
        challenge = result.scalar_one_or_none()
        if not challenge:
            return {'error': 'Challenge not found'}

        # Check if already completed today
        existing = await self.session.execute(
            select(DailyChallengeAttempt).where(
                DailyChallengeAttempt.challenge_id == challenge_id,
                DailyChallengeAttempt.user_id == user_id,
                DailyChallengeAttempt.is_completed == True
            )
        )
        if existing.scalar_one_or_none():
            return {'error': 'Already completed'}

        # Calculate score
        questions = json.loads(challenge.questions_json)
        correct_answers = [q['correct_index'] for q in questions]
        score = sum(1 for i, a in enumerate(answers) if i < len(correct_answers) and a == correct_answers[i])
        total = len(questions)
        score_percent = (score / total * 100) if total > 0 else 0
        is_perfect = score == total

        # Calculate points
        points_earned = challenge.points_reward
        if is_perfect:
            points_earned += challenge.bonus_points_perfect

        # Create attempt
        attempt = DailyChallengeAttempt(
            challenge_id=challenge_id,
            user_id=user_id,
            answers_json=json.dumps(answers),
            score=score,
            total_questions=total,
            score_percent=score_percent,
            points_earned=points_earned,
            time_spent_seconds=time_spent_seconds,
            is_completed=True,
            completed_at=utc_now()
        )
        self.session.add(attempt)

        # Update challenge stats
        challenge.attempts_count += 1
        challenge.completions_count += 1
        challenge.avg_score = (
            (challenge.avg_score * (challenge.completions_count - 1) + score_percent) /
            challenge.completions_count
        )

        # Update user streak
        streak = await self._update_user_streak(user_id, points_earned)

        await self.session.commit()

        return {
            'score': score,
            'total_questions': total,
            'score_percent': score_percent,
            'points_earned': points_earned,
            'is_perfect': is_perfect,
            'correct_answers': correct_answers,
            'streak_updated': True,
            'new_streak': streak.current_streak
        }

    async def _update_user_streak(
        self,
        user_id: int,
        points: int
    ) -> UserStreak:
        """Update user's streak."""
        result = await self.session.execute(
            select(UserStreak).where(UserStreak.user_id == user_id)
        )
        streak = result.scalar_one_or_none()

        today = date.today()

        if not streak:
            streak = UserStreak(
                user_id=user_id,
                current_streak=1,
                longest_streak=1,
                last_activity_date=today,
                total_challenges_completed=1,
                total_points_earned=points,
                streak_started_at=utc_now()
            )
            self.session.add(streak)
        else:
            # Check if streak continues
            if streak.last_activity_date == today:
                # Already completed today, just add points
                streak.total_points_earned += points
            elif streak.last_activity_date == today - timedelta(days=1):
                # Streak continues
                streak.current_streak += 1
                streak.longest_streak = max(streak.longest_streak, streak.current_streak)
                streak.total_challenges_completed += 1
                streak.total_points_earned += points
                streak.last_activity_date = today
            else:
                # Streak broken
                streak.current_streak = 1
                streak.total_challenges_completed += 1
                streak.total_points_earned += points
                streak.last_activity_date = today
                streak.streak_started_at = utc_now()

            streak.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(streak)
        return streak

    async def get_user_streak(self, user_id: int) -> Optional[UserStreak]:
        """Get user's streak info."""
        result = await self.session.execute(
            select(UserStreak).where(UserStreak.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_leaderboard(
        self,
        period: str = "week",
        limit: int = 50
    ) -> List[dict]:
        """Get challenge leaderboard."""
        # Get date range
        today = date.today()
        if period == "day":
            start_date = today
        elif period == "week":
            start_date = today - timedelta(days=7)
        elif period == "month":
            start_date = today - timedelta(days=30)
        else:
            start_date = None

        # Build query
        query = select(
            DailyChallengeAttempt.user_id,
            func.sum(DailyChallengeAttempt.points_earned).label('total_points'),
            func.count(DailyChallengeAttempt.id).label('challenges_completed')
        ).where(DailyChallengeAttempt.is_completed == True)

        if start_date:
            query = query.where(DailyChallengeAttempt.completed_at >= datetime.combine(start_date, datetime.min.time()))

        query = query.group_by(DailyChallengeAttempt.user_id)
        query = query.order_by(func.sum(DailyChallengeAttempt.points_earned).desc())
        query = query.limit(limit)

        result = await self.session.execute(query)
        rows = result.all()

        leaderboard = []
        for rank, row in enumerate(rows, 1):
            # Get user info
            user_result = await self.session.execute(
                select(User).where(User.id == row.user_id)
            )
            user = user_result.scalar_one_or_none()

            # Get streak
            streak_result = await self.session.execute(
                select(UserStreak).where(UserStreak.user_id == row.user_id)
            )
            streak = streak_result.scalar_one_or_none()

            leaderboard.append({
                'rank': rank,
                'user_id': row.user_id,
                'user_name': user.full_name if user else 'Unknown',
                'store_name': None,  # TODO: add store name
                'score': row.total_points,
                'challenges_completed': row.challenges_completed,
                'current_streak': streak.current_streak if streak else 0
            })

        return leaderboard

    # ============ Tip of the Day Methods ============

    async def create_tip(
        self,
        title_ru: str,
        title_tj: str,
        content_ru: str,
        content_tj: str,
        created_by: int,
        **kwargs
    ) -> TipOfTheDay:
        """Create a tip."""
        tags = kwargs.pop('tags', None)
        target_roles = kwargs.pop('target_roles', None)

        tip = TipOfTheDay(
            title_ru=title_ru,
            title_tj=title_tj,
            content_ru=content_ru,
            content_tj=content_tj,
            created_by=created_by,
            tags=json.dumps(tags) if tags else None,
            target_roles=json.dumps(target_roles) if target_roles else None,
            **kwargs
        )
        self.session.add(tip)
        await self.session.commit()
        await self.session.refresh(tip)
        return tip

    async def get_today_tip(
        self,
        user_id: int,
        user_role_id: Optional[int] = None
    ) -> Optional[dict]:
        """Get tip for today."""
        today = date.today()

        # First try to get scheduled tip for today
        result = await self.session.execute(
            select(TipOfTheDay).where(
                TipOfTheDay.scheduled_date == today,
                TipOfTheDay.is_active == True
            )
        )
        tip = result.scalar_one_or_none()

        # If no scheduled tip, get random active tip
        if not tip:
            result = await self.session.execute(
                select(TipOfTheDay)
                .where(
                    TipOfTheDay.is_active == True,
                    or_(
                        TipOfTheDay.scheduled_date == None,
                        TipOfTheDay.scheduled_date <= today
                    )
                )
                .order_by(TipOfTheDay.priority.desc(), func.random())
                .limit(1)
            )
            tip = result.scalar_one_or_none()

        if not tip:
            return None

        # Update view count
        tip.views_count += 1
        await self.session.commit()

        # Check if saved
        saved_result = await self.session.execute(
            select(SavedTip).where(
                SavedTip.tip_id == tip.id,
                SavedTip.user_id == user_id
            )
        )
        is_saved = saved_result.scalar_one_or_none() is not None

        return {
            **tip.__dict__,
            'is_saved': is_saved
        }

    async def save_tip(self, tip_id: int, user_id: int) -> bool:
        """Save a tip."""
        # Check if already saved
        result = await self.session.execute(
            select(SavedTip).where(
                SavedTip.tip_id == tip_id,
                SavedTip.user_id == user_id
            )
        )
        if result.scalar_one_or_none():
            return True

        saved = SavedTip(tip_id=tip_id, user_id=user_id)
        self.session.add(saved)

        # Update saves count
        tip_result = await self.session.execute(
            select(TipOfTheDay).where(TipOfTheDay.id == tip_id)
        )
        tip = tip_result.scalar_one_or_none()
        if tip:
            tip.saves_count += 1

        await self.session.commit()
        return True

    async def unsave_tip(self, tip_id: int, user_id: int) -> bool:
        """Unsave a tip."""
        result = await self.session.execute(
            select(SavedTip).where(
                SavedTip.tip_id == tip_id,
                SavedTip.user_id == user_id
            )
        )
        saved = result.scalar_one_or_none()
        if not saved:
            return False

        await self.session.delete(saved)

        # Update saves count
        tip_result = await self.session.execute(
            select(TipOfTheDay).where(TipOfTheDay.id == tip_id)
        )
        tip = tip_result.scalar_one_or_none()
        if tip and tip.saves_count > 0:
            tip.saves_count -= 1

        await self.session.commit()
        return True

    async def get_saved_tips(
        self,
        user_id: int,
        limit: int = 50,
        offset: int = 0
    ) -> List[TipOfTheDay]:
        """Get user's saved tips."""
        result = await self.session.execute(
            select(TipOfTheDay)
            .join(SavedTip, SavedTip.tip_id == TipOfTheDay.id)
            .where(SavedTip.user_id == user_id)
            .order_by(SavedTip.saved_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    # ============ Micro Lesson Methods ============

    async def create_lesson(
        self,
        title_ru: str,
        title_tj: str,
        content_type: str,
        created_by: int,
        publish_now: bool = False,
        **kwargs
    ) -> MicroLesson:
        """Create a micro lesson."""
        tags = kwargs.pop('tags', None)
        target_roles = kwargs.pop('target_roles', None)
        quiz_questions = kwargs.pop('quiz_questions', None)

        status = MicroLessonStatus.DRAFT
        published_at = None
        if publish_now:
            status = MicroLessonStatus.PUBLISHED
            published_at = utc_now()

        lesson = MicroLesson(
            title_ru=title_ru,
            title_tj=title_tj,
            content_type=content_type,
            created_by=created_by,
            status=status,
            published_at=published_at,
            tags=json.dumps(tags) if tags else None,
            target_roles=json.dumps(target_roles) if target_roles else None,
            quiz_questions_json=json.dumps(quiz_questions, ensure_ascii=False) if quiz_questions else None,
            estimated_minutes=max(1, kwargs.get('duration_seconds', 60) // 60),
            **kwargs
        )
        self.session.add(lesson)
        await self.session.commit()
        await self.session.refresh(lesson)
        return lesson

    async def get_lesson(self, lesson_id: int) -> Optional[MicroLesson]:
        """Get lesson by ID."""
        result = await self.session.execute(
            select(MicroLesson).where(MicroLesson.id == lesson_id)
        )
        return result.scalar_one_or_none()

    async def list_lessons(
        self,
        user_id: Optional[int] = None,
        status: Optional[MicroLessonStatus] = None,
        category: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 20,
        offset: int = 0
    ) -> Tuple[List[dict], int]:
        """List micro lessons with user progress."""
        query = select(MicroLesson)
        count_query = select(func.count(MicroLesson.id))

        if status:
            query = query.where(MicroLesson.status == status)
            count_query = count_query.where(MicroLesson.status == status)

        if category:
            query = query.where(MicroLesson.category == category)
            count_query = count_query.where(MicroLesson.category == category)

        if search:
            search_pattern = f"%{search}%"
            query = query.where(
                or_(
                    MicroLesson.title_ru.ilike(search_pattern),
                    MicroLesson.title_tj.ilike(search_pattern)
                )
            )
            count_query = count_query.where(
                or_(
                    MicroLesson.title_ru.ilike(search_pattern),
                    MicroLesson.title_tj.ilike(search_pattern)
                )
            )

        query = query.order_by(MicroLesson.created_at.desc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        lessons = list(result.scalars().all())

        count_result = await self.session.execute(count_query)
        total = count_result.scalar()

        # Add user progress
        lessons_with_progress = []
        for lesson in lessons:
            lesson_dict = lesson.__dict__.copy()
            lesson_dict['is_completed'] = False

            if user_id:
                progress_result = await self.session.execute(
                    select(MicroLessonProgress).where(
                        MicroLessonProgress.lesson_id == lesson.id,
                        MicroLessonProgress.user_id == user_id
                    )
                )
                progress = progress_result.scalar_one_or_none()
                if progress:
                    lesson_dict['is_completed'] = progress.is_completed

            lessons_with_progress.append(lesson_dict)

        return lessons_with_progress, total

    async def get_lesson_detail(
        self,
        lesson_id: int,
        user_id: Optional[int] = None
    ) -> Optional[dict]:
        """Get lesson with details."""
        lesson = await self.get_lesson(lesson_id)
        if not lesson:
            return None

        # Update view count
        lesson.views_count += 1
        await self.session.commit()

        lesson_dict = lesson.__dict__.copy()

        # Parse quiz questions (without correct answers for user)
        if lesson.quiz_questions_json:
            questions = json.loads(lesson.quiz_questions_json)
            questions_for_user = []
            for q in questions:
                q_copy = q.copy()
                q_copy.pop('correct_index', None)
                questions_for_user.append(q_copy)
            lesson_dict['quiz_questions'] = questions_for_user
        else:
            lesson_dict['quiz_questions'] = None

        # Add user progress
        lesson_dict['is_completed'] = False
        lesson_dict['watch_percent'] = 0
        lesson_dict['quiz_score'] = None

        if user_id:
            progress_result = await self.session.execute(
                select(MicroLessonProgress).where(
                    MicroLessonProgress.lesson_id == lesson_id,
                    MicroLessonProgress.user_id == user_id
                )
            )
            progress = progress_result.scalar_one_or_none()
            if progress:
                lesson_dict['is_completed'] = progress.is_completed
                lesson_dict['watch_percent'] = progress.watch_percent
                lesson_dict['quiz_score'] = progress.quiz_score

        return lesson_dict

    async def update_lesson_progress(
        self,
        lesson_id: int,
        user_id: int,
        watch_percent: int
    ) -> MicroLessonProgress:
        """Update user's progress on a lesson."""
        result = await self.session.execute(
            select(MicroLessonProgress).where(
                MicroLessonProgress.lesson_id == lesson_id,
                MicroLessonProgress.user_id == user_id
            )
        )
        progress = result.scalar_one_or_none()

        if not progress:
            progress = MicroLessonProgress(
                lesson_id=lesson_id,
                user_id=user_id
            )
            self.session.add(progress)

        progress.watch_percent = max(progress.watch_percent, watch_percent)
        await self.session.commit()
        await self.session.refresh(progress)
        return progress

    async def complete_lesson(
        self,
        lesson_id: int,
        user_id: int,
        quiz_answers: Optional[List[int]] = None
    ) -> dict:
        """Complete a micro lesson."""
        lesson = await self.get_lesson(lesson_id)
        if not lesson:
            return {'error': 'Lesson not found'}

        result = await self.session.execute(
            select(MicroLessonProgress).where(
                MicroLessonProgress.lesson_id == lesson_id,
                MicroLessonProgress.user_id == user_id
            )
        )
        progress = result.scalar_one_or_none()

        if not progress:
            progress = MicroLessonProgress(
                lesson_id=lesson_id,
                user_id=user_id
            )
            self.session.add(progress)

        progress.watch_percent = 100
        progress.is_completed = True
        progress.completed_at = utc_now()

        quiz_score = None
        quiz_passed = False
        points_earned = 5  # Base points for completing

        # Grade quiz if present
        if lesson.has_quiz and lesson.quiz_questions_json and quiz_answers:
            questions = json.loads(lesson.quiz_questions_json)
            correct_answers = [q['correct_index'] for q in questions]
            score = sum(1 for i, a in enumerate(quiz_answers) if i < len(correct_answers) and a == correct_answers[i])
            quiz_score = int(score / len(questions) * 100) if questions else 0
            quiz_passed = quiz_score >= 70
            progress.quiz_score = quiz_score
            progress.quiz_passed = quiz_passed

            if quiz_passed:
                points_earned += 5  # Bonus for passing quiz

            # Update lesson avg quiz score
            lesson.avg_quiz_score = (
                (lesson.avg_quiz_score * lesson.completions_count + quiz_score) /
                (lesson.completions_count + 1)
            )

        lesson.completions_count += 1
        await self.session.commit()

        return {
            'is_completed': True,
            'quiz_score': quiz_score,
            'quiz_passed': quiz_passed,
            'points_earned': points_earned
        }

    async def publish_lesson(self, lesson_id: int) -> Tuple[bool, str]:
        """Publish a lesson."""
        lesson = await self.get_lesson(lesson_id)
        if not lesson:
            return False, "Урок не найден"

        lesson.status = MicroLessonStatus.PUBLISHED
        lesson.published_at = utc_now()
        lesson.updated_at = utc_now()

        await self.session.commit()
        return True, "Урок опубликован"
