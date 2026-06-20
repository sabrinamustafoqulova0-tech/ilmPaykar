"""
AI Assistant API endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.ai_assistant import AIContentType
from app.services.ai_service import AIService
from app.schemas.ai_assistant import (
    ChatRequest, ChatResponse, ConversationRead, ConversationDetail,
    MessageRead, MessageFeedback,
    GenerateQuestionsRequest, GenerateQuestionsResponse,
    GenerateFlashcardsRequest, GenerateFlashcardsResponse,
    SummarizeRequest, SummarizeResponse,
    TranslateRequest, TranslateResponse,
    ExplainRequest, ExplainResponse,
    GeneratedContentRead, GeneratedContentDetail, ApproveContentRequest,
    RecommendationRead, PersonalizedRecommendations, RecommendationAction,
    TopicAnalyticsRead, AIAnalyticsSummary, AIQuotaStatus
)

router = APIRouter()


# ============ Chat Endpoints ============

@router.post("/chat", response_model=ChatResponse)
async def send_chat_message(
    request: ChatRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Send message to AI assistant."""
    service = AIService(db)
    try:
        return await service.chat(current_user.id, request)
    except ValueError as e:
        raise HTTPException(status_code=429, detail=str(e))
    except ImportError as e:
        raise HTTPException(status_code=503, detail="AI service not available")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI error: {str(e)}")


@router.get("/chat/history", response_model=List[ConversationRead])
async def get_chat_history(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get conversation history."""
    service = AIService(db)
    return await service.get_conversations(current_user.id, skip, limit)


@router.get("/chat/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get conversation with messages."""
    service = AIService(db)
    try:
        data = await service.get_conversation_detail(conversation_id, current_user.id)
        return ConversationDetail(
            **data["conversation"].__dict__,
            messages=[MessageRead.model_validate(m) for m in data["messages"]]
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete("/chat/{conversation_id}")
async def delete_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Delete/archive conversation."""
    service = AIService(db)
    try:
        await service.delete_conversation(conversation_id, current_user.id)
        return {"message": "Conversation deleted"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/chat/messages/{message_id}/feedback")
async def rate_message(
    message_id: int,
    feedback: MessageFeedback,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Rate AI message."""
    service = AIService(db)
    try:
        await service.rate_message(
            message_id,
            current_user.id,
            feedback.rating,
            feedback.helpful
        )
        return {"message": "Feedback recorded"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/quota", response_model=AIQuotaStatus)
async def get_quota_status(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get AI usage quota status."""
    service = AIService(db)
    return await service.get_quota_status(current_user.id)


# ============ Content Generation Endpoints ============

@router.post("/generate/questions", response_model=GenerateQuestionsResponse)
async def generate_questions(
    request: GenerateQuestionsRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Generate quiz questions from text (admin only)."""
    service = AIService(db)
    try:
        return await service.generate_questions(current_user.id, request)
    except ImportError:
        raise HTTPException(status_code=503, detail="AI service not available")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")


@router.post("/generate/flashcards", response_model=GenerateFlashcardsResponse)
async def generate_flashcards(
    request: GenerateFlashcardsRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Generate flashcards from text (admin only)."""
    service = AIService(db)
    try:
        return await service.generate_flashcards(current_user.id, request)
    except ImportError:
        raise HTTPException(status_code=503, detail="AI service not available")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")


@router.post("/generate/summary", response_model=SummarizeResponse)
async def summarize_text(
    request: SummarizeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Summarize text."""
    service = AIService(db)
    try:
        return await service.summarize_text(current_user.id, request)
    except ImportError:
        raise HTTPException(status_code=503, detail="AI service not available")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Summary failed: {str(e)}")


@router.post("/generate/translate", response_model=TranslateResponse)
async def translate_text(
    request: TranslateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Translate text (admin only)."""
    service = AIService(db)
    try:
        return await service.translate_text(current_user.id, request)
    except ImportError:
        raise HTTPException(status_code=503, detail="AI service not available")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Translation failed: {str(e)}")


@router.post("/generate/explain", response_model=ExplainResponse)
async def explain_concept(
    request: ExplainRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Explain a concept."""
    service = AIService(db)
    try:
        return await service.explain_concept(current_user.id, request)
    except ImportError:
        raise HTTPException(status_code=503, detail="AI service not available")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Explanation failed: {str(e)}")


# ============ Generated Content Management ============

@router.get("/generated", response_model=List[GeneratedContentRead])
async def get_generated_content(
    content_type: Optional[AIContentType] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get generated content history (admin)."""
    service = AIService(db)
    return await service.get_generated_content(
        current_user.id, content_type, skip, limit
    )


@router.get("/generated/{content_id}", response_model=GeneratedContentDetail)
async def get_generated_content_detail(
    content_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get generated content detail (admin)."""
    service = AIService(db)
    contents = await service.get_generated_content(current_user.id)
    for content in contents:
        if content.id == content_id:
            return content
    raise HTTPException(status_code=404, detail="Content not found")


@router.post("/generated/{content_id}/approve")
async def approve_generated_content(
    content_id: int,
    request: ApproveContentRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Approve generated content for use (admin)."""
    service = AIService(db)
    try:
        await service.approve_content(
            content_id,
            current_user.id,
            request.target_course_id,
            request.target_quiz_id
        )
        return {"message": "Content approved"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ============ Recommendations ============

@router.get("/recommendations", response_model=PersonalizedRecommendations)
async def get_recommendations(
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get personalized recommendations."""
    service = AIService(db)
    return await service.get_recommendations(current_user.id, language)


@router.post("/recommendations/{recommendation_id}/action")
async def recommendation_action(
    recommendation_id: int,
    action: RecommendationAction,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Record action on recommendation."""
    service = AIService(db)
    if action.dismissed:
        await service.dismiss_recommendation(recommendation_id, current_user.id)
    return {"message": "Action recorded"}


# ============ Analytics (Admin) ============

@router.get("/analytics/topics", response_model=List[TopicAnalyticsRead])
async def get_topic_analytics(
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get popular topics analytics (admin)."""
    service = AIService(db)
    return await service.get_topic_analytics(days, limit)


@router.get("/analytics/summary", response_model=AIAnalyticsSummary)
async def get_analytics_summary(
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get AI usage analytics summary (admin)."""
    service = AIService(db)
    return await service.get_analytics_summary(days)
