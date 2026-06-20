"""
Microlearning schemas.
"""

import json

from pydantic import BaseModel, Field, field_validator
from datetime import datetime, date
from typing import Optional, List
from app.models.microlearning import MicroLessonStatus


# ============ Flashcard Schemas ============

class FlashcardDeckBase(BaseModel):
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    course_id: Optional[int] = None
    category: Optional[str] = Field(default=None, max_length=100)
    tags: Optional[List[str]] = None
    estimated_minutes: int = Field(default=5)
    difficulty: int = Field(default=1, ge=1, le=3)

    @field_validator("tags", mode="before")
    @classmethod
    def parse_tags(cls, value):
        if isinstance(value, str):
            return json.loads(value)
        return value


class FlashcardDeckCreate(FlashcardDeckBase):
    target_roles: Optional[List[int]] = None
    is_public: bool = True


class FlashcardDeckUpdate(BaseModel):
    title_ru: Optional[str] = Field(default=None, max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    category: Optional[str] = Field(default=None, max_length=100)
    tags: Optional[List[str]] = None
    estimated_minutes: Optional[int] = None
    difficulty: Optional[int] = Field(default=None, ge=1, le=3)
    is_active: Optional[bool] = None


class FlashcardDeckRead(FlashcardDeckBase):
    id: int
    cards_count: int
    is_active: bool
    is_public: bool
    created_at: datetime

    class Config:
        from_attributes = True


class FlashcardDeckDetail(FlashcardDeckRead):
    cards: List["FlashcardWithProgress"]


class FlashcardBase(BaseModel):
    front_ru: str = Field(max_length=1000)
    front_tj: str = Field(max_length=1000)
    back_ru: str = Field(max_length=2000)
    back_tj: str = Field(max_length=2000)
    front_image_url: Optional[str] = Field(default=None, max_length=500)
    back_image_url: Optional[str] = Field(default=None, max_length=500)
    hint_ru: Optional[str] = Field(default=None, max_length=500)
    hint_tj: Optional[str] = Field(default=None, max_length=500)
    sort_order: int = Field(default=0)


class FlashcardCreate(FlashcardBase):
    pass


class FlashcardUpdate(BaseModel):
    front_ru: Optional[str] = Field(default=None, max_length=1000)
    front_tj: Optional[str] = Field(default=None, max_length=1000)
    back_ru: Optional[str] = Field(default=None, max_length=2000)
    back_tj: Optional[str] = Field(default=None, max_length=2000)
    front_image_url: Optional[str] = Field(default=None, max_length=500)
    back_image_url: Optional[str] = Field(default=None, max_length=500)
    hint_ru: Optional[str] = Field(default=None, max_length=500)
    hint_tj: Optional[str] = Field(default=None, max_length=500)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class FlashcardRead(FlashcardBase):
    id: int
    deck_id: int
    is_active: bool

    class Config:
        from_attributes = True


class FlashcardWithProgress(FlashcardRead):
    """Card with user's progress info."""
    easiness_factor: float = 2.5
    interval_days: int = 1
    times_seen: int = 0
    times_correct: int = 0
    is_learned: bool = False
    next_review_at: Optional[datetime] = None


class FlashcardAnswer(BaseModel):
    """User's answer to a flashcard."""
    card_id: int
    quality: int = Field(ge=0, le=5, description="0-5 rating: 0=blackout, 5=perfect")


class FlashcardStudyResult(BaseModel):
    """Result of a study session."""
    deck_id: int
    cards_studied: int
    cards_correct: int
    cards_incorrect: int
    duration_seconds: int


class FlashcardStats(BaseModel):
    """User's flashcard statistics."""
    total_decks: int
    total_cards: int
    cards_learned: int
    cards_in_progress: int
    cards_new: int
    current_streak: int
    total_study_sessions: int


# ============ Daily Challenge Schemas ============

class DailyChallengeQuestion(BaseModel):
    """Question in a daily challenge."""
    question_ru: str
    question_tj: str
    options_ru: List[str]
    options_tj: List[str]
    correct_index: int
    explanation_ru: Optional[str] = None
    explanation_tj: Optional[str] = None


class DailyChallengeCreate(BaseModel):
    challenge_date: date
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    questions: List[DailyChallengeQuestion]
    time_limit_seconds: int = Field(default=300)
    points_reward: int = Field(default=10)
    bonus_points_perfect: int = Field(default=5)
    target_roles: Optional[List[int]] = None


class DailyChallengeRead(BaseModel):
    id: int
    challenge_date: date
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    time_limit_seconds: int
    points_reward: int
    questions_count: int
    is_completed: bool = False
    user_score: Optional[int] = None

    class Config:
        from_attributes = True


class DailyChallengeDetail(BaseModel):
    """Full challenge with questions (for active challenge)."""
    id: int
    challenge_date: date
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    time_limit_seconds: int
    points_reward: int
    bonus_points_perfect: int
    questions: List[dict]  # Without correct_index for user
    questions_count: int
    is_completed: bool = False
    user_score: Optional[int] = None

    class Config:
        from_attributes = True


class DailyChallengeSubmit(BaseModel):
    """User's answers to daily challenge."""
    answers: List[int] = Field(description="Array of selected option indices")
    time_spent_seconds: int


class DailyChallengeResult(BaseModel):
    """Result of daily challenge attempt."""
    score: int
    total_questions: int
    score_percent: float
    points_earned: int
    is_perfect: bool
    correct_answers: List[int]  # Indices of correct answers
    streak_updated: bool
    new_streak: int


class UserStreakRead(BaseModel):
    current_streak: int
    longest_streak: int
    last_activity_date: Optional[date] = None
    total_challenges_completed: int
    total_points_earned: int

    class Config:
        from_attributes = True


class LeaderboardEntry(BaseModel):
    """Entry in leaderboard."""
    rank: int
    user_id: int
    user_name: str
    store_name: Optional[str] = None
    score: int
    challenges_completed: int
    current_streak: int


class LeaderboardResponse(BaseModel):
    """Leaderboard response."""
    period: str  # "day", "week", "month", "all"
    entries: List[LeaderboardEntry]
    my_rank: Optional[int] = None
    my_score: Optional[int] = None


# ============ Tip of the Day Schemas ============

class TipOfTheDayBase(BaseModel):
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    content_ru: str = Field(max_length=1000)
    content_tj: str = Field(max_length=1000)
    icon: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=500)
    category: Optional[str] = Field(default=None, max_length=100)
    tags: Optional[List[str]] = None

    @field_validator("tags", mode="before")
    @classmethod
    def parse_tags(cls, value):
        if isinstance(value, str):
            return json.loads(value)
        return value


class TipOfTheDayCreate(TipOfTheDayBase):
    scheduled_date: Optional[date] = None
    priority: int = Field(default=0)
    target_roles: Optional[List[int]] = None


class TipOfTheDayUpdate(BaseModel):
    title_ru: Optional[str] = Field(default=None, max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    content_ru: Optional[str] = Field(default=None, max_length=1000)
    content_tj: Optional[str] = Field(default=None, max_length=1000)
    icon: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=500)
    category: Optional[str] = Field(default=None, max_length=100)
    scheduled_date: Optional[date] = None
    priority: Optional[int] = None
    is_active: Optional[bool] = None


class TipOfTheDayRead(TipOfTheDayBase):
    id: int
    scheduled_date: Optional[date] = None
    views_count: int
    saves_count: int
    is_saved: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


# ============ Micro Lesson Schemas ============

class MicroLessonQuizQuestion(BaseModel):
    """Quiz question for micro lesson."""
    question_ru: str
    question_tj: str
    options_ru: List[str]
    options_tj: List[str]
    correct_index: int


class MicroLessonBase(BaseModel):
    title_ru: str = Field(max_length=255)
    title_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    content_type: str = Field(max_length=20)
    content_ru: Optional[str] = None
    content_tj: Optional[str] = None
    video_url: Optional[str] = Field(default=None, max_length=500)
    image_url: Optional[str] = Field(default=None, max_length=500)
    thumbnail_url: Optional[str] = Field(default=None, max_length=500)
    duration_seconds: int = Field(default=60)
    category: Optional[str] = Field(default=None, max_length=100)
    tags: Optional[List[str]] = None

    @field_validator("tags", mode="before")
    @classmethod
    def parse_tags(cls, value):
        if isinstance(value, str):
            return json.loads(value)
        return value


class MicroLessonCreate(MicroLessonBase):
    course_id: Optional[int] = None
    has_quiz: bool = False
    quiz_questions: Optional[List[MicroLessonQuizQuestion]] = None
    target_roles: Optional[List[int]] = None
    is_public: bool = True
    scheduled_date: Optional[date] = None
    publish_now: bool = False


class MicroLessonUpdate(BaseModel):
    title_ru: Optional[str] = Field(default=None, max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)
    content_ru: Optional[str] = None
    content_tj: Optional[str] = None
    video_url: Optional[str] = Field(default=None, max_length=500)
    image_url: Optional[str] = Field(default=None, max_length=500)
    thumbnail_url: Optional[str] = Field(default=None, max_length=500)
    duration_seconds: Optional[int] = None
    category: Optional[str] = Field(default=None, max_length=100)
    has_quiz: Optional[bool] = None
    quiz_questions: Optional[List[MicroLessonQuizQuestion]] = None
    scheduled_date: Optional[date] = None


class MicroLessonListItem(BaseModel):
    id: int
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    thumbnail_url: Optional[str] = None
    content_type: str
    duration_seconds: int
    estimated_minutes: int
    has_quiz: bool
    status: MicroLessonStatus
    views_count: int
    completions_count: int
    is_completed: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class MicroLessonDetail(MicroLessonBase):
    id: int
    has_quiz: bool
    quiz_questions: Optional[List[dict]] = None  # Without correct_index for user
    status: MicroLessonStatus
    views_count: int
    completions_count: int
    is_completed: bool = False
    watch_percent: int = 0
    quiz_score: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class MicroLessonProgress(BaseModel):
    """Progress update for micro lesson."""
    watch_percent: int = Field(ge=0, le=100)


class MicroLessonQuizSubmit(BaseModel):
    """Quiz answers for micro lesson."""
    answers: List[int] = Field(description="Array of selected option indices")


class MicroLessonCompleteResult(BaseModel):
    """Result of completing a micro lesson."""
    is_completed: bool
    quiz_score: Optional[int] = None
    quiz_passed: bool = False
    points_earned: int = 0


FlashcardDeckDetail.model_rebuild()
