"""
Tests for quiz endpoints.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.quiz import Quiz, Question, QuestionCategory, QuestionType, QuizQuestion, QuizType
from app.models.learning_path import ModuleProgress, ProgressStatus
from app.models.course import Course, CourseModule, CourseStatus, CourseType, ModuleType
from app.models.user import User
from app.models.quiz import Assignment, AssignmentSubmission, Survey, SurveyQuestion
from app.schemas.quiz import AssignmentGrade
from app.services.quiz_service import AssignmentService, SurveyService


@pytest.fixture
async def question_category(test_session: AsyncSession, admin_user: User) -> QuestionCategory:
    """Create a question category."""
    category = QuestionCategory(
        name_ru="Общие вопросы",
        name_tj="Саволҳои умумӣ",
        created_by=admin_user.id,
    )
    test_session.add(category)
    await test_session.commit()
    await test_session.refresh(category)
    return category


@pytest.fixture
async def test_question(test_session: AsyncSession, question_category, admin_user: User) -> Question:
    """Create a test question."""
    import json

    question = Question(
        category_id=question_category.id,
        question_type=QuestionType.single_choice,
        question_ru="Какой язык программирования используется для машинного обучения?",
        question_tj="Кадом забони барномасозӣ барои омӯзиши мошинӣ истифода мешавад?",
        options_json=json.dumps([
            {"id": "a", "text_ru": "Python", "text_tj": "Python"},
            {"id": "b", "text_ru": "JavaScript", "text_tj": "JavaScript"},
            {"id": "c", "text_ru": "HTML", "text_tj": "HTML"},
            {"id": "d", "text_ru": "CSS", "text_tj": "CSS"},
        ]),
        correct_answer="a",
        points=10,
        explanation_ru="Python - наиболее популярный язык для ML",
        is_active=True,
        created_by=admin_user.id,
    )
    test_session.add(question)
    await test_session.commit()
    await test_session.refresh(question)
    return question


@pytest.fixture
async def test_course_with_quiz(test_session: AsyncSession, admin_user: User) -> Course:
    """Create a course for quiz testing."""
    course = Course(
        title_ru="Курс с тестом",
        title_tj="Курс бо тест",
        course_type=CourseType.STANDARD,
        status=CourseStatus.PUBLISHED,
        is_public=True,
        created_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)
    return course


@pytest.fixture
async def test_quiz(
    test_session: AsyncSession,
    test_course_with_quiz: Course,
    test_question: Question,
    admin_user: User
) -> Quiz:
    """Create a test quiz."""
    # Create module first
    module = CourseModule(
        course_id=test_course_with_quiz.id,
        title_ru="Модуль с тестом",
        title_tj="Модули тест",
        module_type=ModuleType.QUIZ,
        sort_order=1,
        is_required=True,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    # Create quiz
    quiz = Quiz(
        course_module_id=module.id,
        quiz_type=QuizType.graded,
        title_ru="Тестовый квиз",
        title_tj="Квизи санҷишӣ",
        description_ru="Проверка знаний",
        passing_score=70,
        time_limit_minutes=10,
        max_attempts=3,
        randomize_questions=True,
        randomize_answers=True,
        show_correct_answers=True,
        is_active=True,
        created_by=admin_user.id,
    )
    test_session.add(quiz)
    await test_session.commit()
    await test_session.refresh(quiz)

    quiz_question = QuizQuestion(
        quiz_id=quiz.id,
        question_id=test_question.id,
        sort_order=1,
        is_required=True,
    )
    test_session.add(quiz_question)
    await test_session.commit()

    return quiz


@pytest.mark.asyncio
async def test_list_quizzes_unauthorized(client: AsyncClient):
    """Test listing quizzes without auth."""
    response = await client.get("/api/v1/quizzes")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_quizzes(client: AsyncClient, test_quiz, auth_headers: dict):
    """Test listing quizzes."""
    response = await client.get("/api/v1/quizzes", headers=auth_headers)

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_get_quiz(client: AsyncClient, test_quiz, auth_headers: dict):
    """Test getting single quiz."""
    response = await client.get(
        f"/api/v1/quizzes/{test_quiz.id}",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert data["id"] == test_quiz.id
    assert data["title_ru"] == test_quiz.title_ru
    assert data["passing_score"] == test_quiz.passing_score


@pytest.mark.asyncio
async def test_start_quiz_attempt(client: AsyncClient, test_quiz, auth_headers: dict):
    """Test starting a quiz attempt."""
    response = await client.post(
        f"/api/v1/quizzes/{test_quiz.id}/start",
        headers=auth_headers
    )

    assert response.status_code in [200, 201]
    data = response.json()

    assert "attempt_id" in data or "id" in data
    assert "questions" in data or "started_at" in data


@pytest.mark.asyncio
async def test_quiz_not_found(client: AsyncClient, auth_headers: dict):
    """Test getting non-existent quiz."""
    response = await client.get("/api/v1/quizzes/99999", headers=auth_headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_list_questions(client: AsyncClient, test_question, admin_auth_headers: dict):
    """Test listing questions (admin only)."""
    response = await client.get("/api/v1/quizzes/questions", headers=admin_auth_headers)

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_create_question(client: AsyncClient, question_category, admin_auth_headers: dict):
    """Test creating a question."""
    response = await client.post(
        "/api/v1/quizzes/questions",
        headers=admin_auth_headers,
        json={
            "category_id": question_category.id,
            "question_type": "single_choice",
            "question_ru": "Новый вопрос",
            "question_tj": "Саволи нав",
            "options": [
                {"text_ru": "Ответ 1", "text_tj": "Ҷавоби 1", "is_correct": True},
                {"text_ru": "Ответ 2", "text_tj": "Ҷавоби 2", "is_correct": False},
            ],
            "correct_answer": "a",
            "points": 5,
        }
    )

    assert response.status_code in [200, 201]


@pytest.mark.asyncio
async def test_create_question_as_learner_forbidden(client: AsyncClient, question_category, auth_headers: dict):
    """Test that learner cannot create questions."""
    response = await client.post(
        "/api/v1/quizzes/questions",
        headers=auth_headers,
        json={
            "category_id": question_category.id,
            "question_type": "single_choice",
            "text_ru": "Тест",
            "text_tj": "Тест",
            "options": [],
            "correct_answer": [],
        }
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_list_question_categories(client: AsyncClient, question_category, admin_auth_headers: dict):
    """Test listing question categories."""
    response = await client.get(
        "/api/v1/quizzes/categories",  # Correct path (not /questions/categories)
        headers=admin_auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert len(data) >= 1


@pytest.mark.asyncio
async def test_max_attempts_exceeded(
    client: AsyncClient,
    test_session: AsyncSession,
    test_quiz,
    test_user: User,
    auth_headers: dict
):
    """Test that quiz blocks after max attempts."""
    from app.models.quiz import QuizAttempt

    # Create max number of attempts
    for i in range(test_quiz.max_attempts):
        attempt = QuizAttempt(
            quiz_id=test_quiz.id,
            user_id=test_user.id,
            status="completed",
            score=50,
            passed=False,
        )
        test_session.add(attempt)

    await test_session.commit()

    # Try to start another attempt
    response = await client.post(
        f"/api/v1/quizzes/{test_quiz.id}/start",
        headers=auth_headers
    )

    # Should be rejected due to max attempts
    assert response.status_code in [400, 403]
    assert "попыт" in response.json()["detail"].lower() or "attempt" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_survey_requires_answers_for_required_questions(
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
):
    """Survey submission should fail when required questions are missing."""
    survey = Survey(
        title_ru="Опрос",
        title_tj="Пурсиш",
        is_anonymous=False,
        created_by=admin_user.id,
    )
    test_session.add(survey)
    await test_session.commit()
    await test_session.refresh(survey)

    test_session.add(
        SurveyQuestion(
            survey_id=survey.id,
            question_ru="Обязательный вопрос",
            question_tj="Саволи ҳатмӣ",
            question_type="text_input",
            is_required=True,
            sort_order=1,
        )
    )
    await test_session.commit()

    service = SurveyService(test_session)

    with pytest.raises(ValueError, match="Заполните обязательные вопросы"):
        await service.submit_response(
            survey_id=survey.id,
            answers={},
            user_id=test_user.id,
        )


@pytest.mark.asyncio
async def test_assignment_module_completes_only_after_passed_grading(
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
):
    """Assignment grading should complete module progress only after passing grade."""
    course = Course(
        title_ru="Курс с заданием",
        title_tj="Курс бо супориш",
        course_type=CourseType.STANDARD,
        status=CourseStatus.PUBLISHED,
        is_public=True,
        created_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)

    module = CourseModule(
        course_id=course.id,
        title_ru="Модуль задания",
        title_tj="Модули супориш",
        module_type=ModuleType.ASSIGNMENT,
        sort_order=1,
        is_required=True,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    assignment = Assignment(
        course_module_id=module.id,
        title_ru="Задание",
        title_tj="Супориш",
        assignment_type="text_response",
        max_points=100,
        passing_points=60,
        require_grading=True,
        created_by=admin_user.id,
    )
    test_session.add(assignment)
    await test_session.commit()
    await test_session.refresh(assignment)

    submission = AssignmentSubmission(
        assignment_id=assignment.id,
        user_id=test_user.id,
        submission_number=1,
        status="submitted",
        text_response="Мой ответ",
    )
    test_session.add(submission)
    await test_session.commit()
    await test_session.refresh(submission)

    service = AssignmentService(test_session)
    await service.grade_submission(
        submission.id,
        admin_user.id,
        AssignmentGrade(points_earned=80, feedback="Хорошо"),
    )

    progress_result = await test_session.execute(
        select(ModuleProgress).where(
            ModuleProgress.user_id == test_user.id,
            ModuleProgress.course_module_id == module.id,
        )
    )
    module_progress = progress_result.scalar_one_or_none()

    assert module_progress is not None
    assert module_progress.status == ProgressStatus.COMPLETED
    assert module_progress.passed is True
    assert module_progress.score == 80
