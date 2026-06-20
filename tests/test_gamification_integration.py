import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.course import Course, CourseModule, CourseStatus, CourseType, ModuleType
from app.models.gamification import PointTransaction, PointTransactionType, UserPoints
from app.models.learning_path import CourseProgress, ProgressStatus
from app.models.quiz import Question, QuestionCategory, QuestionType, Quiz, QuizAttempt, QuizAnswer, QuizQuestion, QuizType
from app.models.user import User
from app.services.learning_path_service import ProgressService
from app.services.quiz_service import QuizService


@pytest.fixture
async def simple_course_module(
    test_session: AsyncSession,
    admin_user: User,
):
    course = Course(
        title_ru="Курс интеграции",
        title_tj="Курси интегратсия",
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
        title_ru="Модуль 1",
        title_tj="Модули 1",
        module_type=ModuleType.TEXT,
        sort_order=1,
        is_required=True,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)
    return course, module


@pytest.fixture
async def quiz_with_question(
    test_session: AsyncSession,
    admin_user: User,
):
    category = QuestionCategory(
        name_ru="Тестовая категория",
        name_tj="Категорияи санҷишӣ",
        created_by=admin_user.id,
    )
    test_session.add(category)
    await test_session.commit()
    await test_session.refresh(category)

    course = Course(
        title_ru="Курс с квизом",
        title_tj="Курс бо квиз",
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
        title_ru="Квиз модуль",
        title_tj="Модули квиз",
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
        question_ru="Вопрос",
        question_tj="Савол",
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
        title_ru="Интеграционный квиз",
        title_tj="Квизи интегратсионӣ",
        passing_score=70,
        is_active=True,
        created_by=admin_user.id,
    )
    test_session.add(quiz)
    await test_session.commit()
    await test_session.refresh(quiz)

    return quiz, question


@pytest.mark.asyncio
async def test_complete_module_awards_module_and_course_points_once(
    test_session: AsyncSession,
    test_user: User,
    simple_course_module,
):
    course, module = simple_course_module
    service = ProgressService(test_session)

    await service.complete_module(test_user.id, module.id)
    await service.complete_module(test_user.id, module.id)

    points_result = await test_session.execute(
        select(UserPoints).where(UserPoints.user_id == test_user.id)
    )
    user_points = points_result.scalar_one()

    transactions_result = await test_session.execute(
        select(PointTransaction).where(PointTransaction.user_id == test_user.id)
    )
    transactions = list(transactions_result.scalars().all())

    course_progress_result = await test_session.execute(
        select(CourseProgress).where(
            CourseProgress.user_id == test_user.id,
            CourseProgress.course_id == course.id,
        )
    )
    course_progress = course_progress_result.scalar_one()

    assert user_points.total_earned == 110
    assert user_points.current_balance == 110
    assert user_points.courses_completed == 1
    assert course_progress.status == ProgressStatus.COMPLETED
    assert len(transactions) == 2
    assert sum(t.transaction_type == PointTransactionType.MODULE_COMPLETED for t in transactions) == 1
    assert sum(t.transaction_type == PointTransactionType.COURSE_COMPLETED for t in transactions) == 1
    assert sum(t.reference_type == "course_module" and t.reference_id == module.id for t in transactions) == 1
    assert sum(t.reference_type == "course" and t.reference_id == course.id for t in transactions) == 1


@pytest.mark.asyncio
async def test_video_module_requires_watch_threshold_before_completion(
    test_session: AsyncSession,
    test_user: User,
    admin_user: User,
):
    course = Course(
        title_ru="Видео курс",
        title_tj="Курси видео",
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
        min_watch_percent=80,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    service = ProgressService(test_session)

    with pytest.raises(ValueError, match="80%"):
        await service.complete_module(test_user.id, module.id)

    await service.update_module_progress(
        user_id=test_user.id,
        module_id=module.id,
        progress_percent=79,
    )
    with pytest.raises(ValueError, match="80%"):
        await service.complete_module(test_user.id, module.id)

    progress = await service.update_module_progress(
        user_id=test_user.id,
        module_id=module.id,
        progress_percent=80,
    )
    assert progress.status == ProgressStatus.IN_PROGRESS

    completed_progress = await service.complete_module(test_user.id, module.id)
    assert completed_progress.status == ProgressStatus.COMPLETED


@pytest.mark.asyncio
async def test_scorm_module_uses_runtime_completion_rules(
    test_session: AsyncSession,
    test_user: User,
    admin_user: User,
):
    course = Course(
        title_ru="SCORM курс",
        title_tj="Курси SCORM",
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
        title_ru="SCORM модуль",
        title_tj="Модули SCORM",
        module_type=ModuleType.SCORM,
        sort_order=1,
        is_required=True,
        completion_type="auto",
        pass_score=70,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    service = ProgressService(test_session)

    with pytest.raises(ValueError, match="автоматически"):
        await service.complete_module(test_user.id, module.id)

    blocked_progress = await service.complete_module(
        test_user.id,
        module.id,
        score=65,
        passed=False,
        completion_source="runtime",
    )
    assert blocked_progress.status != ProgressStatus.COMPLETED

    completed_progress = await service.complete_module(
        test_user.id,
        module.id,
        score=85,
        passed=True,
        completion_source="runtime",
    )
    assert completed_progress.status == ProgressStatus.COMPLETED
    assert completed_progress.passed is True


@pytest.mark.asyncio
async def test_quiz_module_blocks_manual_completion_until_attempt_result(
    test_session: AsyncSession,
    test_user: User,
    admin_user: User,
):
    course = Course(
        title_ru="Курс с тестом",
        title_tj="Курс бо санҷиш",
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
        title_ru="Тестовый модуль",
        title_tj="Модули санҷиш",
        module_type=ModuleType.QUIZ,
        sort_order=1,
        is_required=True,
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    service = ProgressService(test_session)

    with pytest.raises(ValueError, match="результату прохождения"):
        await service.complete_module(test_user.id, module.id)

    blocked_progress = await service.complete_module(
        test_user.id,
        module.id,
        passed=False,
        completion_source="runtime",
    )
    assert blocked_progress.status != ProgressStatus.COMPLETED

    completed_progress = await service.complete_module(
        test_user.id,
        module.id,
        passed=True,
        completion_source="runtime",
    )
    assert completed_progress.status == ProgressStatus.COMPLETED
    assert completed_progress.passed is True


@pytest.mark.asyncio
async def test_finish_quiz_awards_pass_once_and_perfect_once_per_quiz(
    test_session: AsyncSession,
    test_user: User,
    quiz_with_question,
):
    quiz, question = quiz_with_question
    service = QuizService(test_session)

    attempt_1 = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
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

    result_1 = await service.finish_quiz(attempt_1.id, test_user.id)

    attempt_2 = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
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

    result_2 = await service.finish_quiz(attempt_2.id, test_user.id)

    points_result = await test_session.execute(
        select(UserPoints).where(UserPoints.user_id == test_user.id)
    )
    user_points = points_result.scalar_one()

    transactions_result = await test_session.execute(
        select(PointTransaction)
        .where(PointTransaction.user_id == test_user.id)
        .order_by(PointTransaction.id)
    )
    transactions = list(transactions_result.scalars().all())

    assert result_1.passed is True
    assert result_1.score_percent == 80
    assert result_2.passed is True
    assert result_2.score_percent == 100
    assert user_points.total_earned == 180
    assert user_points.current_balance == 180
    assert user_points.courses_completed == 1
    assert user_points.quizzes_passed == 1
    assert sum(t.transaction_type == PointTransactionType.QUIZ_PASSED for t in transactions) == 1
    assert sum(t.transaction_type == PointTransactionType.QUIZ_PERFECT for t in transactions) == 1
    assert sum(t.transaction_type == PointTransactionType.MODULE_COMPLETED for t in transactions) == 1
    assert sum(t.transaction_type == PointTransactionType.COURSE_COMPLETED for t in transactions) == 1
    assert sum(t.reference_type == "quiz" and t.reference_id == quiz.id for t in transactions) == 2


@pytest.mark.asyncio
async def test_start_quiz_repairs_in_progress_attempt_without_question_order(
    test_session: AsyncSession,
    test_user: User,
    quiz_with_question,
):
    quiz, question = quiz_with_question

    quiz_question = QuizQuestion(
        quiz_id=quiz.id,
        question_id=question.id,
        sort_order=0,
        is_required=True,
    )
    test_session.add(quiz_question)
    await test_session.commit()

    broken_attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=test_user.id,
        status="in_progress",
        total_questions=0,
        total_points=0,
        question_order_json=None,
    )
    test_session.add(broken_attempt)
    await test_session.commit()
    await test_session.refresh(broken_attempt)

    service = QuizService(test_session)
    attempt = await service.start_quiz(quiz.id, test_user.id)
    questions = await service.get_attempt_questions(attempt, randomize_answers=False)

    await test_session.refresh(attempt)

    assert attempt.id == broken_attempt.id
    assert attempt.question_order_json == f"[{question.id}]"
    assert attempt.total_questions == 1
    assert attempt.total_points == 100
    assert len(questions) == 1
    assert questions[0]["id"] == question.id


@pytest.mark.asyncio
async def test_course_completion_threshold_uses_required_modules(
    test_session: AsyncSession,
    test_user: User,
    admin_user: User,
):
    course = Course(
        title_ru="Курс с порогом",
        title_tj="Курс бо остона",
        course_type=CourseType.STANDARD,
        status=CourseStatus.PUBLISHED,
        is_public=True,
        completion_threshold=50,
        completion_points=250,
        created_by=admin_user.id,
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)

    module_1 = CourseModule(
        course_id=course.id,
        title_ru="Обязательный модуль 1",
        title_tj="Модули ҳатмии 1",
        module_type=ModuleType.TEXT,
        sort_order=1,
        is_required=True,
    )
    module_2 = CourseModule(
        course_id=course.id,
        title_ru="Обязательный модуль 2",
        title_tj="Модули ҳатмии 2",
        module_type=ModuleType.TEXT,
        sort_order=2,
        is_required=True,
    )
    optional_module = CourseModule(
        course_id=course.id,
        title_ru="Необязательный модуль",
        title_tj="Модули ғайриҳатмӣ",
        module_type=ModuleType.TEXT,
        sort_order=3,
        is_required=False,
    )
    test_session.add(module_1)
    test_session.add(module_2)
    test_session.add(optional_module)
    await test_session.commit()
    await test_session.refresh(module_1)

    service = ProgressService(test_session)
    await service.complete_module(test_user.id, module_1.id)

    points_result = await test_session.execute(
        select(UserPoints).where(UserPoints.user_id == test_user.id)
    )
    user_points = points_result.scalar_one()

    course_progress_result = await test_session.execute(
        select(CourseProgress).where(
            CourseProgress.user_id == test_user.id,
            CourseProgress.course_id == course.id,
        )
    )
    course_progress = course_progress_result.scalar_one()

    assert user_points.total_earned == 260
    assert user_points.current_balance == 260
    assert user_points.courses_completed == 1
    assert course_progress.status == ProgressStatus.COMPLETED
    assert course_progress.total_modules == 2
    assert course_progress.completed_modules == 1
    assert course_progress.progress_percent == 50
