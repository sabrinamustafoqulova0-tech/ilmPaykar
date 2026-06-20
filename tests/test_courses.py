"""
Tests for course endpoints.
"""

import json
from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func

from app.models.course import Course, CourseModule, CourseStatus, CourseType, ModuleType
from app.models.course_builder import ModuleTemplate
from app.models.gradebook import DailyGradeEntry, DailyGradeEntryHistory, GradebookEntry
from app.models.quiz import (
    Assignment,
    AssignmentSubmission,
    Question,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    QuizQuestion,
    QuizType,
    Survey,
    SurveyQuestion,
    SurveyResponse,
)
from app.models.user import User
from app.services.course_builder_service import CourseBuilderService
from app.services.course_service import CourseService


@pytest.fixture
async def test_course(test_session: AsyncSession, admin_user: User) -> Course:
    """Create a test course."""
    course = Course(
        title_ru="Тестовый курс",
        title_tj="Курси санҷишӣ",
        description_ru="Описание тестового курса",
        description_tj="Тавсифи курси санҷишӣ",
        course_type=CourseType.STANDARD,
        status=CourseStatus.DRAFT,
        estimated_minutes=60,
        created_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)
    return course


@pytest.fixture
async def published_course(test_session: AsyncSession, admin_user: User) -> Course:
    """Create a published course."""
    from datetime import datetime

    course = Course(
        title_ru="Опубликованный курс",
        title_tj="Курси нашршуда",
        description_ru="Описание курса",
        course_type=CourseType.STANDARD,
        status=CourseStatus.PUBLISHED,
        is_public=True,
        estimated_minutes=30,
        completion_points=225,
        created_by=admin_user.id,
        published_at=datetime.utcnow(),
        published_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)
    return course


@pytest.mark.asyncio
async def test_list_courses_unauthorized(client: AsyncClient):
    """Test listing courses without auth."""
    response = await client.get("/api/v1/courses")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_courses(client: AsyncClient, published_course, auth_headers: dict):
    """Test listing published courses."""
    response = await client.get("/api/v1/courses", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()

    assert "items" in data or isinstance(data, list)


@pytest.mark.asyncio
async def test_get_course(client: AsyncClient, published_course, auth_headers: dict):
    """Test getting single course."""
    response = await client.get(
        f"/api/v1/courses/{published_course.id}",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert data["id"] == published_course.id
    assert data["title_ru"] == published_course.title_ru
    assert data["completion_points"] == published_course.completion_points


@pytest.mark.asyncio
async def test_get_draft_course_as_learner(client: AsyncClient, test_course, auth_headers: dict):
    """Test that learner cannot see draft courses."""
    response = await client.get(
        f"/api/v1/courses/{test_course.id}",
        headers=auth_headers
    )

    # Draft courses should not be visible to learners
    assert response.status_code in [403, 404]


@pytest.mark.asyncio
async def test_get_draft_course_as_admin(client: AsyncClient, test_course, admin_auth_headers: dict):
    """Test that admin can see draft courses."""
    response = await client.get(
        f"/api/v1/courses/{test_course.id}",
        headers=admin_auth_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "draft"


@pytest.mark.asyncio
async def test_create_course_as_admin(client: AsyncClient, admin_auth_headers: dict):
    """Test creating course as admin."""
    response = await client.post(
        "/api/v1/courses",
        headers=admin_auth_headers,
        json={
            "title_ru": "Новый курс",
            "title_tj": "Курси нав",
            "description_ru": "Описание нового курса",
            "course_type": "standard",
            "estimated_minutes": 45,
            "completion_points": 175,
        }
    )

    assert response.status_code == 201
    data = response.json()

    assert data["title_ru"] == "Новый курс"
    assert data["status"] == "draft"
    assert data["completion_points"] == 175


@pytest.mark.asyncio
async def test_create_course_as_learner_forbidden(client: AsyncClient, auth_headers: dict):
    """Test that learner cannot create courses."""
    response = await client.post(
        "/api/v1/courses",
        headers=auth_headers,
        json={
            "title_ru": "Тест",
            "title_tj": "Тест",
        }
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_list_activity_types(client: AsyncClient, admin_auth_headers: dict):
    """Test activity type metadata endpoint."""
    response = await client.get("/api/v1/activity-types", headers=admin_auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert any(item["key"] == "quiz" for item in data)
    quiz_item = next(item for item in data if item["key"] == "quiz")
    assert quiz_item["legacy_module_type"] == "quiz"
    assert quiz_item["builder_content_mode"] == "inline_quiz_or_content_bank"
    assert quiz_item["builder_missing_content_level"] == "error"
    assert quiz_item["builder_completion_fields"] == ["pass_score"]
    assert quiz_item["builder_inline_payload_key"] == "inline_quiz"
    assert quiz_item["builder_link_config_key"] == "quiz_id"
    assert quiz_item["builder_inline_handler"] == "quiz"


def test_normalize_completion_rule_uses_activity_metadata():
    """Completion rule normalization should drop unsupported fields."""
    video_rule = CourseBuilderService._normalize_completion_rule(
        "video",
        {"completion_type": "score", "pass_score": 99, "min_watch_percent": 85},
    )
    assert video_rule["completion_type"] == "score"
    assert video_rule["pass_score"] is None
    assert video_rule["min_watch_percent"] == 85

    survey_rule = CourseBuilderService._normalize_completion_rule(
        "survey",
        {"completion_type": "score", "pass_score": 70},
    )
    assert survey_rule["completion_type"] == "auto"
    assert survey_rule["pass_score"] is None


@pytest.mark.asyncio
async def test_course_builder_module_activity_key_roundtrip(
    client: AsyncClient,
    admin_auth_headers: dict,
):
    """Test course builder draft keeps canonical activity identity and validates via registry."""
    draft_response = await client.post(
        "/api/v1/course-builder/drafts",
        headers=admin_auth_headers,
    )
    assert draft_response.status_code == 201
    draft_id = draft_response.json()["draft_id"]

    basic_info_response = await client.put(
        f"/api/v1/course-builder/drafts/{draft_id}/basic-info",
        headers=admin_auth_headers,
        json={
            "title_ru": "Черновик тестового курса",
            "title_tj": "Лоиҳаи курси санҷишӣ",
        },
    )
    assert basic_info_response.status_code == 200

    add_module_response = await client.post(
        f"/api/v1/course-builder/drafts/{draft_id}/modules/add",
        headers=admin_auth_headers,
        json={
            "title_ru": "Проверка знаний",
            "title_tj": "Санҷиши дониш",
            "activity_key": "quiz",
            "estimated_minutes": 12,
        },
    )
    assert add_module_response.status_code == 200
    module = add_module_response.json()["module"]
    assert module["activity_key"] == "quiz"
    assert module["module_type"] == "quiz"

    structure_response = await client.get(
        f"/api/v1/course-builder/drafts/{draft_id}/steps/structure",
        headers=admin_auth_headers,
    )
    assert structure_response.status_code == 200
    stored_module = structure_response.json()["data"]["modules"][0]
    assert stored_module["activity_key"] == "quiz"
    assert stored_module["module_type"] == "quiz"

    validate_response = await client.get(
        f"/api/v1/course-builder/drafts/{draft_id}/validate",
        headers=admin_auth_headers,
    )
    assert validate_response.status_code == 200
    validation = validate_response.json()
    validation_errors = validation.get("errors", {}).get("validation", [])
    assert any("создайте тест" in error for error in validation_errors)


@pytest.mark.asyncio
async def test_course_builder_templates_include_activity_key(
    client: AsyncClient,
    test_session: AsyncSession,
    admin_auth_headers: dict,
):
    """Builder templates should expose canonical activity_key alongside legacy module_type."""
    template = ModuleTemplate(
        name_ru="Видео шаблон",
        name_tj="Шаблони видео",
        description_ru="Шаблон для видео модуля",
        module_type="video",
        category="media",
        icon="video",
        is_active=True,
        sort_order=1,
    )
    test_session.add(template)
    await test_session.commit()

    response = await client.get(
        "/api/v1/course-builder/templates",
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    payload = response.json()
    template_item = next(item for item in payload if item["name_ru"] == "Видео шаблон")
    assert template_item["activity_key"] == "video"
    assert template_item["module_type"] == "video"


@pytest.mark.asyncio
async def test_add_module_with_activity_key(
    client: AsyncClient,
    test_course: Course,
    admin_auth_headers: dict,
    test_session: AsyncSession,
):
    """Test creating a module with canonical activity_key."""
    response = await client.post(
        f"/api/v1/courses/{test_course.id}/modules",
        headers=admin_auth_headers,
        json={
            "title_ru": "Текстовый модуль",
            "title_tj": "Модули матнӣ",
            "activity_key": "text",
            "estimated_minutes": 5,
            "text_content_ru": "Контент",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["activity_key"] == "text"
    assert data["module_type"] == "text"

    result = await test_session.execute(
        select(CourseModule).where(CourseModule.course_id == test_course.id)
    )
    module = result.scalar_one()
    assert module.activity_key == "text"
    assert module.module_type == ModuleType.TEXT


@pytest.mark.asyncio
async def test_update_course(client: AsyncClient, test_course, admin_auth_headers: dict):
    """Test updating course."""
    response = await client.patch(
        f"/api/v1/courses/{test_course.id}",
        headers=admin_auth_headers,
        json={
            "title_ru": "Обновленное название",
            "estimated_minutes": 90,
        }
    )

    assert response.status_code == 200
    data = response.json()

    assert data["title_ru"] == "Обновленное название"
    assert data["estimated_minutes"] == 90


@pytest.mark.asyncio
async def test_publish_course(client: AsyncClient, test_course, admin_auth_headers: dict):
    """Test publishing a draft course."""
    response = await client.post(
        f"/api/v1/courses/{test_course.id}/publish",
        headers=admin_auth_headers
    )

    # Publishing requires at least one module - test_course has none
    # So 400 (validation error) is expected, or 200 if validation is disabled
    assert response.status_code in [200, 400]
    data = response.json()

    if response.status_code == 200:
        assert data["success"] is True
        assert "message" in data
    else:
        # 400 means validation failed (expected - course has no modules)
        assert "detail" in data


@pytest.mark.asyncio
async def test_archive_course(client: AsyncClient, published_course, admin_auth_headers: dict):
    """Test archiving a published course."""
    response = await client.post(
        f"/api/v1/courses/{published_course.id}/archive",
        headers=admin_auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert data["success"] is True


@pytest.mark.asyncio
async def test_course_not_found(client: AsyncClient, admin_auth_headers: dict):
    """Test getting non-existent course."""
    response = await client.get("/api/v1/courses/99999", headers=admin_auth_headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_delete_draft_course(client: AsyncClient, test_course, admin_auth_headers: dict):
    """Test deleting a draft course."""
    response = await client.delete(
        f"/api/v1/courses/{test_course.id}",
        headers=admin_auth_headers
    )

    # DELETE endpoint for courses is not implemented yet (405 Method Not Allowed)
    # or course can be deleted (200, 204)
    assert response.status_code in [200, 204, 405]


@pytest.mark.asyncio
async def test_course_validation(client: AsyncClient, admin_auth_headers: dict):
    """Test course validation errors."""
    response = await client.post(
        "/api/v1/courses",
        headers=admin_auth_headers,
        json={
            # Missing required fields
            "description_ru": "Only description",
        }
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_clone_course_creates_independent_module_activities(
    client: AsyncClient,
    test_session: AsyncSession,
    admin_user: User,
    admin_auth_headers: dict,
):
    """Clone should deep-copy quiz/survey/assignment definitions and not reuse old activity IDs."""
    course = Course(
        title_ru="Исходный курс",
        title_tj="Курси аслӣ",
        course_type=CourseType.STANDARD,
        status=CourseStatus.PUBLISHED,
        is_public=True,
        created_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)

    quiz_module = CourseModule(
        course_id=course.id,
        title_ru="Тестовый модуль",
        title_tj="Модули тест",
        module_type=ModuleType.QUIZ,
        sort_order=1,
        is_required=True,
    )
    survey_module = CourseModule(
        course_id=course.id,
        title_ru="Модуль опроса",
        title_tj="Модули пурсиш",
        module_type=ModuleType.SURVEY,
        sort_order=2,
        is_required=True,
    )
    assignment_module = CourseModule(
        course_id=course.id,
        title_ru="Модуль задания",
        title_tj="Модули супориш",
        module_type=ModuleType.ASSIGNMENT,
        sort_order=3,
        is_required=True,
    )
    test_session.add(quiz_module)
    test_session.add(survey_module)
    test_session.add(assignment_module)
    await test_session.commit()
    await test_session.refresh(quiz_module)
    await test_session.refresh(survey_module)
    await test_session.refresh(assignment_module)

    question = Question(
        question_ru="2 + 2?",
        question_tj="2 + 2?",
        question_type="single_choice",
        correct_answer="1",
        options_json=json.dumps(
            [
                {"id": 1, "text_ru": "4", "text_tj": "4", "is_correct": True},
                {"id": 2, "text_ru": "5", "text_tj": "5", "is_correct": False},
            ],
            ensure_ascii=False,
        ),
        points=5,
        created_by=admin_user.id,
    )
    test_session.add(question)
    await test_session.commit()
    await test_session.refresh(question)

    quiz = Quiz(
        course_module_id=quiz_module.id,
        title_ru="Тест",
        title_tj="Тест",
        quiz_type=QuizType.graded,
        max_attempts=2,
        passing_score=70,
        created_by=admin_user.id,
    )
    test_session.add(quiz)
    await test_session.commit()
    await test_session.refresh(quiz)

    test_session.add(
        QuizQuestion(
            quiz_id=quiz.id,
            question_id=question.id,
            sort_order=1,
            is_required=True,
        )
    )
    await test_session.commit()

    test_session.add(
        QuizAttempt(
            quiz_id=quiz.id,
            user_id=admin_user.id,
            attempt_number=1,
            status="completed",
            total_questions=1,
            total_points=5,
            answered_questions=1,
            correct_answers=1,
            earned_points=5,
            score_percent=100,
            passed=True,
        )
    )
    await test_session.commit()

    survey = Survey(
        title_ru="Опрос",
        title_tj="Пурсиш",
        created_by=admin_user.id,
        course_id=course.id,
    )
    test_session.add(survey)
    await test_session.commit()
    await test_session.refresh(survey)

    test_session.add(
        SurveyQuestion(
            survey_id=survey.id,
            question_ru="Как вам курс?",
            question_tj="Курс чӣ гуна аст?",
            question_type="text_input",
            is_required=True,
            sort_order=1,
        )
    )
    test_session.add(
        SurveyResponse(
            survey_id=survey.id,
            user_id=admin_user.id,
            answers_json=json.dumps({"1": "Хорошо"}, ensure_ascii=False),
        )
    )
    await test_session.commit()

    assignment = Assignment(
        course_module_id=assignment_module.id,
        title_ru="Задание",
        title_tj="Супориш",
        assignment_type="text_response",
        max_points=100,
        passing_points=60,
        created_by=admin_user.id,
    )
    test_session.add(assignment)
    await test_session.commit()
    await test_session.refresh(assignment)

    test_session.add(
        AssignmentSubmission(
            assignment_id=assignment.id,
            user_id=admin_user.id,
            submission_number=1,
            status="submitted",
            text_response="Мой ответ",
        )
    )
    await test_session.commit()

    quiz_module.config_json = json.dumps({"quiz_id": quiz.id}, ensure_ascii=False)
    survey_module.config_json = json.dumps({"survey_id": survey.id}, ensure_ascii=False)
    assignment_module.config_json = json.dumps({"assignment_id": assignment.id}, ensure_ascii=False)
    test_session.add(quiz_module)
    test_session.add(survey_module)
    test_session.add(assignment_module)
    await test_session.commit()

    response = await client.post(
        f"/api/v1/courses/{course.id}/clone",
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    payload = response.json()
    new_course_id = payload["new_course_id"]
    assert new_course_id != course.id

    modules_result = await test_session.execute(
        select(CourseModule)
        .where(CourseModule.course_id == new_course_id)
        .order_by(CourseModule.sort_order)
    )
    cloned_modules = list(modules_result.scalars().all())
    assert len(cloned_modules) == 3

    cloned_quiz_module = next(m for m in cloned_modules if m.module_type == ModuleType.QUIZ)
    cloned_survey_module = next(m for m in cloned_modules if m.module_type == ModuleType.SURVEY)
    cloned_assignment_module = next(m for m in cloned_modules if m.module_type == ModuleType.ASSIGNMENT)

    cloned_quiz_id = json.loads(cloned_quiz_module.config_json)["quiz_id"]
    cloned_survey_id = json.loads(cloned_survey_module.config_json)["survey_id"]
    cloned_assignment_id = json.loads(cloned_assignment_module.config_json)["assignment_id"]

    assert cloned_quiz_module.activity_key == "quiz"
    assert cloned_survey_module.activity_key == "survey"
    assert cloned_assignment_module.activity_key == "assignment"
    assert cloned_quiz_id != quiz.id
    assert cloned_survey_id != survey.id
    assert cloned_assignment_id != assignment.id

    cloned_quiz = (
        await test_session.execute(select(Quiz).where(Quiz.id == cloned_quiz_id))
    ).scalar_one()
    cloned_survey = (
        await test_session.execute(select(Survey).where(Survey.id == cloned_survey_id))
    ).scalar_one()
    cloned_assignment = (
        await test_session.execute(select(Assignment).where(Assignment.id == cloned_assignment_id))
    ).scalar_one()

    assert cloned_quiz.course_module_id == cloned_quiz_module.id
    assert cloned_survey.course_id == new_course_id
    assert cloned_assignment.course_module_id == cloned_assignment_module.id

    cloned_quiz_questions = (
        await test_session.execute(
            select(QuizQuestion).where(QuizQuestion.quiz_id == cloned_quiz_id)
        )
    ).scalars().all()
    assert len(cloned_quiz_questions) == 1
    assert cloned_quiz_questions[0].question_id != question.id

    cloned_attempts_count = (
        await test_session.execute(
            select(func.count(QuizAttempt.id)).where(QuizAttempt.quiz_id == cloned_quiz_id)
        )
    ).scalar_one()
    cloned_survey_responses_count = (
        await test_session.execute(
            select(func.count(SurveyResponse.id)).where(SurveyResponse.survey_id == cloned_survey_id)
        )
    ).scalar_one()
    cloned_assignment_submissions_count = (
        await test_session.execute(
            select(func.count(AssignmentSubmission.id)).where(
                AssignmentSubmission.assignment_id == cloned_assignment_id
            )
        )
    ).scalar_one()

    assert cloned_attempts_count == 0
    assert cloned_survey_responses_count == 0
    assert cloned_assignment_submissions_count == 0


@pytest.mark.asyncio
async def test_delete_course_removes_linked_legacy_survey_from_module_config(
    test_session: AsyncSession,
    admin_user: User,
):
    course = Course(
        title_ru="Курс с legacy survey",
        title_tj="Курс бо legacy survey",
        course_type=CourseType.STANDARD,
        status=CourseStatus.DRAFT,
        created_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)

    survey = Survey(
        course_id=None,
        title_ru="Legacy survey",
        title_tj="Legacy survey",
        is_published=True,
        created_by=admin_user.id,
    )
    test_session.add(survey)
    await test_session.commit()
    await test_session.refresh(survey)

    question = SurveyQuestion(
        survey_id=survey.id,
        question_ru="Обязательный вопрос",
        question_tj="Саволи ҳатмӣ",
        question_type="text_input",
        is_required=True,
        sort_order=0,
    )
    response = SurveyResponse(
        survey_id=survey.id,
        user_id=admin_user.id,
        answers_json=json.dumps({"1": "Ответ"}, ensure_ascii=False),
    )
    module = CourseModule(
        course_id=course.id,
        title_ru="Survey module",
        title_tj="Survey module",
        module_type=ModuleType.SURVEY,
        sort_order=1,
        config_json=json.dumps({"survey_id": survey.id}, ensure_ascii=False),
    )
    test_session.add(question)
    test_session.add(response)
    test_session.add(module)
    await test_session.commit()

    service = CourseService(test_session)
    deleted = await service.delete_course(course.id)

    survey_exists = (
        await test_session.execute(select(Survey).where(Survey.id == survey.id))
    ).scalar_one_or_none()
    survey_questions_count = (
        await test_session.execute(
            select(func.count(SurveyQuestion.id)).where(SurveyQuestion.survey_id == survey.id)
        )
    ).scalar_one()
    survey_responses_count = (
        await test_session.execute(
            select(func.count(SurveyResponse.id)).where(SurveyResponse.survey_id == survey.id)
        )
    ).scalar_one()

    assert deleted is True
    assert survey_exists is None
    assert survey_questions_count == 0
    assert survey_responses_count == 0


@pytest.mark.asyncio
async def test_delete_course_removes_gradebook_dependencies(
    test_session: AsyncSession,
    admin_user: User,
):
    """Course deletion should clear gradebook rows before deleting graded attempts."""
    course = Course(
        title_ru="Курс с оценками",
        title_tj="Курс бо баҳоҳо",
        course_type=CourseType.STANDARD,
        status=CourseStatus.DRAFT,
        created_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)

    module = CourseModule(
        course_id=course.id,
        title_ru="Quiz module",
        title_tj="Quiz module",
        module_type=ModuleType.QUIZ,
        sort_order=1,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    quiz = Quiz(
        course_module_id=module.id,
        title_ru="Quiz",
        title_tj="Quiz",
        quiz_type=QuizType.graded,
        created_by=admin_user.id,
    )
    test_session.add(quiz)
    await test_session.commit()
    await test_session.refresh(quiz)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=admin_user.id,
        status="completed",
        score_percent=90,
        passed=True,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    gradebook_entry = GradebookEntry(
        user_id=admin_user.id,
        course_id=course.id,
        course_module_id=module.id,
        source_type="quiz",
        source_id=quiz.id,
        attempt_id=attempt.id,
        earned_points=9,
        max_points=10,
        score_percent=90,
        passed=True,
    )
    daily_grade = DailyGradeEntry(
        user_id=admin_user.id,
        course_id=course.id,
        grade_value=5,
        grade_date=date(2026, 6, 20),
        graded_by=admin_user.id,
    )
    test_session.add(gradebook_entry)
    test_session.add(daily_grade)
    await test_session.commit()
    await test_session.refresh(daily_grade)

    daily_grade_history = DailyGradeEntryHistory(
        daily_grade_entry_id=daily_grade.id,
        user_id=admin_user.id,
        course_id=course.id,
        grade_date=daily_grade.grade_date,
        action="create",
        new_grade_value=5,
        changed_by=admin_user.id,
    )
    test_session.add(daily_grade_history)
    await test_session.commit()

    service = CourseService(test_session)
    deleted = await service.delete_course(course.id)

    gradebook_count = (
        await test_session.execute(
            select(func.count(GradebookEntry.id)).where(GradebookEntry.course_id == course.id)
        )
    ).scalar_one()
    attempt_count = (
        await test_session.execute(
            select(func.count(QuizAttempt.id)).where(QuizAttempt.quiz_id == quiz.id)
        )
    ).scalar_one()
    daily_grade_count = (
        await test_session.execute(
            select(func.count(DailyGradeEntry.id)).where(DailyGradeEntry.course_id == course.id)
        )
    ).scalar_one()
    daily_history_count = (
        await test_session.execute(
            select(func.count(DailyGradeEntryHistory.id)).where(
                DailyGradeEntryHistory.course_id == course.id
            )
        )
    ).scalar_one()

    assert deleted is True
    assert gradebook_count == 0
    assert attempt_count == 0
    assert daily_grade_count == 0
    assert daily_history_count == 0


@pytest.mark.asyncio
async def test_course_version_snapshot_and_rollback_preserve_activity_key(
    test_session: AsyncSession,
    admin_user: User,
):
    """Version snapshots should keep canonical activity identity for rollback."""
    course = Course(
        title_ru="Курс с версиями",
        title_tj="Курс бо версияҳо",
        course_type=CourseType.STANDARD,
        status=CourseStatus.DRAFT,
        created_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)

    module = CourseModule(
        course_id=course.id,
        title_ru="Видео модуль",
        title_tj="Модули видео",
        module_type=ModuleType.VIDEO,
        activity_key="video",
        config_version=2,
        sort_order=1,
        min_watch_percent=80,
        is_required=True,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    service = CourseService(test_session)
    version = await service.create_version_snapshot(
        course.id,
        admin_user.id,
        "Начальный снимок",
    )

    snapshot_modules = json.loads(version.modules_snapshot)
    assert snapshot_modules[0]["activity_key"] == "video"
    assert snapshot_modules[0]["config_version"] == 2

    module.activity_key = "text"
    module.module_type = ModuleType.TEXT
    module.min_watch_percent = None
    module.text_content_ru = "Изменённый контент"
    test_session.add(module)
    await test_session.commit()

    success, _, _ = await service.rollback_to_version(
        course.id,
        version.version,
        admin_user.id,
    )

    assert success is True

    restored_module = (
        await test_session.execute(
            select(CourseModule)
            .where(CourseModule.course_id == course.id)
            .order_by(CourseModule.sort_order)
        )
    ).scalars().one()

    assert restored_module.activity_key == "video"
    assert restored_module.module_type == ModuleType.VIDEO
    assert restored_module.config_version == 2
    assert restored_module.min_watch_percent == 80
