"""
Tests for academic gradebook integration.
"""

import json
from datetime import date, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.course import Course, CourseModule, CourseStatus, CourseType, ModuleType
from app.models.gradebook import DailyGradeEntry, DailyGradeEntryHistory, GradebookEntry, GradeSourceType
from app.models.learning_path import CourseProgress, ModuleProgress, ProgressStatus
from app.models.quiz import (
    Assignment,
    AssignmentStatus,
    AssignmentSubmission,
    Question,
    QuestionCategory,
    QuestionType,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    QuizType,
)
from app.models.user import LanguagePreference, User, UserStatus
from app.schemas.quiz import AssignmentGrade
from app.services.gradebook_service import GradebookService
from app.services.learning_path_service import ProgressService
from app.services.quiz_service import AssignmentService, QuizService


@pytest.fixture
async def gradebook_quiz_fixture(
    test_session: AsyncSession,
    admin_user: User,
):
    category = QuestionCategory(
        name_ru="Категория gradebook",
        name_tj="Категорияи gradebook",
        created_by=admin_user.id,
    )
    test_session.add(category)
    await test_session.commit()
    await test_session.refresh(category)

    course = Course(
        title_ru="Курс gradebook quiz",
        title_tj="Курси gradebook quiz",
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
        title_ru="Quiz модуль",
        title_tj="Модули quiz",
        module_type=ModuleType.QUIZ,
        sort_order=1,
        is_required=True,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    question = Question(
        category_id=category.id,
        question_type=QuestionType.single_choice,
        question_ru="Вопрос для gradebook",
        question_tj="Савол барои gradebook",
        correct_answer="a",
        points=100,
        created_by=admin_user.id,
    )
    test_session.add(question)
    await test_session.commit()
    await test_session.refresh(question)

    quiz = Quiz(
        course_module_id=module.id,
        quiz_type=QuizType.graded,
        title_ru="Quiz gradebook",
        title_tj="Quiz gradebook",
        passing_score=70,
        is_active=True,
        created_by=admin_user.id,
    )
    test_session.add(quiz)
    await test_session.commit()
    await test_session.refresh(quiz)

    return course, module, quiz, question


@pytest.fixture
async def gradebook_assignment_fixture(
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
):
    course = Course(
        title_ru="Курс gradebook assignment",
        title_tj="Курси gradebook assignment",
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
        title_ru="Assignment модуль",
        title_tj="Модули assignment",
        module_type=ModuleType.ASSIGNMENT,
        sort_order=1,
        is_required=True,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    assignment = Assignment(
        course_module_id=module.id,
        title_ru="Задание gradebook",
        title_tj="Вазифаи gradebook",
        assignment_type="text_response",
        max_points=100,
        passing_points=60,
        is_active=True,
        is_published=True,
        created_by=admin_user.id,
    )
    test_session.add(assignment)

    course_progress = CourseProgress(
        user_id=test_user.id,
        course_id=course.id,
    )
    test_session.add(course_progress)
    await test_session.commit()
    await test_session.refresh(assignment)
    await test_session.refresh(course_progress)

    return course, module, assignment, course_progress


@pytest.fixture
async def gradebook_h5p_fixture(
    test_session: AsyncSession,
    admin_user: User,
):
    course = Course(
        title_ru="Курс gradebook h5p",
        title_tj="Курси gradebook h5p",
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
        title_ru="H5P модуль",
        title_tj="Модули H5P",
        module_type=ModuleType.H5P,
        sort_order=1,
        is_required=True,
        pass_score=70,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    return course, module


@pytest.mark.asyncio
async def test_finish_quiz_tracks_best_attempt_in_gradebook(
    test_session: AsyncSession,
    test_user: User,
    gradebook_quiz_fixture,
):
    course, _module, quiz, question = gradebook_quiz_fixture
    service = QuizService(test_session)

    attempt_1 = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt_1)
    await test_session.commit()
    await test_session.refresh(attempt_1)

    answer_1 = QuizAnswer(
        attempt_id=attempt_1.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=80,
    )
    test_session.add(answer_1)
    await test_session.commit()

    await service.finish_quiz(attempt_1.id, test_user.id)

    attempt_2 = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=2,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt_2)
    await test_session.commit()
    await test_session.refresh(attempt_2)

    answer_2 = QuizAnswer(
        attempt_id=attempt_2.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=100,
    )
    test_session.add(answer_2)
    await test_session.commit()

    await service.finish_quiz(attempt_2.id, test_user.id)

    entries_result = await test_session.execute(
        select(GradebookEntry)
        .where(
            GradebookEntry.user_id == test_user.id,
            GradebookEntry.source_type == GradeSourceType.QUIZ.value,
            GradebookEntry.source_id == quiz.id,
        )
        .order_by(GradebookEntry.attempt_id)
    )
    entries = list(entries_result.scalars().all())

    assert len(entries) == 2
    assert entries[0].attempt_id == attempt_1.id
    assert entries[0].score_percent == 80
    assert entries[0].is_final is False
    assert entries[1].attempt_id == attempt_2.id
    assert entries[1].score_percent == 100
    assert entries[1].is_final is True
    assert entries[1].course_id == course.id

    progress_result = await test_session.execute(
        select(CourseProgress).where(
            CourseProgress.user_id == test_user.id,
            CourseProgress.course_id == course.id,
        )
    )
    course_progress = progress_result.scalars().first()

    assert course_progress is not None
    assert course_progress.score == 100


@pytest.mark.asyncio
async def test_finish_quiz_is_idempotent_for_completed_attempt(
    test_session: AsyncSession,
    test_user: User,
    gradebook_quiz_fixture,
):
    _course, _module, quiz, question = gradebook_quiz_fixture
    service = QuizService(test_session)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    answer = QuizAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=100,
    )
    test_session.add(answer)
    await test_session.commit()

    await service.finish_quiz(attempt.id, test_user.id)
    finished_again = await service.finish_quiz(attempt.id, test_user.id)

    entries_result = await test_session.execute(
        select(GradebookEntry).where(
            GradebookEntry.user_id == test_user.id,
            GradebookEntry.source_type == GradeSourceType.QUIZ.value,
            GradebookEntry.source_id == quiz.id,
        )
    )
    entries = list(entries_result.scalars().all())

    assert finished_again.id == attempt.id
    assert finished_again.status == "completed"
    assert len(entries) == 1


@pytest.mark.asyncio
async def test_finish_quiz_persists_result_when_gradebook_write_fails(
    test_session: AsyncSession,
    test_user: User,
    gradebook_quiz_fixture,
    monkeypatch: pytest.MonkeyPatch,
):
    _course, _module, quiz, question = gradebook_quiz_fixture
    service = QuizService(test_session)
    user_id = test_user.id
    quiz_id = quiz.id

    attempt = QuizAttempt(
        quiz_id=quiz_id,
        user_id=user_id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    answer = QuizAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=100,
    )
    test_session.add(answer)
    await test_session.commit()

    async def fail_upsert(_self, _attempt_id: int) -> None:
        raise RuntimeError("gradebook unavailable")

    monkeypatch.setattr(GradebookService, "upsert_quiz_grade", fail_upsert)

    finished = await service.finish_quiz(attempt.id, user_id)

    attempt_result = await test_session.execute(
        select(QuizAttempt).where(QuizAttempt.id == attempt.id)
    )
    persisted_attempt = attempt_result.scalar_one()

    entries_result = await test_session.execute(
        select(GradebookEntry).where(
            GradebookEntry.user_id == user_id,
            GradebookEntry.source_type == GradeSourceType.QUIZ.value,
            GradebookEntry.source_id == quiz_id,
        )
    )
    entries = list(entries_result.scalars().all())

    assert finished.id == attempt.id
    assert finished.status == "completed"
    assert persisted_attempt.status == "completed"
    assert persisted_attempt.passed is True
    assert len(entries) == 0


@pytest.mark.asyncio
async def test_grade_assignment_tracks_latest_submission_in_gradebook(
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
    gradebook_assignment_fixture,
):
    course, _module, assignment, _course_progress = gradebook_assignment_fixture
    service = AssignmentService(test_session)

    submission_1 = AssignmentSubmission(
        assignment_id=assignment.id,
        user_id=test_user.id,
        submission_number=1,
        status=AssignmentStatus.submitted,
        text_response="Первая версия",
    )
    test_session.add(submission_1)
    await test_session.commit()
    await test_session.refresh(submission_1)

    await service.grade_submission(
        submission_1.id,
        admin_user.id,
        AssignmentGrade(points_earned=90, feedback="Хорошо"),
    )

    submission_2 = AssignmentSubmission(
        assignment_id=assignment.id,
        user_id=test_user.id,
        submission_number=2,
        status=AssignmentStatus.submitted,
        text_response="Вторая версия",
    )
    test_session.add(submission_2)
    await test_session.commit()
    await test_session.refresh(submission_2)

    await service.grade_submission(
        submission_2.id,
        admin_user.id,
        AssignmentGrade(points_earned=70, feedback="Итоговая версия"),
    )

    entries_result = await test_session.execute(
        select(GradebookEntry)
        .where(
            GradebookEntry.user_id == test_user.id,
            GradebookEntry.source_type == GradeSourceType.ASSIGNMENT.value,
            GradebookEntry.source_id == assignment.id,
        )
        .order_by(GradebookEntry.submission_id)
    )
    entries = list(entries_result.scalars().all())

    assert len(entries) == 2
    assert entries[0].submission_id == submission_1.id
    assert entries[0].score_percent == 90
    assert entries[0].is_final is False
    assert entries[1].submission_id == submission_2.id
    assert entries[1].score_percent == 70
    assert entries[1].is_final is True
    assert entries[1].course_id == course.id

    progress_result = await test_session.execute(
        select(CourseProgress).where(
            CourseProgress.user_id == test_user.id,
            CourseProgress.course_id == course.id,
        )
    )
    course_progress = progress_result.scalars().first()

    assert course_progress is not None
    assert course_progress.score == 70


@pytest.mark.asyncio
async def test_get_my_grades_endpoint_returns_summary(
    client,
    test_session: AsyncSession,
    test_user: User,
    auth_headers: dict,
    gradebook_quiz_fixture,
):
    _course, _module, quiz, question = gradebook_quiz_fixture
    service = QuizService(test_session)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    answer = QuizAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=80,
    )
    test_session.add(answer)
    await test_session.commit()

    await service.finish_quiz(attempt.id, test_user.id)

    response = await client.get("/api/v1/grades/me", headers=auth_headers)

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_id"] == test_user.id
    assert payload["average_score"] == 80.0
    assert payload["courses_with_grade"] == 1
    assert payload["graded_items_count"] == 1
    assert payload["final_entries_count"] == 1
    assert len(payload["entries"]) == 1
    assert payload["entries"][0]["source_type"] == GradeSourceType.QUIZ.value
    assert payload["entries"][0]["score_percent"] == 80


@pytest.mark.asyncio
async def test_complete_h5p_module_tracks_gradebook_entry(
    test_session: AsyncSession,
    test_user: User,
    gradebook_h5p_fixture,
):
    course, module = gradebook_h5p_fixture
    progress_service = ProgressService(test_session)

    course_progress = await progress_service.get_or_create_course_progress(
        user_id=test_user.id,
        course_id=course.id,
    )
    await progress_service.get_or_create_module_progress(
        user_id=test_user.id,
        module_id=module.id,
        course_progress_id=course_progress.id,
    )

    await progress_service.update_module_progress(
        user_id=test_user.id,
        module_id=module.id,
        progress_percent=80,
        score=16,
        runtime_data={
            "raw_score": 16,
            "max_score": 20,
            "score_percent": 80,
        },
    )
    await progress_service.complete_module(
        user_id=test_user.id,
        module_id=module.id,
        score=16,
        passed=True,
        completion_source="runtime",
    )

    entry_result = await test_session.execute(
        select(GradebookEntry).where(
            GradebookEntry.user_id == test_user.id,
            GradebookEntry.course_id == course.id,
            GradebookEntry.course_module_id == module.id,
            GradebookEntry.source_type == GradeSourceType.H5P.value,
        )
    )
    entry = entry_result.scalars().one_or_none()

    assert entry is not None
    assert entry.score_percent == 80
    assert entry.earned_points == 16
    assert entry.max_points == 20
    assert entry.is_final is True
    assert entry.passed is True
    metadata = json.loads(entry.metadata_json)
    assert metadata["activity_key"] == "h5p"
    assert metadata["module_type"] == "h5p"

    progress_result = await test_session.execute(
        select(CourseProgress).where(
            CourseProgress.user_id == test_user.id,
            CourseProgress.course_id == course.id,
        )
    )
    course_progress = progress_result.scalars().one()
    assert course_progress.score == 80


@pytest.mark.asyncio
async def test_upsert_module_grade_ignores_modules_without_registry_grade_handler(
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
):
    course = Course(
        title_ru="Курс без runtime grade",
        title_tj="Курс бе runtime grade",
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
        title_ru="Видео модуль",
        title_tj="Модули видео",
        module_type=ModuleType.VIDEO,
        sort_order=1,
        is_required=True,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    progress_service = ProgressService(test_session)
    await progress_service.complete_module(
        user_id=test_user.id,
        module_id=module.id,
    )

    gradebook_service = GradebookService(test_session)
    entry = await gradebook_service.upsert_module_grade(
        user_id=test_user.id,
        course_module_id=module.id,
    )

    assert entry is None


@pytest.mark.asyncio
async def test_get_academic_leaderboard_endpoint_returns_ranked_entries(
    client,
    test_session: AsyncSession,
    test_user: User,
    auth_headers: dict,
    gradebook_quiz_fixture,
):
    _course, _module, quiz, question = gradebook_quiz_fixture
    service = QuizService(test_session)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    answer = QuizAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=80,
    )
    test_session.add(answer)
    await test_session.commit()

    await service.finish_quiz(attempt.id, test_user.id)

    response = await client.get("/api/v1/grades/leaderboard", headers=auth_headers)

    assert response.status_code == 200
    payload = response.json()
    assert payload["scope"] == "global"
    assert len(payload["entries"]) >= 1
    assert payload["entries"][0]["user_id"] == test_user.id
    assert payload["entries"][0]["rank"] == 1
    assert payload["entries"][0]["average_score"] == 80.0
    assert payload["entries"][0]["graded_items_count"] == 1


@pytest.mark.asyncio
async def test_get_my_course_grades_endpoint_returns_course_summary(
    client,
    test_session: AsyncSession,
    test_user: User,
    auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, _module, quiz, question = gradebook_quiz_fixture
    service = QuizService(test_session)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    answer = QuizAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=80,
    )
    test_session.add(answer)
    await test_session.commit()

    await service.finish_quiz(attempt.id, test_user.id)

    response = await client.get("/api/v1/grades/me/courses", headers=auth_headers)

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["course_id"] == course.id
    assert payload[0]["course_title_ru"] == course.title_ru
    assert payload[0]["score"] == 80
    assert payload[0]["graded_items_count"] == 1


@pytest.mark.asyncio
async def test_get_course_gradebook_endpoint_returns_participants(
    client,
    test_session: AsyncSession,
    test_user: User,
    admin_auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, _module, quiz, question = gradebook_quiz_fixture
    service = QuizService(test_session)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    answer = QuizAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=80,
    )
    test_session.add(answer)
    await test_session.commit()

    await service.finish_quiz(attempt.id, test_user.id)

    response = await client.get(f"/api/v1/grades/courses/{course.id}", headers=admin_auth_headers)

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["user_id"] == test_user.id
    assert payload[0]["score"] == 80
    assert payload[0]["graded_items_count"] == 1


@pytest.mark.asyncio
async def test_get_course_leaderboard_endpoint_returns_course_scores(
    client,
    test_session: AsyncSession,
    test_user: User,
    auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, _module, quiz, question = gradebook_quiz_fixture
    service = QuizService(test_session)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    answer = QuizAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=80,
    )
    test_session.add(answer)
    await test_session.commit()

    await service.finish_quiz(attempt.id, test_user.id)

    response = await client.get(
        f"/api/v1/grades/courses/{course.id}/leaderboard",
        headers=auth_headers,
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["entries"]) == 1
    assert payload["entries"][0]["user_id"] == test_user.id
    assert payload["entries"][0]["average_score"] == 80.0
    assert payload["entries"][0]["graded_items_count"] == 1


@pytest.mark.asyncio
async def test_get_course_user_grades_endpoint_returns_course_scoped_summary(
    client,
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
    admin_auth_headers: dict,
    gradebook_quiz_fixture,
    gradebook_assignment_fixture,
):
    course_1, _module_1, quiz, question = gradebook_quiz_fixture
    _course_2, _module_2, assignment, _course_progress = gradebook_assignment_fixture

    quiz_service = QuizService(test_session)
    assignment_service = AssignmentService(test_session)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    answer = QuizAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=80,
    )
    test_session.add(answer)
    await test_session.commit()
    await quiz_service.finish_quiz(attempt.id, test_user.id)

    submission = AssignmentSubmission(
        assignment_id=assignment.id,
        user_id=test_user.id,
        submission_number=1,
        status=AssignmentStatus.submitted,
        text_response="Версия для второй ведомости",
    )
    test_session.add(submission)
    await test_session.commit()
    await test_session.refresh(submission)

    await assignment_service.grade_submission(
        submission.id,
        admin_user.id,
        AssignmentGrade(points_earned=70, feedback="Ок"),
    )

    response = await client.get(
        f"/api/v1/grades/courses/{course_1.id}/users/{test_user.id}",
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_id"] == test_user.id
    assert payload["average_score"] == 80.0
    assert payload["courses_with_grade"] == 1
    assert payload["graded_items_count"] == 1
    assert payload["final_entries_count"] == 1
    assert len(payload["entries"]) == 1
    assert payload["entries"][0]["course_id"] == course_1.id
    assert payload["entries"][0]["score_percent"] == 80


@pytest.mark.asyncio
async def test_create_manual_grade_endpoint_replaces_previous_manual_final(
    client,
    test_session: AsyncSession,
    test_user: User,
    admin_auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, module, _quiz, _question = gradebook_quiz_fixture

    response_1 = await client.post(
        "/api/v1/grades/manual",
        headers=admin_auth_headers,
        json={
            "user_id": test_user.id,
            "course_id": course.id,
            "course_module_id": module.id,
            "score_percent": 60,
            "passed": True,
            "weight": 1.0,
            "metadata": {"note": "Первичная проверка"},
        },
    )
    response_2 = await client.post(
        "/api/v1/grades/manual",
        headers=admin_auth_headers,
        json={
            "user_id": test_user.id,
            "course_id": course.id,
            "course_module_id": module.id,
            "score_percent": 95,
            "passed": True,
            "weight": 1.0,
            "metadata": {"note": "Исправленная оценка"},
        },
    )

    assert response_1.status_code == 201
    assert response_2.status_code == 201
    assert response_2.json()["score_percent"] == 95
    assert response_2.json()["is_final"] is True

    entries_result = await test_session.execute(
        select(GradebookEntry)
        .where(
            GradebookEntry.user_id == test_user.id,
            GradebookEntry.source_type == GradeSourceType.MANUAL.value,
            GradebookEntry.course_id == course.id,
            GradebookEntry.course_module_id == module.id,
        )
        .order_by(GradebookEntry.id.asc())
    )
    entries = list(entries_result.scalars().all())

    assert len(entries) == 2
    assert entries[0].score_percent == 60
    assert entries[0].is_final is False
    assert entries[1].score_percent == 95
    assert entries[1].is_final is True

    progress_result = await test_session.execute(
        select(CourseProgress).where(
            CourseProgress.user_id == test_user.id,
            CourseProgress.course_id == course.id,
        )
    )
    course_progress = progress_result.scalars().first()

    assert course_progress is not None
    assert course_progress.score == 95


@pytest.mark.asyncio
async def test_update_manual_grade_endpoint_reuses_entry_and_clears_conflicting_final(
    client,
    test_session: AsyncSession,
    test_user: User,
    admin_auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, module, _quiz, _question = gradebook_quiz_fixture

    second_module = CourseModule(
        course_id=course.id,
        title_ru="Второй manual модуль",
        title_tj="Модули дуюми manual",
        module_type=ModuleType.H5P,
        sort_order=2,
        is_required=False,
    )
    test_session.add(second_module)
    await test_session.commit()
    await test_session.refresh(second_module)

    response_1 = await client.post(
        "/api/v1/grades/manual",
        headers=admin_auth_headers,
        json={
            "user_id": test_user.id,
            "course_id": course.id,
            "course_module_id": module.id,
            "score_percent": 60,
            "passed": True,
            "weight": 1.0,
            "metadata": {"note": "Первичная проверка"},
        },
    )
    response_2 = await client.post(
        "/api/v1/grades/manual",
        headers=admin_auth_headers,
        json={
            "user_id": test_user.id,
            "course_id": course.id,
            "course_module_id": second_module.id,
            "score_percent": 75,
            "passed": True,
            "weight": 1.0,
            "metadata": {"note": "Отдельная ручная оценка"},
        },
    )

    assert response_1.status_code == 201
    assert response_2.status_code == 201

    created_entry = response_1.json()

    update_response = await client.patch(
        f"/api/v1/grades/manual/{created_entry['id']}",
        headers=admin_auth_headers,
        json={
            "course_id": course.id,
            "course_module_id": second_module.id,
            "score_percent": 92,
            "passed": True,
            "weight": 1.5,
            "source_id": 777,
            "metadata": {"note": "Исправлено после пересмотра"},
        },
    )

    assert update_response.status_code == 200
    payload = update_response.json()
    assert payload["id"] == created_entry["id"]
    assert payload["course_module_id"] == second_module.id
    assert payload["score_percent"] == 92
    assert payload["weight"] == 1.5
    assert payload["source_id"] == 777
    assert payload["is_final"] is True
    assert payload["metadata"]["note"] == "Исправлено после пересмотра"

    entries_result = await test_session.execute(
        select(GradebookEntry)
        .where(
            GradebookEntry.user_id == test_user.id,
            GradebookEntry.source_type == GradeSourceType.MANUAL.value,
            GradebookEntry.course_id == course.id,
        )
        .order_by(GradebookEntry.id.asc())
    )
    entries = list(entries_result.scalars().all())

    assert len(entries) == 2
    assert entries[0].id == created_entry["id"]
    assert entries[0].course_module_id == second_module.id
    assert entries[0].score_percent == 92
    assert entries[0].is_final is True
    assert entries[1].course_module_id == second_module.id
    assert entries[1].score_percent == 75
    assert entries[1].is_final is False

    progress_result = await test_session.execute(
        select(CourseProgress).where(
            CourseProgress.user_id == test_user.id,
            CourseProgress.course_id == course.id,
        )
    )
    course_progress = progress_result.scalars().first()

    assert course_progress is not None
    assert course_progress.score == 92


@pytest.mark.asyncio
async def test_create_daily_grade_endpoint_upserts_and_reports_activity(
    client,
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
    admin_auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, module, quiz, _question = gradebook_quiz_fixture
    target_date = date(2026, 4, 1)

    course_progress = CourseProgress(
        user_id=test_user.id,
        course_id=course.id,
        status=ProgressStatus.IN_PROGRESS,
        progress_percent=45,
        started_at=datetime(2026, 4, 1, 9, 0, 0),
        last_accessed_at=datetime(2026, 4, 1, 15, 30, 0),
    )
    test_session.add(course_progress)
    await test_session.commit()
    await test_session.refresh(course_progress)

    module_progress = ModuleProgress(
        user_id=test_user.id,
        course_module_id=module.id,
        course_progress_id=course_progress.id,
        status=ProgressStatus.COMPLETED,
        progress_percent=100,
        started_at=datetime(2026, 4, 1, 10, 0, 0),
        completed_at=datetime(2026, 4, 1, 11, 15, 0),
        last_accessed_at=datetime(2026, 4, 1, 11, 15, 0),
    )
    quiz_attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=2,
        status="completed",
        total_questions=10,
        answered_questions=10,
        total_points=100,
        earned_points=92,
        score_percent=92,
        passed=True,
        started_at=datetime(2026, 4, 1, 12, 0, 0),
        finished_at=datetime(2026, 4, 1, 12, 18, 0),
    )
    test_session.add(module_progress)
    test_session.add(quiz_attempt)
    await test_session.commit()

    response_1 = await client.post(
        "/api/v1/grades/daily",
        headers=admin_auth_headers,
        json={
            "user_id": test_user.id,
            "course_id": course.id,
            "grade_value": 3,
            "grade_date": target_date.isoformat(),
            "note": "Нормально",
        },
    )
    response_2 = await client.post(
        "/api/v1/grades/daily",
        headers=admin_auth_headers,
        json={
            "user_id": test_user.id,
            "course_id": course.id,
            "grade_value": 5,
            "grade_date": target_date.isoformat(),
            "note": "Исправлено",
        },
    )

    assert response_1.status_code == 201
    assert response_2.status_code == 201
    assert response_2.json()["grade_value"] == 5
    assert response_2.json()["course_id"] == course.id

    entries_result = await test_session.execute(
        select(DailyGradeEntry).where(
            DailyGradeEntry.user_id == test_user.id,
            DailyGradeEntry.course_id == course.id,
            DailyGradeEntry.grade_date == target_date,
        )
    )
    entries = list(entries_result.scalars().all())

    assert len(entries) == 1
    assert entries[0].grade_value == 5
    assert entries[0].note == "Исправлено"

    history_result = await test_session.execute(
        select(DailyGradeEntryHistory)
        .where(DailyGradeEntryHistory.daily_grade_entry_id == entries[0].id)
        .order_by(DailyGradeEntryHistory.changed_at.asc(), DailyGradeEntryHistory.id.asc())
    )
    history_entries = list(history_result.scalars().all())
    assert len(history_entries) == 2
    assert history_entries[0].action == "created"
    assert history_entries[0].previous_grade_value is None
    assert history_entries[0].new_grade_value == 3
    assert history_entries[1].action == "updated"
    assert history_entries[1].previous_grade_value == 3
    assert history_entries[1].new_grade_value == 5

    report_response = await client.get(
        f"/api/v1/grades/users/{test_user.id}/daily",
        headers=admin_auth_headers,
        params={"date": target_date.isoformat(), "course_id": course.id},
    )

    assert report_response.status_code == 200
    payload = report_response.json()
    assert payload["user_id"] == test_user.id
    assert payload["date"] == target_date.isoformat()
    assert payload["had_course_activity"] is True
    assert len(payload["daily_grades"]) == 1
    assert payload["daily_grades"][0]["grade_value"] == 5
    assert payload["daily_grades"][0]["note"] == "Исправлено"
    assert payload["daily_grades"][0]["graded_by_name"] == admin_user.full_name
    assert len(payload["daily_grades"][0]["history"]) == 2
    assert payload["daily_grades"][0]["history"][0]["action"] == "updated"
    assert len(payload["active_courses"]) == 1
    assert payload["active_courses"][0]["course_id"] == course.id
    assert payload["active_courses"][0]["progress_percent"] == 45
    assert payload["active_courses"][0]["activity_count"] >= 4
    assert {
        event["event_type"]
        for event in payload["active_courses"][0]["events"]
    } >= {"course_started", "course_accessed", "module_completed", "quiz_attempt_finished"}
    assert payload["available_dates"][0]["date"] == target_date.isoformat()
    assert payload["available_dates"][0]["has_course_activity"] is True
    assert payload["available_dates"][0]["has_daily_grades"] is True


@pytest.mark.asyncio
async def test_get_my_daily_grades_endpoint_returns_daily_marks(
    client,
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
    auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, _module, _quiz, _question = gradebook_quiz_fixture
    target_date = date(2026, 4, 2)
    gradebook_service = GradebookService(test_session)

    await gradebook_service.set_daily_grade(
        user_id=test_user.id,
        course_id=course.id,
        grade_value=4,
        grade_date=target_date,
        graded_by=admin_user.id,
        note="Стабильно",
    )

    course_progress = CourseProgress(
        user_id=test_user.id,
        course_id=course.id,
        status=ProgressStatus.IN_PROGRESS,
        progress_percent=70,
        started_at=datetime(2026, 4, 2, 8, 0, 0),
        last_accessed_at=datetime(2026, 4, 2, 12, 15, 0),
    )
    test_session.add(course_progress)
    await test_session.commit()

    response = await client.get(
        "/api/v1/grades/me/daily",
        headers=auth_headers,
        params={"date": target_date.isoformat()},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_id"] == test_user.id
    assert payload["date"] == target_date.isoformat()
    assert payload["had_course_activity"] is True
    assert len(payload["daily_grades"]) == 1
    assert payload["daily_grades"][0]["course_id"] == course.id
    assert payload["daily_grades"][0]["grade_value"] == 4
    assert payload["daily_grades"][0]["note"] == "Стабильно"
    assert len(payload["active_courses"]) == 1
    assert payload["active_courses"][0]["course_id"] == course.id


@pytest.mark.asyncio
async def test_daily_grade_report_filters_available_dates(
    client,
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
    admin_auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, module, quiz, _question = gradebook_quiz_fixture
    gradebook_service = GradebookService(test_session)

    both_date = date(2026, 4, 2)
    grade_only_date = date(2026, 4, 1)
    activity_only_date = date(2026, 4, 3)

    await gradebook_service.set_daily_grade(
        user_id=test_user.id,
        course_id=course.id,
        grade_value=5,
        grade_date=both_date,
        graded_by=admin_user.id,
        note="Есть и активность, и оценка",
    )
    await gradebook_service.set_daily_grade(
        user_id=test_user.id,
        course_id=course.id,
        grade_value=4,
        grade_date=grade_only_date,
        graded_by=admin_user.id,
        note="Только оценка",
    )

    course_progress = CourseProgress(
        user_id=test_user.id,
        course_id=course.id,
        status=ProgressStatus.IN_PROGRESS,
        progress_percent=60,
        started_at=datetime(2026, 3, 30, 9, 0, 0),
        last_accessed_at=datetime(2026, 4, 2, 14, 0, 0),
    )
    test_session.add(course_progress)
    await test_session.commit()
    await test_session.refresh(course_progress)

    module_progress = ModuleProgress(
        user_id=test_user.id,
        course_module_id=module.id,
        course_progress_id=course_progress.id,
        status=ProgressStatus.COMPLETED,
        progress_percent=100,
        completed_at=datetime(2026, 4, 2, 15, 0, 0),
    )
    quiz_attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="completed",
        total_questions=10,
        answered_questions=10,
        total_points=100,
        earned_points=88,
        score_percent=88,
        passed=True,
        started_at=datetime(2026, 4, 3, 11, 0, 0),
        finished_at=datetime(2026, 4, 3, 11, 20, 0),
    )
    test_session.add(module_progress)
    test_session.add(quiz_attempt)
    await test_session.commit()

    both_response = await client.get(
        f"/api/v1/grades/users/{test_user.id}/daily",
        headers=admin_auth_headers,
        params={
            "date": both_date.isoformat(),
            "course_id": course.id,
            "only_days_with_activity": True,
            "only_days_with_grades": True,
        },
    )
    assert both_response.status_code == 200
    assert [item["date"] for item in both_response.json()["available_dates"]] == [both_date.isoformat()]

    activity_response = await client.get(
        f"/api/v1/grades/users/{test_user.id}/daily",
        headers=admin_auth_headers,
        params={
            "date": both_date.isoformat(),
            "course_id": course.id,
            "only_days_with_activity": True,
        },
    )
    assert activity_response.status_code == 200
    assert [item["date"] for item in activity_response.json()["available_dates"]] == [
        activity_only_date.isoformat(),
        both_date.isoformat(),
        "2026-03-30",
    ]

    grades_response = await client.get(
        f"/api/v1/grades/users/{test_user.id}/daily",
        headers=admin_auth_headers,
        params={
            "date": both_date.isoformat(),
            "course_id": course.id,
            "only_days_with_grades": True,
        },
    )
    assert grades_response.status_code == 200
    assert [item["date"] for item in grades_response.json()["available_dates"]] == [
        both_date.isoformat(),
        grade_only_date.isoformat(),
    ]


@pytest.mark.asyncio
async def test_get_user_grade_summaries_endpoint_returns_batch_summary(
    client,
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
    admin_auth_headers: dict,
    gradebook_quiz_fixture,
):
    _course, _module, quiz, question = gradebook_quiz_fixture
    service = QuizService(test_session)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        attempt_number=1,
        status="in_progress",
        total_questions=1,
        total_points=100,
    )
    test_session.add(attempt)
    await test_session.commit()
    await test_session.refresh(attempt)

    answer = QuizAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        user_answer="a",
        is_correct=True,
        points_earned=80,
    )
    test_session.add(answer)
    await test_session.commit()

    await service.finish_quiz(attempt.id, test_user.id)

    response = await client.get(
        f"/api/v1/grades/summaries?user_ids={test_user.id},{admin_user.id}",
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 2
    assert payload[0]["user_id"] == test_user.id
    assert payload[0]["average_score"] == 80.0
    assert payload[0]["courses_with_grade"] == 1
    assert payload[0]["graded_items_count"] == 1
    assert payload[0]["final_entries_count"] == 1
    assert payload[1]["user_id"] == admin_user.id
    assert payload[1]["average_score"] is None
    assert payload[1]["courses_with_grade"] == 0
    assert payload[1]["graded_items_count"] == 0
    assert payload[1]["final_entries_count"] == 0


@pytest.mark.asyncio
async def test_get_user_grade_summaries_endpoint_forbids_learner(
    client,
    auth_headers: dict,
    test_user: User,
):
    response = await client.get(
        f"/api/v1/grades/summaries?user_ids={test_user.id}",
        headers=auth_headers,
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_academic_leaderboard_uses_graded_items_count_as_tiebreak(
    client,
    test_session: AsyncSession,
    admin_user: User,
    test_user: User,
    auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, module, _quiz, _question = gradebook_quiz_fixture
    gradebook_service = GradebookService(test_session)

    second_module = CourseModule(
        course_id=course.id,
        title_ru="Manual рейтинг модуль",
        title_tj="Модули manual рейтинг",
        module_type=ModuleType.H5P,
        sort_order=2,
        is_required=True,
    )
    test_session.add(second_module)

    other_user = User(
        phone="992901234569",
        full_name="Второй Ученик",
        first_name="Второй",
        last_name="Ученик",
        employee_code="EMP002",
        store_id=test_user.store_id,
        system_role="learner",
        status=UserStatus.ACTIVE,
        is_active=True,
        language_pref=LanguagePreference.RU,
    )
    test_session.add(other_user)
    await test_session.commit()
    await test_session.refresh(second_module)
    await test_session.refresh(other_user)

    await gradebook_service.set_manual_grade(
        user_id=test_user.id,
        course_id=course.id,
        course_module_id=module.id,
        score_percent=80,
        graded_by=admin_user.id,
        passed=True,
    )
    await gradebook_service.set_manual_grade(
        user_id=test_user.id,
        course_id=course.id,
        course_module_id=second_module.id,
        score_percent=80,
        graded_by=admin_user.id,
        passed=True,
    )
    await gradebook_service.set_manual_grade(
        user_id=other_user.id,
        course_id=course.id,
        course_module_id=module.id,
        score_percent=80,
        graded_by=admin_user.id,
        passed=True,
    )

    response = await client.get("/api/v1/grades/leaderboard", headers=auth_headers)

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["entries"]) >= 2
    assert payload["entries"][0]["user_id"] == test_user.id
    assert payload["entries"][0]["average_score"] == 80.0
    assert payload["entries"][0]["completed_courses"] == 1
    assert payload["entries"][0]["graded_items_count"] == 2
    assert payload["entries"][1]["user_id"] == other_user.id
    assert payload["entries"][1]["average_score"] == 80.0
    assert payload["entries"][1]["completed_courses"] == 1
    assert payload["entries"][1]["graded_items_count"] == 1


@pytest.mark.asyncio
async def test_learner_cannot_open_admin_user_gradebook_endpoint(
    client,
    auth_headers: dict,
    test_user: User,
):
    response = await client.get(
        f"/api/v1/grades/users/{test_user.id}",
        headers=auth_headers,
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_learner_cannot_open_admin_course_gradebook_endpoint(
    client,
    auth_headers: dict,
    gradebook_quiz_fixture,
):
    course, _module, _quiz, _question = gradebook_quiz_fixture

    response = await client.get(
        f"/api/v1/grades/courses/{course.id}",
        headers=auth_headers,
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_learner_cannot_create_manual_grade(
    client,
    auth_headers: dict,
    test_user: User,
    gradebook_quiz_fixture,
):
    course, module, _quiz, _question = gradebook_quiz_fixture

    response = await client.post(
        "/api/v1/grades/manual",
        headers=auth_headers,
        json={
            "user_id": test_user.id,
            "course_id": course.id,
            "course_module_id": module.id,
            "score_percent": 75,
            "passed": True,
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_learner_cannot_create_daily_grade(
    client,
    auth_headers: dict,
    test_user: User,
    gradebook_quiz_fixture,
):
    course, _module, _quiz, _question = gradebook_quiz_fixture

    response = await client.post(
        "/api/v1/grades/daily",
        headers=auth_headers,
        json={
            "user_id": test_user.id,
            "course_id": course.id,
            "grade_value": 4,
            "grade_date": "2026-04-03",
        },
    )

    assert response.status_code == 403
