"""
Quiz endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import delete
from typing import List, Dict, Any

from app.core.database import get_session
from app.core.security import get_current_user_required, require_permission
from app.models.user import User
from app.models.role import Permissions
from app.services.quiz_service import QuestionService, QuizService
from app.schemas.quiz import (
    QuestionCategoryCreate, QuestionCategoryRead,
    QuestionCreate, QuestionUpdate, QuestionRead,
    QuizCreate, QuizUpdate, QuizRead, QuizQuestionAdd,
    QuizStartResponse, AnswerSubmit, QuizResult, QuizAttemptRead,
)
from app.schemas.common import MessageResponse

router = APIRouter()


# ============ Question Categories ============

@router.get("/categories", response_model=List[QuestionCategoryRead])
async def list_question_categories(
    parent_id: int = None,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """List question categories."""
    service = QuestionService(session)
    categories = await service.get_categories(parent_id)
    return [QuestionCategoryRead.model_validate(c) for c in categories]


@router.post("/categories", response_model=QuestionCategoryRead)
async def create_question_category(
    data: QuestionCategoryCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Create question category."""
    service = QuestionService(session)
    category = await service.create_category(
        name_ru=data.name_ru,
        name_tj=data.name_tj,
        created_by=current_user.id,
        parent_id=data.parent_id,
        description_ru=data.description_ru,
        description_tj=data.description_tj,
    )
    return QuestionCategoryRead.model_validate(category)


# ============ Questions (Question Bank) ============

@router.get("/questions", response_model=List[QuestionRead])
async def list_questions(
    category_id: int = None,
    question_type: str = None,
    difficulty: int = None,
    tags: str = None,
    skip: int = 0,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """List questions from bank."""
    service = QuestionService(session)
    questions = await service.get_questions(
        category_id=category_id,
        question_type=question_type,
        difficulty=difficulty,
        tags=tags,
        skip=skip,
        limit=limit,
    )
    result = []
    for q in questions:
        qr = QuestionRead.model_validate(q)
        qr.options = q.options if q.options_json else []
        result.append(qr)
    return result


@router.post("/questions", response_model=QuestionRead)
async def create_question(
    data: QuestionCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Create question in bank."""
    service = QuestionService(session)
    question = await service.create_question(data, current_user.id)
    qr = QuestionRead.model_validate(question)
    qr.options = question.options if question.options_json else []
    return qr


@router.get("/questions/{question_id}", response_model=QuestionRead)
async def get_question(
    question_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get question by ID."""
    service = QuestionService(session)
    question = await service.get_question(question_id)
    if not question:
        raise HTTPException(status_code=404, detail="Вопрос не найден")
    qr = QuestionRead.model_validate(question)
    qr.options = question.options if question.options_json else []
    return qr


@router.put("/questions/{question_id}", response_model=QuestionRead)
async def update_question(
    question_id: int,
    data: QuestionUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Update question."""
    service = QuestionService(session)
    question = await service.update_question(question_id, data)
    if not question:
        raise HTTPException(status_code=404, detail="Вопрос не найден")
    qr = QuestionRead.model_validate(question)
    qr.options = question.options if question.options_json else []
    return qr


@router.delete("/questions/{question_id}", response_model=MessageResponse)
async def delete_question(
    question_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Delete question (soft delete)."""
    service = QuestionService(session)
    success = await service.delete_question(question_id)
    if not success:
        raise HTTPException(status_code=404, detail="Вопрос не найден")
    return MessageResponse(success=True, message="Вопрос удален")


# ============ Quizzes ============

@router.get("", response_model=List[QuizRead])
async def list_quizzes(
    course_module_id: int = None,
    quiz_type: str = None,
    is_published: bool = None,
    skip: int = 0,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """List quizzes."""
    service = QuizService(session)
    quizzes = await service.get_quizzes(
        course_module_id=course_module_id,
        quiz_type=quiz_type,
        is_published=is_published,
        skip=skip,
        limit=limit,
    )
    result = []
    for q in quizzes:
        qr = QuizRead.model_validate(q)
        stats = await service.get_quiz_stats(q.id)
        qr.total_questions = stats["total_questions"]
        qr.total_points = stats["total_points"]
        result.append(qr)
    return result


@router.post("", response_model=QuizRead)
async def create_quiz(
    data: QuizCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Create quiz."""
    service = QuizService(session)
    quiz = await service.create_quiz(data, current_user.id)
    qr = QuizRead.model_validate(quiz)
    stats = await service.get_quiz_stats(quiz.id)
    qr.total_questions = stats["total_questions"]
    qr.total_points = stats["total_points"]
    return qr


@router.get("/{quiz_id}", response_model=QuizRead)
async def get_quiz(
    quiz_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get quiz by ID."""
    service = QuizService(session)
    quiz = await service.get_quiz(quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Тест не найден")
    qr = QuizRead.model_validate(quiz)
    stats = await service.get_quiz_stats(quiz.id)
    qr.total_questions = stats["total_questions"]
    qr.total_points = stats["total_points"]
    return qr


@router.put("/{quiz_id}", response_model=QuizRead)
async def update_quiz(
    quiz_id: int,
    data: QuizUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Update quiz."""
    service = QuizService(session)
    quiz = await service.update_quiz(quiz_id, data)
    if not quiz:
        raise HTTPException(status_code=404, detail="Тест не найден")
    qr = QuizRead.model_validate(quiz)
    stats = await service.get_quiz_stats(quiz.id)
    qr.total_questions = stats["total_questions"]
    qr.total_points = stats["total_points"]
    return qr


@router.post("/{quiz_id}/publish", response_model=QuizRead)
async def publish_quiz(
    quiz_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Publish quiz."""
    service = QuizService(session)
    quiz = await service.publish_quiz(quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Тест не найден")
    qr = QuizRead.model_validate(quiz)
    stats = await service.get_quiz_stats(quiz.id)
    qr.total_questions = stats["total_questions"]
    qr.total_points = stats["total_points"]
    return qr


@router.delete("/{quiz_id}", response_model=MessageResponse)
async def delete_quiz(
    quiz_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Delete quiz and all related data."""
    from app.models.quiz import Quiz, QuizQuestion, QuizAttempt, QuizAnswer
    from sqlalchemy import select, text

    service = QuizService(session)
    quiz = await service.get_quiz(quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Тест не найден")

    # Get all attempt IDs for this quiz
    attempt_ids_result = await session.execute(
        select(QuizAttempt.id).where(QuizAttempt.quiz_id == quiz_id)
    )
    attempt_ids = [r[0] for r in attempt_ids_result.all()]

    if attempt_ids:
        # Delete child records of attempts
        await session.execute(delete(QuizAnswer).where(QuizAnswer.attempt_id.in_(attempt_ids)))
        # Proctoring violations table may not exist yet
        await session.execute(text(
            "DELETE FROM proctoring_violations WHERE attempt_id = ANY(:ids)"
        ).bindparams(ids=attempt_ids).execution_options(skip_missing_table=True)
        ) if await _table_exists(session, "proctoring_violations") else None

    # Delete attempts
    await session.execute(delete(QuizAttempt).where(QuizAttempt.quiz_id == quiz_id))
    # Delete quiz-question links
    await session.execute(delete(QuizQuestion).where(QuizQuestion.quiz_id == quiz_id))

    # Nullify optional references (safe — these tables exist)
    for tbl, col in [
        ("user_activity_logs", "quiz_id"),
        ("ai_generated_content", "used_in_quiz_id"),
    ]:
        if await _table_exists(session, tbl):
            await session.execute(text(f"UPDATE {tbl} SET {col} = NULL WHERE {col} = :qid").bindparams(qid=quiz_id))

    # Delete the quiz
    await session.execute(delete(Quiz).where(Quiz.id == quiz_id))
    await session.commit()
    return MessageResponse(success=True, message="Тест удалён")


async def _table_exists(session: AsyncSession, table_name: str) -> bool:
    from sqlalchemy import text
    result = await session.execute(text(
        "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = :t)"
    ).bindparams(t=table_name))
    return result.scalar()


# ============ Quiz Questions Management ============

@router.get("/{quiz_id}/questions", response_model=List[QuestionRead])
async def get_quiz_questions(
    quiz_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get quiz questions (for admins)."""
    service = QuizService(session)
    question_service = QuestionService(session)

    quiz_questions = await service.get_quiz_questions(quiz_id)

    result = []
    for qq in quiz_questions:
        question = await question_service.get_question(qq.question_id)
        if question:
            qr = QuestionRead.model_validate(question)
            qr.options = question.options if question.options_json else []
            if qq.points_override:
                qr.points = qq.points_override
            result.append(qr)
    return result


@router.post("/{quiz_id}/questions", response_model=MessageResponse)
async def add_question_to_quiz(
    quiz_id: int,
    data: QuizQuestionAdd,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Add question to quiz."""
    service = QuizService(session)
    await service.add_question(
        quiz_id=quiz_id,
        question_id=data.question_id,
        points_override=data.points_override,
        is_required=data.is_required,
    )
    return MessageResponse(success=True, message="Вопрос добавлен")


@router.delete("/{quiz_id}/questions/{question_id}", response_model=MessageResponse)
async def remove_question_from_quiz(
    quiz_id: int,
    question_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Remove question from quiz."""
    service = QuizService(session)
    success = await service.remove_question(quiz_id, question_id)
    if not success:
        raise HTTPException(status_code=404, detail="Вопрос не найден в тесте")
    return MessageResponse(success=True, message="Вопрос удален из теста")


@router.post("/{quiz_id}/questions/reorder", response_model=MessageResponse)
async def reorder_quiz_questions(
    quiz_id: int,
    question_order: List[int],
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Reorder quiz questions."""
    service = QuizService(session)
    await service.reorder_questions(quiz_id, question_order)
    return MessageResponse(success=True, message="Порядок обновлен")


# ============ Quiz Taking (Learners) ============

@router.post("/{quiz_id}/start", response_model=QuizStartResponse)
async def start_quiz(
    quiz_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Start quiz attempt."""
    service = QuizService(session)

    try:
        attempt = await service.start_quiz(quiz_id, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    quiz = await service.get_quiz(quiz_id)
    questions = await service.get_attempt_questions(
        attempt,
        randomize_answers=quiz.randomize_answers
    )

    return QuizStartResponse(
        attempt_id=attempt.id,
        quiz_id=quiz_id,
        attempt_number=attempt.attempt_number,
        total_questions=attempt.total_questions,
        total_points=attempt.total_points,
        time_limit_minutes=quiz.time_limit_minutes,
        started_at=attempt.started_at,
        questions=questions,
    )


@router.post("/{quiz_id}/attempts/{attempt_id}/answer", response_model=MessageResponse)
async def submit_answer(
    quiz_id: int,
    attempt_id: int,
    data: AnswerSubmit,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Submit answer to a question."""
    service = QuizService(session)

    try:
        await service.submit_answer(
            attempt_id=attempt_id,
            user_id=current_user.id,
            question_id=data.question_id,
            answer=data.answer,
            time_spent_seconds=data.time_spent_seconds,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return MessageResponse(success=True, message="Ответ сохранен")


@router.post("/{quiz_id}/attempts/{attempt_id}/finish", response_model=QuizResult)
async def finish_quiz(
    quiz_id: int,
    attempt_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Finish quiz attempt."""
    service = QuizService(session)

    try:
        attempt = await service.finish_quiz(attempt_id, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    quiz = await service.get_quiz(quiz_id)

    return QuizResult(
        attempt_id=attempt.id,
        quiz_id=quiz_id,
        total_questions=attempt.total_questions,
        answered_questions=attempt.answered_questions,
        correct_answers=attempt.correct_answers,
        total_points=attempt.total_points,
        earned_points=attempt.earned_points,
        score_percent=attempt.score_percent,
        passed=attempt.passed,
        time_spent_seconds=attempt.time_spent_seconds,
        started_at=attempt.started_at,
        finished_at=attempt.finished_at,
        show_correct_answers=quiz.show_correct_answers,
    )


@router.get("/{quiz_id}/attempts", response_model=List[QuizAttemptRead])
async def get_my_attempts(
    quiz_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's attempts for a quiz."""
    service = QuizService(session)
    attempts = await service.get_user_attempts(quiz_id, current_user.id)
    return [QuizAttemptRead.model_validate(a) for a in attempts]


# ============ Proctoring ============

@router.post("/attempts/{attempt_id}/proctoring/violation")
async def record_proctoring_violation(
    attempt_id: int,
    violation_type: str,
    severity: int = 1,
    details: str = None,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Record a proctoring violation event."""
    service = QuizService(session)
    try:
        result = await service.record_proctoring_violation(
            attempt_id=attempt_id,
            user_id=current_user.id,
            violation_type=violation_type,
            severity=severity,
            details=details,
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/attempts/{attempt_id}/proctoring/status")
async def get_proctoring_status(
    attempt_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Get current proctoring status for an attempt."""
    service = QuizService(session)
    try:
        return await service.get_proctoring_status(attempt_id, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/attempts/{attempt_id}/proctoring/heartbeat")
async def proctoring_heartbeat(
    attempt_id: int,
    is_fullscreen: bool = True,
    camera_active: bool = False,
    face_detected: bool = True,
    faces_count: int = 1,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """Process proctoring heartbeat from client."""
    service = QuizService(session)
    return await service.process_proctoring_heartbeat(
        attempt_id=attempt_id,
        user_id=current_user.id,
        is_fullscreen=is_fullscreen,
        camera_active=camera_active,
        face_detected=face_detected,
        faces_count=faces_count,
    )


@router.get("/attempts/{attempt_id}/proctoring/report")
async def get_proctoring_report(
    attempt_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(Permissions.MANAGE_COURSES)),
):
    """Get full proctoring report for an attempt (admin only)."""
    service = QuizService(session)
    try:
        return await service.get_proctoring_report(attempt_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
