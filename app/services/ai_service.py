"""
AI Assistant service - OpenAI integration.
"""

import json
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from sqlmodel import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils.datetime_utils import utc_now
from app.models.ai_assistant import (
    AIConversation, AIMessage, AIGeneratedContent,
    AIRecommendation, AITopicAnalytics, AIUsageStats,
    AIMessageRole, AIContentType, RecommendationType
)
from app.schemas.ai_assistant import (
    ChatRequest, ChatResponse, ChatMessage,
    GenerateQuestionsRequest, GeneratedQuestion, GenerateQuestionsResponse,
    GenerateFlashcardsRequest, GeneratedFlashcard, GenerateFlashcardsResponse,
    SummarizeRequest, SummarizeResponse,
    TranslateRequest, TranslateResponse,
    ExplainRequest, ExplainResponse,
    PersonalizedRecommendations, AIAnalyticsSummary, AIQuotaStatus
)
from app.core.config import settings


# System prompts
SYSTEM_PROMPTS = {
    "ru": """Ты — AI-помощник корпоративной платформы обучения Paykar ILM.
Помогай сотрудникам с вопросами по обучению, курсам и профессиональному развитию.
Отвечай кратко, по существу, дружелюбно.
Если не знаешь ответа, честно скажи об этом и предложи обратиться к поддержке.""",

    "tj": """Ту — ёрдамчии AI платформаи таълимии корпоративии Paykar ILM.
Ба кормандон дар саволҳо оид ба омӯзиш, курсҳо ва рушди касбӣ кӯмак кун.
Мухтасар, аз рӯи моҳият, дӯстона ҷавоб деҳ.
Агар ҷавобро надонӣ, ростқавлона гӯй ва пешниҳод кун, ки ба дастгирӣ муроҷиат кунанд."""
}

GENERATION_PROMPTS = {
    "questions": """Generate {count} quiz questions based on the following text.
For each question provide:
- question text
- question_type: single_choice, multiple_choice, or true_false
- 4 options for choice questions (2 for true_false)
- correct answer indices (0-based)
- brief explanation

Difficulty level: {difficulty}
Language: {language}

Text:
{text}

Return JSON array of questions.""",

    "flashcards": """Create {count} flashcards based on the following text.
Each flashcard should have:
- front: question or term
- back: answer or definition
- hint: optional hint

Focus on key concepts and important facts.
Language: {language}

Text:
{text}

Return JSON array of flashcards.""",

    "summary": """Summarize the following text in {style} format.
Maximum length: {max_length} words.
Language: {language}

If style is "bullet" - use bullet points.
If style is "paragraph" - use flowing paragraphs.
If style is "key_points" - extract main points only.

Text:
{text}

Return the summary and optionally a list of key points.""",

    "translate": """Translate the following text from {source} to {target}.
Preserve formatting and structure.
Keep technical terms accurate.

Text:
{text}

Return only the translated text.""",

    "explain": """Explain the following concept at {level} level.
Language: {language}

Concept: {concept}
{context}

Provide:
- Clear explanation
- 2-3 examples if helpful
- Related topics to explore

Level guidelines:
- simple: for beginners, use analogies
- detailed: comprehensive with nuances
- expert: technical depth"""
}


class AIService:
    """AI Assistant service."""

    # Daily limits
    DAILY_MESSAGE_LIMIT = 50
    DAILY_TOKEN_LIMIT = 50000

    def __init__(self, db: AsyncSession):
        self.db = db
        self._client = None

    @property
    def client(self):
        """Lazy load OpenAI client."""
        if self._client is None:
            try:
                from openai import AsyncOpenAI
                self._client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
            except ImportError:
                raise ImportError("openai package is required. Install with: pip install openai")
        return self._client

    # ============ Chat ============

    async def chat(
        self,
        user_id: int,
        request: ChatRequest
    ) -> ChatResponse:
        """Send message to AI assistant."""
        # Check quota
        quota = await self.get_quota_status(user_id)
        if not quota.can_use:
            raise ValueError("Daily AI usage limit reached. Try again tomorrow.")

        # Get or create conversation
        if request.conversation_id:
            conversation = await self._get_conversation(request.conversation_id, user_id)
        else:
            conversation = await self._create_conversation(
                user_id=user_id,
                context_type=request.context_type,
                context_id=request.context_id,
                language=request.language
            )

        # Get conversation history
        history = await self._get_conversation_history(conversation.id)

        # Build messages for API
        messages = [
            {"role": "system", "content": SYSTEM_PROMPTS.get(request.language, SYSTEM_PROMPTS["ru"])}
        ]

        # Add context if available
        if conversation.context_type and conversation.context_id:
            context_info = await self._get_context_info(
                conversation.context_type,
                conversation.context_id
            )
            if context_info:
                messages.append({"role": "system", "content": f"Current context: {context_info}"})

        # Add history
        for msg in history[-10:]:  # Last 10 messages
            messages.append({"role": msg.role.value, "content": msg.content})

        # Add current message
        messages.append({"role": "user", "content": request.message})

        # Call OpenAI
        response = await self.client.chat.completions.create(
            model=settings.OPENAI_MODEL or "gpt-4o-mini",
            messages=messages,
            max_tokens=1000,
            temperature=0.7
        )

        assistant_message = response.choices[0].message.content
        tokens_used = response.usage.total_tokens

        # Save messages
        await self._save_message(conversation.id, AIMessageRole.USER, request.message)
        await self._save_message(
            conversation.id,
            AIMessageRole.ASSISTANT,
            assistant_message,
            tokens=tokens_used,
            model=response.model
        )

        # Update conversation
        conversation.message_count += 2
        conversation.total_tokens += tokens_used
        conversation.prompt_tokens += response.usage.prompt_tokens
        conversation.completion_tokens += response.usage.completion_tokens
        conversation.last_message_at = utc_now()
        conversation.updated_at = utc_now()

        # Auto-generate title if first exchange
        if conversation.message_count == 2 and not conversation.title:
            conversation.title = request.message[:100]

        self.db.add(conversation)

        # Update usage stats
        await self._update_usage_stats(user_id, messages_sent=1, tokens=tokens_used)

        await self.db.commit()

        return ChatResponse(
            conversation_id=conversation.id,
            message=assistant_message,
            tokens_used=tokens_used,
            suggested_actions=self._extract_actions(assistant_message)
        )

    async def _create_conversation(
        self,
        user_id: int,
        context_type: Optional[str] = None,
        context_id: Optional[int] = None,
        language: str = "ru"
    ) -> AIConversation:
        """Create new conversation."""
        conversation = AIConversation(
            user_id=user_id,
            context_type=context_type,
            context_id=context_id,
            language=language
        )
        self.db.add(conversation)
        await self.db.flush()
        return conversation

    async def _get_conversation(self, conversation_id: int, user_id: int) -> AIConversation:
        """Get conversation by ID."""
        result = await self.db.execute(
            select(AIConversation).where(
                AIConversation.id == conversation_id,
                AIConversation.user_id == user_id
            )
        )
        conversation = result.scalar_one_or_none()
        if not conversation:
            raise ValueError("Conversation not found")
        return conversation

    async def _get_conversation_history(self, conversation_id: int) -> List[AIMessage]:
        """Get conversation messages."""
        result = await self.db.execute(
            select(AIMessage)
            .where(AIMessage.conversation_id == conversation_id)
            .order_by(AIMessage.created_at)
        )
        return result.scalars().all()

    async def _save_message(
        self,
        conversation_id: int,
        role: AIMessageRole,
        content: str,
        tokens: Optional[int] = None,
        model: Optional[str] = None
    ) -> AIMessage:
        """Save message to database."""
        message = AIMessage(
            conversation_id=conversation_id,
            role=role,
            content=content,
            tokens=tokens,
            model=model
        )
        self.db.add(message)
        await self.db.flush()
        return message

    async def _get_context_info(self, context_type: str, context_id: int) -> Optional[str]:
        """Get context information for conversation."""
        # TODO: Implement context lookup for courses, modules, etc.
        return None

    def _extract_actions(self, message: str) -> Optional[List[str]]:
        """Extract suggested actions from response."""
        # Simple extraction - could be enhanced with AI
        actions = []
        if "курс" in message.lower():
            actions.append("browse_courses")
        if "тест" in message.lower():
            actions.append("take_quiz")
        if "вопрос" in message.lower():
            actions.append("ask_support")
        return actions if actions else None

    async def get_conversations(
        self,
        user_id: int,
        skip: int = 0,
        limit: int = 20
    ) -> List[AIConversation]:
        """Get user's conversations."""
        result = await self.db.execute(
            select(AIConversation)
            .where(AIConversation.user_id == user_id, AIConversation.is_active == True)
            .order_by(AIConversation.last_message_at.desc())
            .offset(skip)
            .limit(limit)
        )
        return result.scalars().all()

    async def get_conversation_detail(
        self,
        conversation_id: int,
        user_id: int
    ) -> Dict[str, Any]:
        """Get conversation with messages."""
        conversation = await self._get_conversation(conversation_id, user_id)
        messages = await self._get_conversation_history(conversation_id)
        return {
            "conversation": conversation,
            "messages": messages
        }

    async def rate_message(
        self,
        message_id: int,
        user_id: int,
        rating: Optional[int] = None,
        helpful: Optional[bool] = None
    ) -> AIMessage:
        """Rate AI message."""
        result = await self.db.execute(
            select(AIMessage)
            .join(AIConversation)
            .where(
                AIMessage.id == message_id,
                AIConversation.user_id == user_id
            )
        )
        message = result.scalar_one_or_none()
        if not message:
            raise ValueError("Message not found")

        if rating is not None:
            message.rating = rating
        if helpful is not None:
            message.helpful = helpful

        self.db.add(message)
        await self.db.commit()
        return message

    async def delete_conversation(self, conversation_id: int, user_id: int):
        """Delete/archive conversation."""
        conversation = await self._get_conversation(conversation_id, user_id)
        conversation.is_active = False
        conversation.updated_at = utc_now()
        self.db.add(conversation)
        await self.db.commit()

    # ============ Content Generation ============

    async def generate_questions(
        self,
        user_id: int,
        request: GenerateQuestionsRequest
    ) -> GenerateQuestionsResponse:
        """Generate quiz questions from text."""
        prompt = GENERATION_PROMPTS["questions"].format(
            count=request.count,
            difficulty=request.difficulty,
            language=request.language,
            text=request.text
        )

        response = await self.client.chat.completions.create(
            model=settings.OPENAI_MODEL or "gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You are a quiz question generator. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=2000,
            temperature=0.7,
            response_format={"type": "json_object"}
        )

        content = response.choices[0].message.content
        tokens_used = response.usage.total_tokens

        # Parse questions
        try:
            data = json.loads(content)
            questions_data = data.get("questions", data) if isinstance(data, dict) else data
        except json.JSONDecodeError:
            questions_data = []

        questions = [GeneratedQuestion(**q) for q in questions_data]

        # Save to database
        generated = AIGeneratedContent(
            created_by=user_id,
            content_type=AIContentType.QUESTIONS,
            source_text=request.text[:5000],
            source_course_id=request.course_id,
            generated_json=json.dumps(questions_data),
            item_count=len(questions),
            source_language=request.language,
            tokens_used=tokens_used,
            model=response.model
        )
        self.db.add(generated)
        await self.db.commit()
        await self.db.refresh(generated)

        await self._update_usage_stats(user_id, content_generated=1, tokens=tokens_used)

        return GenerateQuestionsResponse(
            content_id=generated.id,
            questions=questions,
            tokens_used=tokens_used
        )

    async def generate_flashcards(
        self,
        user_id: int,
        request: GenerateFlashcardsRequest
    ) -> GenerateFlashcardsResponse:
        """Generate flashcards from text."""
        prompt = GENERATION_PROMPTS["flashcards"].format(
            count=request.count,
            language=request.language,
            text=request.text
        )

        response = await self.client.chat.completions.create(
            model=settings.OPENAI_MODEL or "gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You are a flashcard creator. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=2000,
            temperature=0.7,
            response_format={"type": "json_object"}
        )

        content = response.choices[0].message.content
        tokens_used = response.usage.total_tokens

        try:
            data = json.loads(content)
            flashcards_data = data.get("flashcards", data) if isinstance(data, dict) else data
        except json.JSONDecodeError:
            flashcards_data = []

        flashcards = [GeneratedFlashcard(**f) for f in flashcards_data]

        # Save to database
        generated = AIGeneratedContent(
            created_by=user_id,
            content_type=AIContentType.FLASHCARDS,
            source_text=request.text[:5000],
            source_course_id=request.course_id,
            generated_json=json.dumps(flashcards_data),
            item_count=len(flashcards),
            source_language=request.language,
            tokens_used=tokens_used,
            model=response.model
        )
        self.db.add(generated)
        await self.db.commit()
        await self.db.refresh(generated)

        await self._update_usage_stats(user_id, content_generated=1, tokens=tokens_used)

        return GenerateFlashcardsResponse(
            content_id=generated.id,
            flashcards=flashcards,
            tokens_used=tokens_used
        )

    async def summarize_text(
        self,
        user_id: int,
        request: SummarizeRequest
    ) -> SummarizeResponse:
        """Summarize text."""
        prompt = GENERATION_PROMPTS["summary"].format(
            style=request.style,
            max_length=request.max_length,
            language=request.language,
            text=request.text
        )

        response = await self.client.chat.completions.create(
            model=settings.OPENAI_MODEL or "gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You are a text summarizer."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=1000,
            temperature=0.5
        )

        summary = response.choices[0].message.content
        tokens_used = response.usage.total_tokens

        # Extract key points if bullet style
        key_points = None
        if request.style == "key_points":
            key_points = [line.strip("- ").strip() for line in summary.split("\n") if line.strip()]

        await self._update_usage_stats(user_id, tokens=tokens_used)

        return SummarizeResponse(
            summary=summary,
            key_points=key_points,
            word_count=len(summary.split()),
            tokens_used=tokens_used
        )

    async def translate_text(
        self,
        user_id: int,
        request: TranslateRequest
    ) -> TranslateResponse:
        """Translate text."""
        lang_names = {"ru": "Russian", "tj": "Tajik", "en": "English"}
        prompt = GENERATION_PROMPTS["translate"].format(
            source=lang_names.get(request.source_language, request.source_language),
            target=lang_names.get(request.target_language, request.target_language),
            text=request.text
        )

        response = await self.client.chat.completions.create(
            model=settings.OPENAI_MODEL or "gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You are a professional translator."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=2000,
            temperature=0.3
        )

        translated = response.choices[0].message.content
        tokens_used = response.usage.total_tokens

        # Save translation
        generated = AIGeneratedContent(
            created_by=user_id,
            content_type=AIContentType.TRANSLATION,
            source_text=request.text[:5000],
            generated_json=json.dumps({"translated": translated}),
            item_count=1,
            source_language=request.source_language,
            target_language=request.target_language,
            tokens_used=tokens_used,
            model=response.model
        )
        self.db.add(generated)
        await self.db.commit()

        await self._update_usage_stats(user_id, content_generated=1, tokens=tokens_used)

        return TranslateResponse(
            translated_text=translated,
            tokens_used=tokens_used
        )

    async def explain_concept(
        self,
        user_id: int,
        request: ExplainRequest
    ) -> ExplainResponse:
        """Explain a concept."""
        context_str = f"\nContext: {request.context}" if request.context else ""
        prompt = GENERATION_PROMPTS["explain"].format(
            level=request.level,
            language=request.language,
            concept=request.concept,
            context=context_str
        )

        response = await self.client.chat.completions.create(
            model=settings.OPENAI_MODEL or "gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You are an expert educator."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=1500,
            temperature=0.7
        )

        explanation = response.choices[0].message.content
        tokens_used = response.usage.total_tokens

        await self._update_usage_stats(user_id, tokens=tokens_used)

        return ExplainResponse(
            explanation=explanation,
            examples=None,  # Could parse from response
            related_topics=None,
            tokens_used=tokens_used
        )

    # ============ Generated Content Management ============

    async def get_generated_content(
        self,
        user_id: int,
        content_type: Optional[AIContentType] = None,
        skip: int = 0,
        limit: int = 20
    ) -> List[AIGeneratedContent]:
        """Get user's generated content."""
        query = select(AIGeneratedContent).where(AIGeneratedContent.created_by == user_id)

        if content_type:
            query = query.where(AIGeneratedContent.content_type == content_type)

        query = query.order_by(AIGeneratedContent.created_at.desc()).offset(skip).limit(limit)

        result = await self.db.execute(query)
        return result.scalars().all()

    async def approve_content(
        self,
        content_id: int,
        admin_id: int,
        target_course_id: Optional[int] = None,
        target_quiz_id: Optional[int] = None
    ) -> AIGeneratedContent:
        """Approve generated content for use."""
        result = await self.db.execute(
            select(AIGeneratedContent).where(AIGeneratedContent.id == content_id)
        )
        content = result.scalar_one_or_none()
        if not content:
            raise ValueError("Content not found")

        content.is_approved = True
        content.approved_by = admin_id
        content.approved_at = utc_now()
        content.used_in_course_id = target_course_id
        content.used_in_quiz_id = target_quiz_id

        self.db.add(content)
        await self.db.commit()
        return content

    # ============ Recommendations ============

    async def get_recommendations(
        self,
        user_id: int,
        language: str = "ru"
    ) -> PersonalizedRecommendations:
        """Get personalized recommendations for user."""
        result = await self.db.execute(
            select(AIRecommendation)
            .where(
                AIRecommendation.user_id == user_id,
                AIRecommendation.is_active == True,
                AIRecommendation.dismissed == False
            )
            .order_by(AIRecommendation.priority.desc(), AIRecommendation.score.desc())
        )
        recommendations = result.scalars().all()

        courses = []
        paths = []
        reviews = []

        for rec in recommendations:
            rec_data = {
                "id": rec.id,
                "recommendation_type": rec.recommendation_type,
                "target_id": rec.target_id,
                "title": rec.title_tj if language == "tj" and rec.title_tj else rec.title_ru,
                "reason": rec.reason_tj if language == "tj" and rec.reason_tj else rec.reason_ru,
                "score": rec.score,
                "priority": rec.priority,
                "created_at": rec.created_at
            }

            if rec.recommendation_type == RecommendationType.COURSE:
                courses.append(rec_data)
            elif rec.recommendation_type == RecommendationType.LEARNING_PATH:
                paths.append(rec_data)
            elif rec.recommendation_type == RecommendationType.REVIEW:
                reviews.append(rec_data)

        return PersonalizedRecommendations(
            courses=courses[:5],
            learning_paths=paths[:3],
            topics_to_review=reviews[:5],
            generated_at=utc_now()
        )

    async def dismiss_recommendation(self, recommendation_id: int, user_id: int):
        """Dismiss a recommendation."""
        result = await self.db.execute(
            select(AIRecommendation).where(
                AIRecommendation.id == recommendation_id,
                AIRecommendation.user_id == user_id
            )
        )
        rec = result.scalar_one_or_none()
        if rec:
            rec.dismissed = True
            self.db.add(rec)
            await self.db.commit()

    # ============ Analytics ============

    async def get_topic_analytics(
        self,
        days: int = 30,
        limit: int = 20
    ) -> List[AITopicAnalytics]:
        """Get popular topics analytics (admin)."""
        since = utc_now() - timedelta(days=days)
        result = await self.db.execute(
            select(AITopicAnalytics)
            .where(AITopicAnalytics.period_start >= since)
            .order_by(AITopicAnalytics.question_count.desc())
            .limit(limit)
        )
        return result.scalars().all()

    async def get_analytics_summary(self, days: int = 30) -> AIAnalyticsSummary:
        """Get AI usage analytics summary (admin)."""
        since = utc_now() - timedelta(days=days)

        # Aggregate stats
        result = await self.db.execute(
            select(
                func.sum(AIUsageStats.conversations_started),
                func.sum(AIUsageStats.messages_sent),
                func.sum(AIUsageStats.content_generated),
                func.sum(AIUsageStats.total_tokens),
                func.avg(AIUsageStats.avg_rating)
            ).where(AIUsageStats.date >= since)
        )
        row = result.first()

        # Daily breakdown
        daily_result = await self.db.execute(
            select(AIUsageStats)
            .where(AIUsageStats.date >= since)
            .order_by(AIUsageStats.date.desc())
            .limit(30)
        )
        daily_stats = daily_result.scalars().all()

        # Popular topics
        topics = await self.get_topic_analytics(days, 10)

        return AIAnalyticsSummary(
            total_conversations=row[0] or 0,
            total_messages=row[1] or 0,
            total_content_generated=row[2] or 0,
            total_tokens_used=row[3] or 0,
            avg_satisfaction=row[4],
            popular_topics=topics,
            usage_by_day=daily_stats
        )

    # ============ Quota ============

    async def get_quota_status(self, user_id: int) -> AIQuotaStatus:
        """Get user's AI usage quota status."""
        today = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
        tomorrow = today + timedelta(days=1)

        result = await self.db.execute(
            select(AIUsageStats).where(
                AIUsageStats.user_id == user_id,
                AIUsageStats.date >= today,
                AIUsageStats.date < tomorrow
            )
        )
        stats = result.scalar_one_or_none()

        messages_used = stats.messages_sent if stats else 0
        tokens_used = stats.total_tokens if stats else 0

        return AIQuotaStatus(
            daily_messages_used=messages_used,
            daily_messages_limit=self.DAILY_MESSAGE_LIMIT,
            daily_tokens_used=tokens_used,
            daily_tokens_limit=self.DAILY_TOKEN_LIMIT,
            can_use=messages_used < self.DAILY_MESSAGE_LIMIT and tokens_used < self.DAILY_TOKEN_LIMIT,
            resets_at=tomorrow
        )

    async def _update_usage_stats(
        self,
        user_id: int,
        messages_sent: int = 0,
        content_generated: int = 0,
        tokens: int = 0
    ):
        """Update daily usage stats."""
        today = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)

        result = await self.db.execute(
            select(AIUsageStats).where(
                AIUsageStats.user_id == user_id,
                AIUsageStats.date >= today
            )
        )
        stats = result.scalar_one_or_none()

        if stats:
            if messages_sent:
                stats.messages_sent += messages_sent
                stats.conversations_started += 1 if messages_sent else 0
            if content_generated:
                stats.content_generated += content_generated
            if tokens:
                stats.total_tokens += tokens
            stats.updated_at = utc_now()
        else:
            stats = AIUsageStats(
                user_id=user_id,
                date=today,
                conversations_started=1 if messages_sent else 0,
                messages_sent=messages_sent,
                content_generated=content_generated,
                total_tokens=tokens
            )

        self.db.add(stats)
        await self.db.flush()
