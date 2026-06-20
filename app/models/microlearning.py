"""
Microlearning models - flashcards, daily challenges, tips, micro lessons.
"""

from datetime import datetime, date
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


# ============ Flashcards ============

class FlashcardDeck(SQLModel, table=True):
    """Deck of flashcards on a topic."""

    __tablename__ = "flashcard_decks"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    cover_image_url: Optional[str] = Field(default=None, max_length=500)

    # Linking
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id", description="Related course")
    category: Optional[str] = Field(default=None, max_length=100)
    tags: Optional[str] = Field(default=None, description="JSON array of tags")

    # Settings
    cards_count: int = Field(default=0)
    estimated_minutes: int = Field(default=5)
    difficulty: int = Field(default=1, description="1-easy, 2-medium, 3-hard")

    # Targeting
    target_roles: Optional[str] = Field(default=None, description="JSON array of role IDs")
    is_public: bool = Field(default=True)

    # Status
    is_active: bool = Field(default=True)
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    cards: List["Flashcard"] = Relationship(back_populates="deck")

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru


class Flashcard(SQLModel, table=True):
    """Single flashcard (question-answer pair)."""

    __tablename__ = "flashcards"

    id: Optional[int] = Field(default=None, primary_key=True)
    deck_id: int = Field(foreign_key="flashcard_decks.id", index=True)

    # Content
    front_ru: str = Field(max_length=1000, description="Question/term")
    front_tj: str = Field(max_length=1000)
    back_ru: str = Field(max_length=2000, description="Answer/definition")
    back_tj: str = Field(max_length=2000)

    # Media
    front_image_url: Optional[str] = Field(default=None, max_length=500)
    back_image_url: Optional[str] = Field(default=None, max_length=500)

    # Settings
    sort_order: int = Field(default=0)
    hint_ru: Optional[str] = Field(default=None, max_length=500)
    hint_tj: Optional[str] = Field(default=None, max_length=500)

    # Status
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    deck: Optional[FlashcardDeck] = Relationship(back_populates="cards")

    def get_front(self, lang: str = "ru") -> str:
        if lang == "tj" and self.front_tj:
            return self.front_tj
        return self.front_ru

    def get_back(self, lang: str = "ru") -> str:
        if lang == "tj" and self.back_tj:
            return self.back_tj
        return self.back_ru


class FlashcardProgress(SQLModel, table=True):
    """User's progress on a flashcard (spaced repetition)."""

    __tablename__ = "flashcard_progress"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    card_id: int = Field(foreign_key="flashcards.id", index=True)

    # SM-2 Algorithm fields
    easiness_factor: float = Field(default=2.5, description="EF factor for SM-2")
    interval_days: int = Field(default=1, description="Days until next review")
    repetitions: int = Field(default=0, description="Successful repetitions")

    # Stats
    times_seen: int = Field(default=0)
    times_correct: int = Field(default=0)
    times_incorrect: int = Field(default=0)

    # Scheduling
    last_reviewed_at: Optional[datetime] = Field(default=None)
    next_review_at: Optional[datetime] = Field(default=None)

    # Status
    is_learned: bool = Field(default=False, description="Considered mastered")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class FlashcardStudySession(SQLModel, table=True):
    """Study session for analytics."""

    __tablename__ = "flashcard_study_sessions"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    deck_id: int = Field(foreign_key="flashcard_decks.id", index=True)

    # Stats
    cards_studied: int = Field(default=0)
    cards_correct: int = Field(default=0)
    cards_incorrect: int = Field(default=0)
    duration_seconds: int = Field(default=0)

    # Timestamps
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)


# ============ Daily Challenge ============

class DailyChallenge(SQLModel, table=True):
    """Daily challenge - set of questions for a specific day."""

    __tablename__ = "daily_challenges"

    id: Optional[int] = Field(default=None, primary_key=True)
    challenge_date: date = Field(unique=True, index=True)

    # Content
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)

    # Settings
    questions_json: str = Field(description="JSON array of question objects")
    time_limit_seconds: Optional[int] = Field(default=300, description="5 minutes default")
    points_reward: int = Field(default=10)
    bonus_points_perfect: int = Field(default=5, description="Bonus for 100% score")

    # Targeting
    target_roles: Optional[str] = Field(default=None, description="JSON array of role IDs")

    # Stats
    attempts_count: int = Field(default=0)
    completions_count: int = Field(default=0)
    avg_score: float = Field(default=0.0)

    # Status
    is_active: bool = Field(default=True)
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru


class DailyChallengeAttempt(SQLModel, table=True):
    """User's attempt at daily challenge."""

    __tablename__ = "daily_challenge_attempts"

    id: Optional[int] = Field(default=None, primary_key=True)
    challenge_id: int = Field(foreign_key="daily_challenges.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Results
    answers_json: str = Field(description="JSON array of user answers")
    score: int = Field(default=0, description="Correct answers count")
    total_questions: int = Field(default=5)
    score_percent: float = Field(default=0.0)
    points_earned: int = Field(default=0)
    time_spent_seconds: int = Field(default=0)

    # Status
    is_completed: bool = Field(default=False)
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)


class UserStreak(SQLModel, table=True):
    """User's daily challenge streak."""

    __tablename__ = "user_streaks"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)

    # Streak info
    current_streak: int = Field(default=0)
    longest_streak: int = Field(default=0)
    last_activity_date: Optional[date] = Field(default=None)

    # Stats
    total_challenges_completed: int = Field(default=0)
    total_points_earned: int = Field(default=0)

    # Timestamps
    streak_started_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


# ============ Tip of the Day ============

class TipOfTheDay(SQLModel, table=True):
    """Short daily tips/advice."""

    __tablename__ = "tips_of_the_day"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Content
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    content_ru: str = Field(max_length=1000)
    content_tj: str = Field(max_length=1000)

    # Media
    icon: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=500)

    # Categorization
    category: Optional[str] = Field(default=None, max_length=100)
    tags: Optional[str] = Field(default=None, description="JSON array of tags")

    # Scheduling
    scheduled_date: Optional[date] = Field(default=None, index=True, description="Specific date to show")
    priority: int = Field(default=0, description="Higher = shown first")

    # Targeting
    target_roles: Optional[str] = Field(default=None, description="JSON array of role IDs")

    # Stats
    views_count: int = Field(default=0)
    saves_count: int = Field(default=0)

    # Status
    is_active: bool = Field(default=True)
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru

    def get_content(self, lang: str = "ru") -> str:
        if lang == "tj" and self.content_tj:
            return self.content_tj
        return self.content_ru


class SavedTip(SQLModel, table=True):
    """User's saved tips."""

    __tablename__ = "saved_tips"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    tip_id: int = Field(foreign_key="tips_of_the_day.id", index=True)
    saved_at: datetime = Field(default_factory=utc_now)


# ============ Micro Lessons ============

class MicroLessonStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class MicroLesson(SQLModel, table=True):
    """Short 1-3 minute lessons."""

    __tablename__ = "micro_lessons"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Content
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)

    # Main content
    content_type: str = Field(max_length=20, description="video, text, infographic")
    content_ru: Optional[str] = Field(default=None, description="Text/HTML content")
    content_tj: Optional[str] = Field(default=None)
    video_url: Optional[str] = Field(default=None, max_length=500)
    image_url: Optional[str] = Field(default=None, max_length=500)
    thumbnail_url: Optional[str] = Field(default=None, max_length=500)

    # Settings
    duration_seconds: int = Field(default=60, description="Estimated duration")
    estimated_minutes: int = Field(default=1)

    # Quick quiz (optional)
    has_quiz: bool = Field(default=False)
    quiz_questions_json: Optional[str] = Field(default=None, description="JSON array of questions")

    # Linking
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    category: Optional[str] = Field(default=None, max_length=100)
    tags: Optional[str] = Field(default=None, description="JSON array of tags")

    # Targeting
    target_roles: Optional[str] = Field(default=None, description="JSON array of role IDs")
    is_public: bool = Field(default=True)

    # Scheduling
    scheduled_date: Optional[date] = Field(default=None, index=True)

    # Stats
    views_count: int = Field(default=0)
    completions_count: int = Field(default=0)
    avg_quiz_score: float = Field(default=0.0)

    # Status
    status: MicroLessonStatus = Field(default=MicroLessonStatus.DRAFT)
    published_at: Optional[datetime] = Field(default=None)
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def get_title(self, lang: str = "ru") -> str:
        if lang == "tj" and self.title_tj:
            return self.title_tj
        return self.title_ru


class MicroLessonProgress(SQLModel, table=True):
    """User's progress on micro lessons."""

    __tablename__ = "micro_lesson_progress"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    lesson_id: int = Field(foreign_key="micro_lessons.id", index=True)

    # Progress
    is_completed: bool = Field(default=False)
    watch_percent: int = Field(default=0, description="0-100")
    quiz_score: Optional[int] = Field(default=None)
    quiz_passed: bool = Field(default=False)

    # Timestamps
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)
