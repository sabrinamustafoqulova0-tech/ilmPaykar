"""
AI Assistant schemas.
"""

from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List, Dict, Any
from app.models.ai_assistant import (
    AIMessageRole, AIContentType, RecommendationType
)


# ============ Chat Schemas ============

class ChatMessage(BaseModel):
    """Single chat message."""
    role: AIMessageRole
    content: str


class ChatRequest(BaseModel):
    """Chat request."""
    message: str = Field(max_length=5000)
    conversation_id: Optional[int] = None
    context_type: Optional[str] = Field(default=None, max_length=50)
    context_id: Optional[int] = None
    language: str = Field(default="ru", max_length=5)


class ChatResponse(BaseModel):
    """Chat response."""
    conversation_id: int
    message: str
    tokens_used: int
    suggested_actions: Optional[List[str]] = None


class ConversationRead(BaseModel):
    """Conversation response."""
    id: int
    title: Optional[str] = None
    context_type: Optional[str] = None
    context_id: Optional[int] = None
    language: str
    message_count: int
    created_at: datetime
    last_message_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ConversationDetail(ConversationRead):
    """Conversation with messages."""
    messages: List["MessageRead"] = []


class MessageRead(BaseModel):
    """Message response."""
    id: int
    role: AIMessageRole
    content: str
    rating: Optional[int] = None
    helpful: Optional[bool] = None
    created_at: datetime

    class Config:
        from_attributes = True


class MessageFeedback(BaseModel):
    """Feedback on AI message."""
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    helpful: Optional[bool] = None


# ============ Content Generation Schemas ============

class GenerateQuestionsRequest(BaseModel):
    """Generate quiz questions."""
    text: str = Field(max_length=10000, description="Source text for questions")
    count: int = Field(default=5, ge=1, le=20)
    difficulty: str = Field(default="medium", description="easy, medium, hard")
    question_types: Optional[List[str]] = Field(
        default=None,
        description="single_choice, multiple_choice, true_false"
    )
    language: str = Field(default="ru")
    course_id: Optional[int] = None


class GeneratedQuestion(BaseModel):
    """Generated question."""
    question: str
    question_type: str
    options: List[str]
    correct_answers: List[int]
    explanation: Optional[str] = None
    difficulty: str


class GenerateQuestionsResponse(BaseModel):
    """Generated questions response."""
    content_id: int
    questions: List[GeneratedQuestion]
    tokens_used: int


class GenerateFlashcardsRequest(BaseModel):
    """Generate flashcards."""
    text: str = Field(max_length=10000)
    count: int = Field(default=10, ge=1, le=50)
    language: str = Field(default="ru")
    course_id: Optional[int] = None


class GeneratedFlashcard(BaseModel):
    """Generated flashcard."""
    front: str
    back: str
    hint: Optional[str] = None


class GenerateFlashcardsResponse(BaseModel):
    """Generated flashcards response."""
    content_id: int
    flashcards: List[GeneratedFlashcard]
    tokens_used: int


class SummarizeRequest(BaseModel):
    """Summarize text."""
    text: str = Field(max_length=20000)
    max_length: int = Field(default=500, ge=100, le=2000)
    style: str = Field(default="bullet", description="bullet, paragraph, key_points")
    language: str = Field(default="ru")


class SummarizeResponse(BaseModel):
    """Summary response."""
    summary: str
    key_points: Optional[List[str]] = None
    word_count: int
    tokens_used: int


class TranslateRequest(BaseModel):
    """Translate content."""
    text: str = Field(max_length=10000)
    source_language: str = Field(default="ru")
    target_language: str = Field(default="tj")
    preserve_formatting: bool = Field(default=True)


class TranslateResponse(BaseModel):
    """Translation response."""
    translated_text: str
    tokens_used: int


class ExplainRequest(BaseModel):
    """Explain concept."""
    concept: str = Field(max_length=500)
    context: Optional[str] = Field(default=None, max_length=2000)
    level: str = Field(default="simple", description="simple, detailed, expert")
    language: str = Field(default="ru")


class ExplainResponse(BaseModel):
    """Explanation response."""
    explanation: str
    examples: Optional[List[str]] = None
    related_topics: Optional[List[str]] = None
    tokens_used: int


# ============ Generated Content Schemas ============

class GeneratedContentRead(BaseModel):
    """Generated content response."""
    id: int
    content_type: AIContentType
    item_count: int
    source_language: str
    target_language: Optional[str] = None
    is_approved: bool
    tokens_used: int
    created_at: datetime

    class Config:
        from_attributes = True


class GeneratedContentDetail(GeneratedContentRead):
    """Generated content with items."""
    generated_json: str
    source_text: Optional[str] = None
    source_course_id: Optional[int] = None


class ApproveContentRequest(BaseModel):
    """Approve generated content."""
    target_course_id: Optional[int] = None
    target_quiz_id: Optional[int] = None


# ============ Recommendation Schemas ============

class RecommendationRead(BaseModel):
    """Recommendation response."""
    id: int
    recommendation_type: RecommendationType
    target_id: Optional[int] = None
    title: str
    reason: str
    score: float
    priority: int
    created_at: datetime

    class Config:
        from_attributes = True


class RecommendationAction(BaseModel):
    """User action on recommendation."""
    clicked: Optional[bool] = None
    dismissed: Optional[bool] = None


class PersonalizedRecommendations(BaseModel):
    """All recommendations for user."""
    courses: List[RecommendationRead] = []
    learning_paths: List[RecommendationRead] = []
    topics_to_review: List[RecommendationRead] = []
    generated_at: datetime


# ============ Analytics Schemas ============

class TopicAnalyticsRead(BaseModel):
    """Topic analytics response."""
    topic: str
    category: Optional[str] = None
    question_count: int
    unique_users: int
    avg_satisfaction: Optional[float] = None
    suggested_improvement: Optional[str] = None
    period_start: datetime
    period_end: datetime

    class Config:
        from_attributes = True


class AIUsageStatsRead(BaseModel):
    """Usage stats response."""
    date: datetime
    conversations_started: int
    messages_sent: int
    content_generated: int
    total_tokens: int
    avg_rating: Optional[float] = None

    class Config:
        from_attributes = True


class AIAnalyticsSummary(BaseModel):
    """AI analytics summary."""
    total_conversations: int
    total_messages: int
    total_content_generated: int
    total_tokens_used: int
    avg_satisfaction: Optional[float] = None
    popular_topics: List[TopicAnalyticsRead] = []
    usage_by_day: List[AIUsageStatsRead] = []


class AIQuotaStatus(BaseModel):
    """User AI quota status."""
    daily_messages_used: int
    daily_messages_limit: int
    daily_tokens_used: int
    daily_tokens_limit: int
    can_use: bool
    resets_at: datetime
