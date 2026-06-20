"""
Survey endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import delete
from typing import List, Optional
import json

from app.core.database import get_session
from app.core.security import get_current_user_required, require_permission
from app.models.user import User
from app.models.role import Permissions
from app.services.quiz_service import SurveyService
from app.schemas.quiz import (
    SurveyCreate, SurveyUpdate, SurveyRead, SurveyQuestionRead,
    SurveySubmit, SurveyResultSummary,
)
from app.schemas.common import MessageResponse

router = APIRouter()


@router.get("", response_model=List[SurveyRead])
async def list_surveys(
    course_id: int = None,
    is_published: bool = None,
    skip: int = 0,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """List surveys."""
    service = SurveyService(session)
    surveys = await service.get_surveys(
        course_id=course_id,
        is_published=is_published,
        skip=skip,
        limit=limit,
    )

    result = []
    for s in surveys:
        sr = SurveyRead.model_validate(s)
        questions = await service.get_survey_questions(s.id)
        sr.questions_count = len(questions)
        result.append(sr)
    return result


@router.post("", response_model=SurveyRead)
async def create_survey(
    data: SurveyCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Create survey."""
    service = SurveyService(session)
    survey = await service.create_survey(data, current_user.id)
    sr = SurveyRead.model_validate(survey)
    questions = await service.get_survey_questions(survey.id)
    sr.questions_count = len(questions)
    return sr


@router.get("/{survey_id}", response_model=SurveyRead)
async def get_survey(
    survey_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get survey by ID."""
    service = SurveyService(session)
    survey = await service.get_survey(survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Опрос не найден")
    sr = SurveyRead.model_validate(survey)
    questions = await service.get_survey_questions(survey.id)
    sr.questions_count = len(questions)
    return sr


@router.put("/{survey_id}", response_model=SurveyRead)
async def update_survey(
    survey_id: int,
    data: SurveyUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Update survey."""
    service = SurveyService(session)
    survey = await service.update_survey(survey_id, data)
    if not survey:
        raise HTTPException(status_code=404, detail="Опрос не найден")
    sr = SurveyRead.model_validate(survey)
    questions = await service.get_survey_questions(survey.id)
    sr.questions_count = len(questions)
    return sr


@router.post("/{survey_id}/publish", response_model=SurveyRead)
async def publish_survey(
    survey_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Publish survey."""
    service = SurveyService(session)
    survey = await service.publish_survey(survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Опрос не найден")
    sr = SurveyRead.model_validate(survey)
    questions = await service.get_survey_questions(survey.id)
    sr.questions_count = len(questions)
    return sr


@router.delete("/{survey_id}", response_model=MessageResponse)
async def delete_survey(
    survey_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Delete survey and all related data."""
    from app.models.quiz import SurveyResponse, SurveyQuestion, Survey

    service = SurveyService(session)
    survey = await service.get_survey(survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Опрос не найден")

    # Delete related records first
    await session.execute(delete(SurveyResponse).where(SurveyResponse.survey_id == survey_id))
    await session.execute(delete(SurveyQuestion).where(SurveyQuestion.survey_id == survey_id))
    await session.execute(delete(Survey).where(Survey.id == survey_id))
    await session.commit()
    return MessageResponse(success=True, message="Опрос удалён")


@router.get("/{survey_id}/questions", response_model=List[SurveyQuestionRead])
async def get_survey_questions(
    survey_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get survey questions."""
    service = SurveyService(session)

    survey = await service.get_survey(survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Опрос не найден")

    questions = await service.get_survey_questions(survey_id)

    result = []
    for q in questions:
        qr = SurveyQuestionRead.model_validate(q)
        qr.options = json.loads(q.options_json) if q.options_json else []
        result.append(qr)
    return result


@router.post("/{survey_id}/submit", response_model=MessageResponse)
async def submit_survey(
    survey_id: int,
    data: SurveySubmit,
    request: Request,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Submit survey response."""
    service = SurveyService(session)

    try:
        await service.submit_response(
            survey_id=survey_id,
            answers=data.answers,
            user_id=current_user.id,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return MessageResponse(success=True, message="Ответ отправлен")


@router.get("/{survey_id}/results", response_model=SurveyResultSummary)
async def get_survey_results(
    survey_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.VIEW_REPORTS)),
):
    """Get aggregated survey results."""
    service = SurveyService(session)

    survey = await service.get_survey(survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Опрос не найден")

    results = await service.get_survey_results(survey_id)
    return SurveyResultSummary(**results)
