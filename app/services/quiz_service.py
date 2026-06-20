"""
Quiz, Survey, and Assignment service.
"""

import logging
from datetime import datetime
from typing import Optional, List, Dict, Any
import json
import random

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, and_, or_
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)

from app.models.quiz import (
    Question, QuestionCategory, Quiz, QuizQuestion, QuizAttempt, QuizAnswer,
    Survey, SurveyQuestion, SurveyResponse,
    Assignment, AssignmentSubmission, AssignmentStatus, QuestionType
)
from app.schemas.quiz import (
    QuestionCreate, QuestionUpdate, QuestionOptionCreate,
    QuizCreate, QuizUpdate, QuizQuestionAdd,
    SurveyCreate, SurveyUpdate, SurveyQuestionCreate,
    AssignmentCreate, AssignmentUpdate, AssignmentGrade,
    QuestionReadLearner
)


class QuestionService:
    """Question bank service."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_category(
        self,
        name_ru: str,
        name_tj: str,
        created_by: int,
        parent_id: Optional[int] = None,
        description_ru: Optional[str] = None,
        description_tj: Optional[str] = None,
    ) -> QuestionCategory:
        """Create question category."""
        category = QuestionCategory(
            name_ru=name_ru,
            name_tj=name_tj,
            parent_id=parent_id,
            description_ru=description_ru,
            description_tj=description_tj,
            created_by=created_by,
        )
        self.session.add(category)
        await self.session.commit()
        await self.session.refresh(category)
        return category

    async def get_categories(self, parent_id: Optional[int] = None) -> List[QuestionCategory]:
        """Get categories."""
        query = select(QuestionCategory)
        if parent_id is not None:
            query = query.where(QuestionCategory.parent_id == parent_id)
        else:
            query = query.where(QuestionCategory.parent_id.is_(None))
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def create_question(
        self,
        data: QuestionCreate,
        created_by: int,
    ) -> Question:
        """Create question."""
        question = Question(
            category_id=data.category_id,
            question_ru=data.question_ru,
            question_tj=data.question_tj,
            explanation_ru=data.explanation_ru,
            explanation_tj=data.explanation_tj,
            question_type=data.question_type,
            points=data.points,
            difficulty=data.difficulty,
            time_limit_seconds=data.time_limit_seconds,
            image_url=data.image_url,
            audio_url=data.audio_url,
            video_url=data.video_url,
            correct_answer=data.correct_answer,
            tags=data.tags,
            created_by=created_by,
        )

        # Convert options to JSON
        if data.options:
            options_list = [
                {
                    "id": i,
                    "text_ru": opt.text_ru,
                    "text_tj": opt.text_tj,
                    "is_correct": opt.is_correct,
                    "image_url": opt.image_url,
                }
                for i, opt in enumerate(data.options)
            ]
            question.options_json = json.dumps(options_list, ensure_ascii=False)

            # Auto-set correct_answer for choice questions
            if data.question_type in [QuestionType.single_choice, QuestionType.multiple_choice]:
                correct_ids = [str(i) for i, opt in enumerate(data.options) if opt.is_correct]
                question.correct_answer = ",".join(correct_ids)

        self.session.add(question)
        await self.session.commit()
        await self.session.refresh(question)
        return question

    async def get_question(self, question_id: int) -> Optional[Question]:
        """Get question by ID."""
        result = await self.session.execute(
            select(Question).where(Question.id == question_id)
        )
        return result.scalar_one_or_none()

    async def get_questions(
        self,
        category_id: Optional[int] = None,
        question_type: Optional[QuestionType] = None,
        difficulty: Optional[int] = None,
        tags: Optional[str] = None,
        is_active: bool = True,
        skip: int = 0,
        limit: int = 50,
    ) -> List[Question]:
        """Get questions with filters."""
        query = select(Question).where(Question.is_active == is_active)

        if category_id is not None:
            query = query.where(Question.category_id == category_id)
        if question_type:
            query = query.where(Question.question_type == question_type)
        if difficulty:
            query = query.where(Question.difficulty == difficulty)
        if tags:
            query = query.where(Question.tags.contains(tags))

        query = query.offset(skip).limit(limit).order_by(Question.created_at.desc())
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_question(
        self,
        question_id: int,
        data: QuestionUpdate,
    ) -> Optional[Question]:
        """Update question."""
        question = await self.get_question(question_id)
        if not question:
            return None

        update_data = data.model_dump(exclude_unset=True)

        # Handle options
        if "options" in update_data and update_data["options"]:
            options_list = [
                {
                    "id": i,
                    "text_ru": opt["text_ru"],
                    "text_tj": opt["text_tj"],
                    "is_correct": opt.get("is_correct", False),
                    "image_url": opt.get("image_url"),
                }
                for i, opt in enumerate(update_data["options"])
            ]
            question.options_json = json.dumps(options_list, ensure_ascii=False)

            # Update correct_answer
            if question.question_type in [QuestionType.single_choice, QuestionType.multiple_choice]:
                correct_ids = [str(i) for i, opt in enumerate(update_data["options"]) if opt.get("is_correct")]
                question.correct_answer = ",".join(correct_ids)

            del update_data["options"]

        for field, value in update_data.items():
            setattr(question, field, value)

        question.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(question)
        return question

    async def delete_question(self, question_id: int) -> bool:
        """Soft delete question."""
        question = await self.get_question(question_id)
        if not question:
            return False

        question.is_active = False
        question.updated_at = utc_now()
        await self.session.commit()
        return True


class QuizService:
    """Quiz service."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def _build_attempt_question_ids(self, quiz: Quiz) -> List[int]:
        """Build question order for a quiz attempt."""
        quiz_questions = await self.get_quiz_questions(quiz.id)
        question_ids = [qq.question_id for qq in quiz_questions]

        if quiz.randomize_questions:
            random.shuffle(question_ids)

        if quiz.questions_count and quiz.questions_count < len(question_ids):
            question_ids = question_ids[:quiz.questions_count]

        return question_ids

    async def _calculate_total_points(self, question_ids: List[int]) -> int:
        """Calculate total points for a set of questions."""
        if not question_ids:
            return 0

        result = await self.session.execute(
            select(func.coalesce(func.sum(Question.points), 0))
            .where(Question.id.in_(question_ids))
        )
        return int(result.scalar() or 0)

    async def _ensure_attempt_question_order(
        self,
        attempt: QuizAttempt,
        quiz: Optional[Quiz] = None,
    ) -> List[int]:
        """Ensure attempt has a valid question order and synced totals."""
        quiz = quiz or await self.get_quiz(attempt.quiz_id)
        if not quiz:
            raise ValueError("Quiz not found")

        question_ids: Optional[List[int]] = None

        if attempt.question_order_json:
            try:
                parsed = json.loads(attempt.question_order_json)
                if isinstance(parsed, list):
                    normalized_ids = [int(item) for item in parsed]
                    question_ids = normalized_ids
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                logger.warning(
                    "Invalid question_order_json for attempt %s: %s",
                    attempt.id,
                    exc,
                )

        if question_ids is None:
            question_ids = await self._build_attempt_question_ids(quiz)

        total_points = await self._calculate_total_points(question_ids)
        serialized_order = json.dumps(question_ids)

        if (
            attempt.question_order_json != serialized_order
            or attempt.total_questions != len(question_ids)
            or attempt.total_points != total_points
        ):
            attempt.question_order_json = serialized_order
            attempt.total_questions = len(question_ids)
            attempt.total_points = total_points
            attempt.updated_at = utc_now()
            self.session.add(attempt)
            await self.session.commit()
            await self.session.refresh(attempt)

        return question_ids

    async def create_quiz(
        self,
        data: QuizCreate,
        created_by: int,
    ) -> Quiz:
        """Create quiz."""
        quiz = Quiz(
            course_module_id=data.course_module_id,
            title_ru=data.title_ru,
            title_tj=data.title_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            instructions_ru=data.instructions_ru,
            instructions_tj=data.instructions_tj,
            quiz_type=data.quiz_type,
            time_limit_minutes=data.time_limit_minutes,
            time_per_question=data.time_per_question,
            max_attempts=data.max_attempts,
            attempts_delay_hours=data.attempts_delay_hours,
            passing_score=data.passing_score,
            show_score=data.show_score,
            show_correct_answers=data.show_correct_answers,
            show_explanations=data.show_explanations,
            questions_count=data.questions_count,
            randomize_questions=data.randomize_questions,
            randomize_answers=data.randomize_answers,
            allow_back_navigation=data.allow_back_navigation,
            allow_skip=data.allow_skip,
            require_camera=data.require_camera,
            require_fullscreen=data.require_fullscreen,
            block_copy_paste=data.block_copy_paste,
            created_by=created_by,
        )
        self.session.add(quiz)
        await self.session.commit()
        await self.session.refresh(quiz)

        # Add questions if provided
        if data.question_ids:
            for i, qid in enumerate(data.question_ids):
                await self.add_question(quiz.id, qid, sort_order=i)

        return quiz

    async def get_quiz(self, quiz_id: int) -> Optional[Quiz]:
        """Get quiz by ID."""
        result = await self.session.execute(
            select(Quiz).where(Quiz.id == quiz_id)
        )
        return result.scalar_one_or_none()

    async def get_quizzes(
        self,
        course_module_id: Optional[int] = None,
        quiz_type: Optional[str] = None,
        is_published: Optional[bool] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> List[Quiz]:
        """Get quizzes with filters."""
        query = select(Quiz).where(Quiz.is_active == True)

        if course_module_id is not None:
            query = query.where(Quiz.course_module_id == course_module_id)
        if quiz_type:
            query = query.where(Quiz.quiz_type == quiz_type)
        if is_published is not None:
            query = query.where(Quiz.is_published == is_published)

        query = query.offset(skip).limit(limit).order_by(Quiz.created_at.desc())
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_quiz(
        self,
        quiz_id: int,
        data: QuizUpdate,
    ) -> Optional[Quiz]:
        """Update quiz."""
        quiz = await self.get_quiz(quiz_id)
        if not quiz:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(quiz, field, value)

        quiz.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(quiz)
        return quiz

    async def publish_quiz(self, quiz_id: int) -> Optional[Quiz]:
        """Publish quiz."""
        quiz = await self.get_quiz(quiz_id)
        if not quiz:
            return None

        quiz.is_published = True
        quiz.published_at = utc_now()
        await self.session.commit()
        await self.session.refresh(quiz)
        return quiz

    async def add_question(
        self,
        quiz_id: int,
        question_id: int,
        sort_order: Optional[int] = None,
        points_override: Optional[int] = None,
        is_required: bool = True,
    ) -> QuizQuestion:
        """Add question to quiz."""
        if sort_order is None:
            # Get max sort_order
            result = await self.session.execute(
                select(func.max(QuizQuestion.sort_order))
                .where(QuizQuestion.quiz_id == quiz_id)
            )
            max_order = result.scalar() or 0
            sort_order = max_order + 1

        qq = QuizQuestion(
            quiz_id=quiz_id,
            question_id=question_id,
            sort_order=sort_order,
            points_override=points_override,
            is_required=is_required,
        )
        self.session.add(qq)
        await self.session.commit()
        await self.session.refresh(qq)
        return qq

    async def remove_question(self, quiz_id: int, question_id: int) -> bool:
        """Remove question from quiz."""
        result = await self.session.execute(
            select(QuizQuestion).where(
                QuizQuestion.quiz_id == quiz_id,
                QuizQuestion.question_id == question_id
            )
        )
        qq = result.scalar_one_or_none()
        if not qq:
            return False

        await self.session.delete(qq)
        await self.session.commit()
        return True

    async def reorder_questions(
        self,
        quiz_id: int,
        question_order: List[int],  # List of question IDs in new order
    ) -> bool:
        """Reorder quiz questions."""
        for i, question_id in enumerate(question_order):
            result = await self.session.execute(
                select(QuizQuestion).where(
                    QuizQuestion.quiz_id == quiz_id,
                    QuizQuestion.question_id == question_id
                )
            )
            qq = result.scalar_one_or_none()
            if qq:
                qq.sort_order = i

        await self.session.commit()
        return True

    async def get_quiz_questions(self, quiz_id: int) -> List[QuizQuestion]:
        """Get quiz questions in order."""
        result = await self.session.execute(
            select(QuizQuestion)
            .where(QuizQuestion.quiz_id == quiz_id)
            .order_by(QuizQuestion.sort_order)
        )
        return list(result.scalars().all())

    async def get_quiz_stats(self, quiz_id: int) -> Dict[str, Any]:
        """Get quiz statistics."""
        # Total questions and points
        result = await self.session.execute(
            select(
                func.count(QuizQuestion.id),
                func.sum(Question.points)
            )
            .join(Question, Question.id == QuizQuestion.question_id)
            .where(QuizQuestion.quiz_id == quiz_id)
        )
        count, total_points = result.one()

        return {
            "total_questions": count or 0,
            "total_points": total_points or 0,
        }

    # ============ Quiz Attempts ============

    async def _check_enrollment_deadline(self, course_module_id: int, user_id: int):
        """Check if user's enrollment deadline has passed for this quiz's course."""
        from app.models.course import CourseModule
        from app.models.learning_path import Enrollment, LearningPathItem

        # Get course from module
        module_result = await self.session.execute(
            select(CourseModule.course_id).where(CourseModule.id == course_module_id)
        )
        course_id = module_result.scalar_one_or_none()
        if not course_id:
            return  # No course linked, skip check

        # Find enrollments that include this course
        enrollment_result = await self.session.execute(
            select(Enrollment)
            .join(LearningPathItem, Enrollment.learning_path_id == LearningPathItem.learning_path_id)
            .where(
                LearningPathItem.course_id == course_id,
                Enrollment.user_id == user_id,
                Enrollment.deadline_at.isnot(None)
            )
            .order_by(Enrollment.deadline_at.desc())
            .limit(1)
        )
        enrollment = enrollment_result.scalar_one_or_none()

        if enrollment and enrollment.deadline_at:
            if utc_now() > enrollment.deadline_at:
                raise ValueError("Срок сдачи истёк. Обратитесь к администратору.")

    async def start_quiz(
        self,
        quiz_id: int,
        user_id: int,
    ) -> QuizAttempt:
        """Start a quiz attempt."""
        quiz = await self.get_quiz(quiz_id)
        if not quiz:
            raise ValueError("Quiz not found")

        # Check enrollment deadline if quiz is part of a course
        if quiz.course_module_id:
            await self._check_enrollment_deadline(quiz.course_module_id, user_id)

        # Check for existing in_progress attempt — reuse it
        existing_result = await self.session.execute(
            select(QuizAttempt).where(
                QuizAttempt.quiz_id == quiz_id,
                QuizAttempt.user_id == user_id,
                QuizAttempt.status == "in_progress"
            ).order_by(QuizAttempt.started_at.desc()).limit(1)
        )
        existing_attempt = existing_result.scalar_one_or_none()
        if existing_attempt:
            await self._ensure_attempt_question_order(existing_attempt, quiz)
            return existing_attempt

        # Count only finished attempts for limit check
        result = await self.session.execute(
            select(func.count(QuizAttempt.id)).where(
                QuizAttempt.quiz_id == quiz_id,
                QuizAttempt.user_id == user_id,
                QuizAttempt.status != "in_progress"
            )
        )
        attempt_count = result.scalar() or 0

        # Only enforce limit if max_attempts > 0 (0 = unlimited)
        if quiz.max_attempts > 0 and attempt_count >= quiz.max_attempts:
            raise ValueError("Maximum attempts reached")

        question_ids = await self._build_attempt_question_ids(quiz)
        if not question_ids:
            raise ValueError("В тесте пока нет вопросов")

        total_points = await self._calculate_total_points(question_ids)

        # Create attempt
        attempt = QuizAttempt(
            quiz_id=quiz_id,
            user_id=user_id,
            attempt_number=attempt_count + 1,
            total_questions=len(question_ids),
            total_points=total_points,
            question_order_json=json.dumps(question_ids),
        )
        self.session.add(attempt)
        await self.session.commit()
        await self.session.refresh(attempt)

        return attempt

    async def get_attempt_questions(
        self,
        attempt: QuizAttempt,
        randomize_answers: bool = True,
    ) -> List[Dict[str, Any]]:
        """Get questions for an attempt (without correct answers)."""
        question_ids = await self._ensure_attempt_question_order(attempt)
        if not question_ids:
            return []

        result = await self.session.execute(
            select(Question).where(Question.id.in_(question_ids))
        )
        questions = {q.id: q for q in result.scalars().all()}

        # Return in attempt order
        question_list = []
        for qid in question_ids:
            q = questions.get(qid)
            if q:
                options: List[Dict[str, Any]] = []
                if q.options_json:
                    try:
                        raw_options = json.loads(q.options_json)
                        if isinstance(raw_options, list):
                            options = [opt for opt in raw_options if isinstance(opt, dict)]
                    except (TypeError, ValueError, json.JSONDecodeError) as exc:
                        logger.warning(
                            "Failed to parse options_json for question %s: %s",
                            q.id,
                            exc,
                        )

                if options:
                    if randomize_answers and q.question_type in {
                        QuestionType.single_choice,
                        QuestionType.multiple_choice,
                        QuestionType.true_false,
                    }:
                        random.shuffle(options)
                    options = [{k: v for k, v in opt.items() if k != "is_correct"} for opt in options]

                question_list.append({
                    "id": q.id,
                    "question_ru": q.question_ru,
                    "question_tj": q.question_tj,
                    "question_type": q.question_type.value if hasattr(q.question_type, 'value') else str(q.question_type),
                    "points": q.points,
                    "time_limit_seconds": q.time_limit_seconds,
                    "image_url": q.image_url,
                    "audio_url": q.audio_url,
                    "video_url": q.video_url,
                    "options": options,
                })

        return question_list

    async def submit_answer(
        self,
        attempt_id: int,
        user_id: int,
        question_id: int,
        answer: str,
        time_spent_seconds: int = 0,
    ) -> QuizAnswer:
        """Submit answer to a question."""
        # Get attempt
        result = await self.session.execute(
            select(QuizAttempt).where(
                QuizAttempt.id == attempt_id,
                QuizAttempt.user_id == user_id
            )
        )
        attempt = result.scalar_one_or_none()
        if not attempt or attempt.status != "in_progress":
            raise ValueError("Invalid attempt")

        # Check time limit before accepting answer
        quiz = await self.get_quiz(attempt.quiz_id)
        if quiz.time_limit_minutes:
            elapsed_seconds = (utc_now() - attempt.started_at).total_seconds()
            allowed_seconds = quiz.time_limit_minutes * 60
            if elapsed_seconds > allowed_seconds:
                # Auto-finish with timeout
                attempt.status = "timed_out"
                attempt.finished_at = utc_now()
                attempt.passed = False
                if attempt.total_points > 0:
                    attempt.score_percent = round((attempt.earned_points / attempt.total_points) * 100)
                await self.session.commit()
                raise ValueError("Время на тест истекло")

        # Get question
        result = await self.session.execute(
            select(Question).where(Question.id == question_id)
        )
        question = result.scalar_one_or_none()
        if not question:
            raise ValueError("Question not found")

        # Check if already answered
        result = await self.session.execute(
            select(QuizAnswer).where(
                QuizAnswer.attempt_id == attempt_id,
                QuizAnswer.question_id == question_id
            )
        )
        existing = result.scalar_one_or_none()

        # Grade answer
        is_correct = self._grade_answer(question, answer)
        points_earned = question.points if is_correct else 0

        # Check per-question time limit (override points if exceeded)
        question_timed_out = False
        if question.time_limit_seconds and time_spent_seconds > question.time_limit_seconds:
            question_timed_out = True
            points_earned = 0  # No points for timed out questions
            logger.warning(
                f"Question {question_id} time limit exceeded: "
                f"{time_spent_seconds}s > {question.time_limit_seconds}s"
            )

        if existing:
            # Update existing answer
            existing.user_answer = answer
            existing.is_correct = is_correct
            existing.points_earned = points_earned
            existing.time_spent_seconds = time_spent_seconds
            existing.answered_at = utc_now()
            existing.updated_at = utc_now()
            quiz_answer = existing
        else:
            # Create new answer
            quiz_answer = QuizAnswer(
                attempt_id=attempt_id,
                question_id=question_id,
                user_answer=answer,
                is_correct=is_correct,
                points_earned=points_earned,
                time_spent_seconds=time_spent_seconds,
                answered_at=utc_now(),
            )
            self.session.add(quiz_answer)

        # Flush to ensure the new/updated answer is visible to the stats query
        # (session uses autoflush=False)
        await self.session.flush()

        # Update attempt stats
        result = await self.session.execute(
            select(
                func.count(QuizAnswer.id),
                func.sum(QuizAnswer.points_earned),
                func.count(QuizAnswer.id).filter(QuizAnswer.is_correct == True)
            )
            .where(QuizAnswer.attempt_id == attempt_id)
        )
        answered, earned, correct = result.one()

        attempt.answered_questions = answered or 0
        attempt.earned_points = earned or 0
        attempt.correct_answers = correct or 0
        attempt.time_spent_seconds += time_spent_seconds
        attempt.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(quiz_answer)
        return quiz_answer

    def _grade_answer(self, question: Question, user_answer: str) -> bool:
        """Grade an answer."""
        answer = user_answer.strip().lower()

        # For choice-based questions, derive correct answer from options_json if correct_answer is empty
        if question.question_type in [QuestionType.single_choice, QuestionType.multiple_choice, QuestionType.true_false]:
            correct_answer = question.correct_answer
            if not correct_answer and question.options_json:
                try:
                    options = json.loads(question.options_json)
                    correct_ids = [str(opt.get("id", i)) for i, opt in enumerate(options) if opt.get("is_correct")]
                    correct_answer = ",".join(correct_ids)
                except Exception as e:
                    logger.error(f"Failed to parse options_json for question {question.id}: {e}")
            if not correct_answer:
                return False
            correct = correct_answer.strip().lower()
            if question.question_type == QuestionType.multiple_choice:
                return set(answer.split(",")) == set(correct.split(","))
            return answer == correct

        if not question.correct_answer:
            return False

        correct = question.correct_answer.strip().lower()

        if question.question_type in [QuestionType.text_input, QuestionType.fill_blank]:
            # Support multiple correct answers
            if correct.startswith("["):
                try:
                    correct_answers = json.loads(question.correct_answer)
                    return answer in [a.strip().lower() for a in correct_answers]
                except Exception:
                    return answer == correct
            return answer == correct

        # For other types (scale, rating, text_area) - manual grading needed
        return False

    async def finish_quiz(
        self,
        attempt_id: int,
        user_id: int,
    ) -> QuizAttempt:
        """Finish quiz attempt."""
        result = await self.session.execute(
            select(QuizAttempt).where(
                QuizAttempt.id == attempt_id,
                QuizAttempt.user_id == user_id
            )
        )
        attempt = result.scalar_one_or_none()
        if not attempt:
            raise ValueError("Invalid attempt")
        if attempt.status in {"completed", "timed_out"}:
            return attempt
        if attempt.status != "in_progress":
            raise ValueError("Invalid attempt")

        # Get quiz for passing score
        quiz = await self.get_quiz(attempt.quiz_id)

        # Recalculate stats from actual answers (safety measure)
        stats_result = await self.session.execute(
            select(
                func.count(QuizAnswer.id),
                func.coalesce(func.sum(QuizAnswer.points_earned), 0),
                func.count(QuizAnswer.id).filter(QuizAnswer.is_correct == True)
            )
            .where(QuizAnswer.attempt_id == attempt_id)
        )
        answered, earned, correct = stats_result.one()
        attempt.answered_questions = answered or 0
        attempt.earned_points = int(earned) if earned else 0
        attempt.correct_answers = correct or 0

        # Check time limit
        is_timed_out = False
        if quiz.time_limit_minutes:
            elapsed_seconds = (utc_now() - attempt.started_at).total_seconds()
            allowed_seconds = quiz.time_limit_minutes * 60
            if elapsed_seconds > allowed_seconds:
                is_timed_out = True

        # Calculate final score
        score_percent = 0
        if attempt.total_points > 0:
            score_percent = round((attempt.earned_points / attempt.total_points) * 100)

        attempt.finished_at = utc_now()
        attempt.score_percent = score_percent

        if is_timed_out:
            attempt.status = "timed_out"
            attempt.passed = False
        else:
            attempt.status = "completed"
            attempt.passed = score_percent >= quiz.passing_score

        await self.session.commit()
        await self.session.refresh(attempt)

        try:
            if attempt.passed and quiz.quiz_type != "survey":
                from app.services.gamification_service import GamificationService
                gamification_service = GamificationService(self.session)
                await gamification_service.record_quiz_pass(
                    user_id=user_id,
                    quiz_id=quiz.id,
                    score_percent=score_percent,
                )

                # Complete the linked course module on the backend as well.
                # This avoids losing course/module completion points when the
                # frontend follow-up progress call is skipped or fails.
                if quiz.course_module_id:
                    from app.services.learning_path_service import ProgressService
                    progress_service = ProgressService(self.session)
                    await progress_service.complete_module(
                        user_id=user_id,
                        module_id=quiz.course_module_id,
                        score=score_percent,
                        passed=True,
                        completion_source="assessment",
                    )

            if quiz.quiz_type == "graded":
                from app.services.gradebook_service import GradebookService

                gradebook_service = GradebookService(self.session)
                await gradebook_service.upsert_quiz_grade(attempt.id)
        except Exception:
            logger.exception(
                "Post-finish quiz side effects failed for attempt %s",
                attempt.id,
            )
            await self.session.rollback()
            await self.session.refresh(attempt)

        return attempt

    async def get_user_attempts(
        self,
        quiz_id: int,
        user_id: int,
    ) -> List[QuizAttempt]:
        """Get user's attempts for a quiz."""
        result = await self.session.execute(
            select(QuizAttempt)
            .where(
                QuizAttempt.quiz_id == quiz_id,
                QuizAttempt.user_id == user_id
            )
            .order_by(QuizAttempt.attempt_number)
        )
        return list(result.scalars().all())

    # ============ Proctoring Methods ============

    async def record_proctoring_violation(
        self,
        attempt_id: int,
        user_id: int,
        violation_type: str,
        severity: int = 1,
        details: Optional[str] = None,
        client_timestamp: Optional[datetime] = None,
        user_agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Record a proctoring violation."""
        from app.models.quiz import ProctoringViolation, ProctoringViolationType

        # Verify attempt belongs to user and is in progress
        result = await self.session.execute(
            select(QuizAttempt).where(
                QuizAttempt.id == attempt_id,
                QuizAttempt.user_id == user_id,
                QuizAttempt.status == "in_progress"
            )
        )
        attempt = result.scalar_one_or_none()
        if not attempt:
            raise ValueError("Invalid attempt")

        # Get quiz to check proctoring settings
        quiz = await self.get_quiz(attempt.quiz_id)

        # Create violation record
        try:
            vtype = ProctoringViolationType(violation_type)
        except ValueError:
            vtype = ProctoringViolationType.TAB_SWITCH  # Default

        violation = ProctoringViolation(
            attempt_id=attempt_id,
            violation_type=vtype,
            severity=severity,
            details=details,
            client_timestamp=client_timestamp,
            user_agent=user_agent,
        )
        self.session.add(violation)

        # Update attempt violation count
        attempt.proctoring_violations += 1

        # Update proctoring data JSON
        proctoring_data = {}
        if attempt.proctoring_data_json:
            proctoring_data = json.loads(attempt.proctoring_data_json)

        if 'violations_by_type' not in proctoring_data:
            proctoring_data['violations_by_type'] = {}

        vtype_key = violation_type
        proctoring_data['violations_by_type'][vtype_key] = \
            proctoring_data['violations_by_type'].get(vtype_key, 0) + 1
        proctoring_data['last_violation_at'] = utc_now().isoformat()

        attempt.proctoring_data_json = json.dumps(proctoring_data)

        await self.session.commit()

        # Check if should auto-terminate
        max_violations = 10  # Configurable threshold
        should_terminate = attempt.proctoring_violations >= max_violations

        return {
            'violation_recorded': True,
            'total_violations': attempt.proctoring_violations,
            'should_terminate': should_terminate,
            'message': 'Нарушение зафиксировано' if not should_terminate else 'Тест будет завершён из-за многочисленных нарушений'
        }

    async def get_proctoring_status(
        self,
        attempt_id: int,
        user_id: int,
    ) -> Dict[str, Any]:
        """Get current proctoring status for an attempt."""
        result = await self.session.execute(
            select(QuizAttempt).where(
                QuizAttempt.id == attempt_id,
                QuizAttempt.user_id == user_id
            )
        )
        attempt = result.scalar_one_or_none()
        if not attempt:
            raise ValueError("Attempt not found")

        quiz = await self.get_quiz(attempt.quiz_id)

        violations_by_type = {}
        if attempt.proctoring_data_json:
            data = json.loads(attempt.proctoring_data_json)
            violations_by_type = data.get('violations_by_type', {})

        max_violations = 10
        is_flagged = attempt.proctoring_violations >= 3  # Flag after 3 violations

        return {
            'attempt_id': attempt_id,
            'require_camera': quiz.require_camera,
            'require_fullscreen': quiz.require_fullscreen,
            'block_copy_paste': quiz.block_copy_paste,
            'total_violations': attempt.proctoring_violations,
            'violations_by_type': violations_by_type,
            'is_flagged': is_flagged,
            'max_violations_allowed': max_violations,
        }

    async def process_proctoring_heartbeat(
        self,
        attempt_id: int,
        user_id: int,
        is_fullscreen: bool,
        camera_active: bool,
        face_detected: bool,
        faces_count: int = 1,
    ) -> Dict[str, Any]:
        """Process proctoring heartbeat from client."""
        result = await self.session.execute(
            select(QuizAttempt).where(
                QuizAttempt.id == attempt_id,
                QuizAttempt.user_id == user_id,
                QuizAttempt.status == "in_progress"
            )
        )
        attempt = result.scalar_one_or_none()
        if not attempt:
            return {'valid': False, 'error': 'Invalid attempt'}

        quiz = await self.get_quiz(attempt.quiz_id)
        violations = []

        # Check fullscreen requirement
        if quiz.require_fullscreen and not is_fullscreen:
            violations.append('fullscreen_exit')

        # Check camera requirements
        if quiz.require_camera:
            if not camera_active:
                violations.append('camera_blocked')
            elif not face_detected:
                violations.append('face_not_detected')
            elif faces_count > 1:
                violations.append('multiple_faces')

        # Record any violations
        for v in violations:
            await self.record_proctoring_violation(
                attempt_id=attempt_id,
                user_id=user_id,
                violation_type=v,
                severity=2,
                details=f"Heartbeat check: {v}",
            )

        return {
            'valid': True,
            'violations_detected': violations,
            'total_violations': attempt.proctoring_violations + len(violations),
        }

    async def get_proctoring_report(
        self,
        attempt_id: int,
    ) -> Dict[str, Any]:
        """Get full proctoring report for an attempt (admin)."""
        from app.models.quiz import ProctoringViolation
        from app.models.user import User

        result = await self.session.execute(
            select(QuizAttempt).where(QuizAttempt.id == attempt_id)
        )
        attempt = result.scalar_one_or_none()
        if not attempt:
            raise ValueError("Attempt not found")

        # Get user
        user_result = await self.session.execute(
            select(User).where(User.id == attempt.user_id)
        )
        user = user_result.scalar_one_or_none()

        # Get quiz
        quiz = await self.get_quiz(attempt.quiz_id)

        # Get all violations
        violations_result = await self.session.execute(
            select(ProctoringViolation)
            .where(ProctoringViolation.attempt_id == attempt_id)
            .order_by(ProctoringViolation.created_at)
        )
        violations = violations_result.scalars().all()

        # Build summary
        summary = {}
        for v in violations:
            vtype = v.violation_type.value if hasattr(v.violation_type, 'value') else str(v.violation_type)
            summary[vtype] = summary.get(vtype, 0) + 1

        return {
            'attempt_id': attempt_id,
            'user_id': attempt.user_id,
            'user_name': user.full_name if user else 'Unknown',
            'quiz_title': quiz.title_ru,
            'started_at': attempt.started_at,
            'finished_at': attempt.finished_at,
            'total_violations': attempt.proctoring_violations,
            'is_flagged': attempt.proctoring_violations >= 3,
            'violations': [
                {
                    'id': v.id,
                    'violation_type': v.violation_type.value if hasattr(v.violation_type, 'value') else str(v.violation_type),
                    'severity': v.severity,
                    'details': v.details,
                    'client_timestamp': v.client_timestamp,
                    'created_at': v.created_at,
                }
                for v in violations
            ],
            'summary': summary,
        }


class SurveyService:
    """Survey service."""

    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _has_answer_value(value: Any) -> bool:
        """Check whether a survey answer should count as filled."""
        if value is None:
            return False
        if isinstance(value, str):
            return bool(value.strip())
        if isinstance(value, (list, tuple, set, dict)):
            return len(value) > 0
        return True

    async def create_survey(
        self,
        data: SurveyCreate,
        created_by: int,
    ) -> Survey:
        """Create survey with questions."""
        survey = Survey(
            course_id=data.course_id,
            title_ru=data.title_ru,
            title_tj=data.title_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            is_anonymous=data.is_anonymous,
            allow_multiple_submissions=data.allow_multiple_submissions,
            show_results=data.show_results,
            target_role_id=data.target_role_id,
            target_store_ids=data.target_store_ids,
            start_date=data.start_date,
            end_date=data.end_date,
            created_by=created_by,
        )
        self.session.add(survey)
        await self.session.commit()
        await self.session.refresh(survey)

        # Add questions
        if data.questions:
            for i, q in enumerate(data.questions):
                await self.add_question(survey.id, q, sort_order=i)

        return survey

    async def get_survey(self, survey_id: int) -> Optional[Survey]:
        """Get survey by ID."""
        result = await self.session.execute(
            select(Survey).where(Survey.id == survey_id)
        )
        return result.scalar_one_or_none()

    async def get_surveys(
        self,
        course_id: Optional[int] = None,
        is_published: Optional[bool] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> List[Survey]:
        """Get surveys."""
        query = select(Survey).where(Survey.is_active == True)

        if course_id is not None:
            query = query.where(Survey.course_id == course_id)
        if is_published is not None:
            query = query.where(Survey.is_published == is_published)

        query = query.offset(skip).limit(limit).order_by(Survey.created_at.desc())
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_survey(
        self,
        survey_id: int,
        data: SurveyUpdate,
    ) -> Optional[Survey]:
        """Update survey."""
        survey = await self.get_survey(survey_id)
        if not survey:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(survey, field, value)

        survey.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(survey)
        return survey

    async def publish_survey(self, survey_id: int) -> Optional[Survey]:
        """Publish survey."""
        survey = await self.get_survey(survey_id)
        if not survey:
            return None

        survey.is_published = True
        survey.published_at = utc_now()
        await self.session.commit()
        await self.session.refresh(survey)
        return survey

    async def add_question(
        self,
        survey_id: int,
        data: SurveyQuestionCreate,
        sort_order: int = 0,
    ) -> SurveyQuestion:
        """Add question to survey."""
        sq = SurveyQuestion(
            survey_id=survey_id,
            question_ru=data.question_ru,
            question_tj=data.question_tj,
            question_type=data.question_type,
            is_required=data.is_required,
            sort_order=sort_order,
            options_json=json.dumps(data.options, ensure_ascii=False) if data.options else None,
        )
        self.session.add(sq)
        await self.session.commit()
        await self.session.refresh(sq)
        return sq

    async def get_survey_questions(self, survey_id: int) -> List[SurveyQuestion]:
        """Get survey questions."""
        result = await self.session.execute(
            select(SurveyQuestion)
            .where(SurveyQuestion.survey_id == survey_id)
            .order_by(SurveyQuestion.sort_order)
        )
        return list(result.scalars().all())

    async def submit_response(
        self,
        survey_id: int,
        answers: Dict[str, Any],
        user_id: Optional[int] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> SurveyResponse:
        """Submit survey response."""
        survey = await self.get_survey(survey_id)
        if not survey:
            raise ValueError("Survey not found")

        questions = await self.get_survey_questions(survey_id)
        missing_required = [
            question.id
            for question in questions
            if question.is_required
            and not self._has_answer_value(
                answers.get(str(question.id), answers.get(question.id))
            )
        ]
        if missing_required:
            raise ValueError("Заполните обязательные вопросы")

        # Check if already submitted (if not allowing multiple)
        if not survey.allow_multiple_submissions:
            if user_id:
                # For authenticated users, check by user_id
                result = await self.session.execute(
                    select(SurveyResponse).where(
                        SurveyResponse.survey_id == survey_id,
                        SurveyResponse.user_id == user_id
                    )
                )
                if result.scalar_one_or_none():
                    raise ValueError("Already submitted")
            elif ip_address:
                # For anonymous users, check by IP address
                result = await self.session.execute(
                    select(SurveyResponse).where(
                        SurveyResponse.survey_id == survey_id,
                        SurveyResponse.ip_address == ip_address
                    )
                )
                if result.scalar_one_or_none():
                    raise ValueError("Already submitted from this IP")

        response = SurveyResponse(
            survey_id=survey_id,
            user_id=None if survey.is_anonymous else user_id,
            answers_json=json.dumps(answers, ensure_ascii=False),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.session.add(response)
        await self.session.commit()
        await self.session.refresh(response)
        return response

    async def get_survey_results(self, survey_id: int) -> Dict[str, Any]:
        """Get aggregated survey results."""
        questions = await self.get_survey_questions(survey_id)

        result = await self.session.execute(
            select(SurveyResponse)
            .where(SurveyResponse.survey_id == survey_id)
        )
        responses = list(result.scalars().all())

        total_responses = len(responses)

        # Aggregate answers
        question_results = []
        for q in questions:
            answer_counts = {}
            for resp in responses:
                answers = json.loads(resp.answers_json)
                answer = answers.get(str(q.id))
                if answer:
                    if isinstance(answer, list):
                        for a in answer:
                            answer_counts[a] = answer_counts.get(a, 0) + 1
                    else:
                        answer_counts[answer] = answer_counts.get(answer, 0) + 1

            question_results.append({
                "question_id": q.id,
                "question_ru": q.question_ru,
                "question_tj": q.question_tj,
                "question_type": q.question_type.value if hasattr(q.question_type, 'value') else str(q.question_type),
                "options": json.loads(q.options_json) if q.options_json else [],
                "answers": answer_counts,
            })

        return {
            "survey_id": survey_id,
            "total_responses": total_responses,
            "questions": question_results,
        }


class AssignmentService:
    """Assignment service."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_assignment(
        self,
        data: AssignmentCreate,
        created_by: int,
    ) -> Assignment:
        """Create assignment."""
        assignment = Assignment(
            course_module_id=data.course_module_id,
            title_ru=data.title_ru,
            title_tj=data.title_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            instructions_ru=data.instructions_ru,
            instructions_tj=data.instructions_tj,
            assignment_type=data.assignment_type,
            max_points=data.max_points,
            passing_points=data.passing_points,
            max_file_size_mb=data.max_file_size_mb,
            allowed_extensions=data.allowed_extensions,
            max_files=data.max_files,
            allow_late_submission=data.allow_late_submission,
            late_penalty_percent=data.late_penalty_percent,
            max_late_days=data.max_late_days,
            allow_resubmission=data.allow_resubmission,
            max_submissions=data.max_submissions,
            require_grading=data.require_grading,
            rubric_json=data.rubric_json,
            default_deadline_days=data.default_deadline_days,
            created_by=created_by,
        )
        self.session.add(assignment)
        await self.session.commit()
        await self.session.refresh(assignment)
        return assignment

    async def get_assignment(self, assignment_id: int) -> Optional[Assignment]:
        """Get assignment by ID."""
        result = await self.session.execute(
            select(Assignment).where(Assignment.id == assignment_id)
        )
        return result.scalar_one_or_none()

    async def get_assignments(
        self,
        course_module_id: Optional[int] = None,
        is_published: Optional[bool] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> List[Assignment]:
        """Get assignments."""
        query = select(Assignment).where(Assignment.is_active == True)

        if course_module_id is not None:
            query = query.where(Assignment.course_module_id == course_module_id)
        if is_published is not None:
            query = query.where(Assignment.is_published == is_published)

        query = query.offset(skip).limit(limit).order_by(Assignment.created_at.desc())
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_assignment(
        self,
        assignment_id: int,
        data: AssignmentUpdate,
    ) -> Optional[Assignment]:
        """Update assignment."""
        assignment = await self.get_assignment(assignment_id)
        if not assignment:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(assignment, field, value)

        assignment.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(assignment)
        return assignment

    async def publish_assignment(self, assignment_id: int) -> Optional[Assignment]:
        """Publish assignment."""
        assignment = await self.get_assignment(assignment_id)
        if not assignment:
            return None

        assignment.is_published = True
        assignment.published_at = utc_now()
        await self.session.commit()
        await self.session.refresh(assignment)
        return assignment

    async def get_or_create_submission(
        self,
        assignment_id: int,
        user_id: int,
    ) -> AssignmentSubmission:
        """Get or create assignment submission."""
        result = await self.session.execute(
            select(AssignmentSubmission)
            .where(
                AssignmentSubmission.assignment_id == assignment_id,
                AssignmentSubmission.user_id == user_id,
                AssignmentSubmission.status.in_([
                    AssignmentStatus.not_started,
                    AssignmentStatus.in_progress,
                    AssignmentStatus.returned
                ])
            )
            .order_by(AssignmentSubmission.submission_number.desc())
            .limit(1)
        )
        submission = result.scalar_one_or_none()

        if not submission:
            # Get submission count
            result = await self.session.execute(
                select(func.count(AssignmentSubmission.id))
                .where(
                    AssignmentSubmission.assignment_id == assignment_id,
                    AssignmentSubmission.user_id == user_id
                )
            )
            count = result.scalar() or 0

            submission = AssignmentSubmission(
                assignment_id=assignment_id,
                user_id=user_id,
                submission_number=count + 1,
            )
            self.session.add(submission)
            await self.session.commit()
            await self.session.refresh(submission)

        return submission

    async def update_submission(
        self,
        submission_id: int,
        user_id: int,
        text_response: Optional[str] = None,
        link_url: Optional[str] = None,
        files_json: Optional[str] = None,
        submit: bool = False,
    ) -> AssignmentSubmission:
        """Update submission."""
        result = await self.session.execute(
            select(AssignmentSubmission).where(
                AssignmentSubmission.id == submission_id,
                AssignmentSubmission.user_id == user_id
            )
        )
        submission = result.scalar_one_or_none()
        if not submission:
            raise ValueError("Submission not found")

        if submission.status not in [
            AssignmentStatus.not_started,
            AssignmentStatus.in_progress,
            AssignmentStatus.returned
        ]:
            raise ValueError("Cannot modify submitted assignment")

        if text_response is not None:
            submission.text_response = text_response
        if link_url is not None:
            submission.link_url = link_url
        if files_json is not None:
            submission.files_json = files_json

        submission.status = AssignmentStatus.in_progress

        if submit:
            submission.status = AssignmentStatus.submitted
            submission.submitted_at = utc_now()

            # Check if late
            assignment = await self.get_assignment(submission.assignment_id)
            # TODO: Check deadline from enrollment

        submission.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(submission)
        return submission

    async def grade_submission(
        self,
        submission_id: int,
        grader_id: int,
        data: AssignmentGrade,
    ) -> AssignmentSubmission:
        """Grade assignment submission."""
        result = await self.session.execute(
            select(AssignmentSubmission).where(
                AssignmentSubmission.id == submission_id
            )
        )
        submission = result.scalar_one_or_none()
        if not submission:
            raise ValueError("Submission not found")

        if submission.status != AssignmentStatus.submitted:
            raise ValueError("Assignment not submitted")

        assignment = await self.get_assignment(submission.assignment_id)

        if data.return_for_revision:
            submission.status = AssignmentStatus.returned
            submission.grader_feedback = data.feedback
        else:
            submission.status = AssignmentStatus.graded
            submission.points_earned = data.points_earned
            submission.passed = data.points_earned >= assignment.passing_points
            submission.grader_feedback = data.feedback
            if data.rubric_scores:
                submission.rubric_scores_json = json.dumps(data.rubric_scores)

        submission.graded_by = grader_id
        submission.graded_at = utc_now()
        submission.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(submission)

        score_percent = None
        if submission.points_earned is not None and assignment.max_points > 0:
            score_percent = round((submission.points_earned / assignment.max_points) * 100)

        if assignment.course_module_id and not data.return_for_revision:
            from app.services.learning_path_service import ProgressService

            progress_service = ProgressService(self.session)
            if submission.passed:
                await progress_service.complete_module(
                    user_id=submission.user_id,
                    module_id=assignment.course_module_id,
                    score=score_percent,
                    passed=True,
                    completion_source="assessment",
                )
            else:
                await progress_service.update_module_progress(
                    user_id=submission.user_id,
                    module_id=assignment.course_module_id,
                    score=score_percent,
                    passed=False,
                )

        from app.services.gradebook_service import GradebookService

        gradebook_service = GradebookService(self.session)
        await gradebook_service.upsert_assignment_grade(submission.id)
        return submission

    async def get_submissions_for_grading(
        self,
        assignment_id: int,
        skip: int = 0,
        limit: int = 50,
    ) -> List[AssignmentSubmission]:
        """Get submissions pending grading."""
        result = await self.session.execute(
            select(AssignmentSubmission)
            .where(
                AssignmentSubmission.assignment_id == assignment_id,
                AssignmentSubmission.status == AssignmentStatus.submitted
            )
            .order_by(AssignmentSubmission.submitted_at)
            .offset(skip)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_user_submissions(
        self,
        assignment_id: int,
        user_id: int,
    ) -> List[AssignmentSubmission]:
        """Get user's submissions for an assignment."""
        result = await self.session.execute(
            select(AssignmentSubmission)
            .where(
                AssignmentSubmission.assignment_id == assignment_id,
                AssignmentSubmission.user_id == user_id
            )
            .order_by(AssignmentSubmission.submission_number)
        )
        return list(result.scalars().all())
