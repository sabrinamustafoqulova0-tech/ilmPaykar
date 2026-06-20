"""
AI Assistant models - conversations, messages, recommendations.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class AIMessageRole(str, Enum):
    """Message role in conversation."""
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class AIContentType(str, Enum):
    """Type of AI-generated content."""
    QUESTIONS = "questions"
    FLASHCARDS = "flashcards"
    SUMMARY = "summary"
    TRANSLATION = "translation"
    EXPLANATION = "explanation"


class RecommendationType(str, Enum):
    """Type of recommendation."""
    COURSE = "course"
    LEARNING_PATH = "learning_path"
    TOPIC = "topic"
    REVIEW = "review"


class AIConversation(SQLModel, table=True):
    """AI conversation session."""

    __tablename__ = "ai_conversations"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Context
    title: Optional[str] = Field(default=None, max_length=255)
    context_type: Optional[str] = Field(default=None, max_length=50, description="course, module, quiz, general")
    context_id: Optional[int] = Field(default=None, description="ID of course/module if contextual")

    # Language
    language: str = Field(default="ru", max_length=5)

    # Status
    is_active: bool = Field(default=True)
    message_count: int = Field(default=0)

    # Token usage
    total_tokens: int = Field(default=0)
    prompt_tokens: int = Field(default=0)
    completion_tokens: int = Field(default=0)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    last_message_at: Optional[datetime] = Field(default=None)


class AIMessage(SQLModel, table=True):
    """Message in AI conversation."""

    __tablename__ = "ai_messages"

    id: Optional[int] = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="ai_conversations.id", index=True)

    # Message
    role: AIMessageRole = Field(default=AIMessageRole.USER)
    content: str = Field(max_length=10000)

    # Token usage (for assistant messages)
    tokens: Optional[int] = Field(default=None)
    model: Optional[str] = Field(default=None, max_length=50)

    # Feedback
    rating: Optional[int] = Field(default=None, description="1-5 user rating")
    helpful: Optional[bool] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)


class AIGeneratedContent(SQLModel, table=True):
    """AI-generated content for courses."""

    __tablename__ = "ai_generated_content"

    id: Optional[int] = Field(default=None, primary_key=True)
    created_by: int = Field(foreign_key="users.id", index=True)

    # Type
    content_type: AIContentType = Field(index=True)

    # Source
    source_text: Optional[str] = Field(default=None, max_length=10000, description="Original text for processing")
    source_course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    source_module_id: Optional[int] = Field(default=None)

    # Generated content
    generated_json: str = Field(description="JSON array of generated items")
    item_count: int = Field(default=0)

    # Language
    source_language: str = Field(default="ru", max_length=5)
    target_language: Optional[str] = Field(default=None, max_length=5, description="For translations")

    # Status
    is_approved: bool = Field(default=False)
    approved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    approved_at: Optional[datetime] = Field(default=None)

    # Usage
    used_in_course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    used_in_quiz_id: Optional[int] = Field(default=None, foreign_key="quizzes.id")

    # Token usage
    tokens_used: int = Field(default=0)
    model: Optional[str] = Field(default=None, max_length=50)

    created_at: datetime = Field(default_factory=utc_now)


class AIRecommendation(SQLModel, table=True):
    """Personalized recommendations for users."""

    __tablename__ = "ai_recommendations"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Recommendation
    recommendation_type: RecommendationType = Field(index=True)
    target_id: Optional[int] = Field(default=None, description="ID of course/path being recommended")

    # Content
    title_ru: str = Field(max_length=255)
    title_tj: Optional[str] = Field(default=None, max_length=255)
    reason_ru: str = Field(max_length=500, description="Why this is recommended")
    reason_tj: Optional[str] = Field(default=None, max_length=500)

    # Scoring
    score: float = Field(default=0.0, description="Relevance score 0-1")
    priority: int = Field(default=0, description="Display order")

    # Status
    is_active: bool = Field(default=True)
    shown: bool = Field(default=False)
    clicked: bool = Field(default=False)
    dismissed: bool = Field(default=False)

    # Generated by
    model: Optional[str] = Field(default=None, max_length=50)

    created_at: datetime = Field(default_factory=utc_now)
    expires_at: Optional[datetime] = Field(default=None)


class AITopicAnalytics(SQLModel, table=True):
    """Analytics on frequently asked topics."""

    __tablename__ = "ai_topic_analytics"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Topic
    topic: str = Field(max_length=255, index=True)
    category: Optional[str] = Field(default=None, max_length=100)

    # Stats
    question_count: int = Field(default=0)
    unique_users: int = Field(default=0)
    avg_satisfaction: Optional[float] = Field(default=None)

    # Related content
    related_course_ids_json: Optional[str] = Field(default=None, description="JSON array of course IDs")
    suggested_improvement: Optional[str] = Field(default=None, max_length=1000)

    # Period
    period_start: datetime = Field(index=True)
    period_end: datetime

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AIUsageStats(SQLModel, table=True):
    """AI usage statistics per user/day."""

    __tablename__ = "ai_usage_stats"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    date: datetime = Field(index=True)

    # Counts
    conversations_started: int = Field(default=0)
    messages_sent: int = Field(default=0)
    content_generated: int = Field(default=0)

    # Tokens
    total_tokens: int = Field(default=0)
    prompt_tokens: int = Field(default=0)
    completion_tokens: int = Field(default=0)

    # Quality
    avg_rating: Optional[float] = Field(default=None)
    helpful_count: int = Field(default=0)
    not_helpful_count: int = Field(default=0)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
