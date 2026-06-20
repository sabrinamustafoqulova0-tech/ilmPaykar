"""
Course Service - course management.
"""

import json
import logging
from datetime import datetime
from typing import Optional, List, Tuple

from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import select, func, delete

from app.models.course import (
    Course,
    CourseModule,
    CourseCategory,
    CourseVersion,
    CourseStatus,
    ModuleType,
)
from app.activities import (
    CourseLifecycleHandler,
    get_activity_definition,
    get_activity_definition_for_course_delete_handler,
    get_legacy_module_type_for_activity,
    normalize_activity_key,
)
from app.models.user import User
from app.models.store import Store
from app.models.audit_log import AuditLog, AuditActionType
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


class CourseService:
    """Service for course management."""

    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _table_name(model_or_name) -> str:
        if isinstance(model_or_name, str):
            return model_or_name
        return model_or_name.__tablename__

    async def _get_existing_tables(self) -> set[str]:
        connection = await self.session.connection()
        return set(
            await connection.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
        )

    async def _execute_if_tables_exist(self, statement, existing_tables: set[str], *required_tables):
        required = {self._table_name(table) for table in required_tables}
        missing = sorted(required - existing_tables)
        if missing:
            logger.warning(
                "Skipping course delete step because table(s) are missing: %s",
                ", ".join(missing),
            )
            return None
        return await self.session.execute(statement)

    @staticmethod
    def _parse_module_config(config_json: Optional[str]) -> dict:
        """Parse module config JSON safely."""
        if not config_json:
            return {}
        try:
            data = json.loads(config_json)
        except (TypeError, ValueError, json.JSONDecodeError):
            logger.warning("Failed to parse module config_json during clone")
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _get_module_activity_key(module: CourseModule) -> Optional[str]:
        """Resolve canonical activity key for a course module."""
        return normalize_activity_key(
            getattr(module, "activity_key", None),
            module.module_type,
        )

    async def _get_module_quiz_id(
        self,
        module_id: int,
        config: dict,
    ) -> Optional[int]:
        """Resolve linked quiz ID for a module."""
        quiz_id = config.get("quiz_id")
        if isinstance(quiz_id, int):
            return quiz_id

        from app.models.quiz import Quiz

        result = await self.session.execute(
            select(Quiz.id)
            .where(Quiz.course_module_id == module_id)
            .order_by(Quiz.id.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _get_module_survey_id(
        self,
        module_id: int,
        config: dict,
    ) -> Optional[int]:
        """Resolve linked survey ID for a module."""
        del module_id

        survey_id = config.get("survey_id")
        return survey_id if isinstance(survey_id, int) else None

    async def _get_linked_config_ids_for_modules(
        self,
        module_ids: List[int],
        existing_tables: set[str],
        activity_key: str,
    ) -> List[int]:
        """Collect linked entity IDs for config-backed module activities."""
        if not module_ids:
            return []

        definition = get_activity_definition(activity_key)
        if definition is None or not definition.linked_config_key:
            return []

        result = await self._execute_if_tables_exist(
            select(CourseModule.config_json).where(CourseModule.id.in_(module_ids)),
            existing_tables,
            CourseModule,
        )
        if not result:
            return []

        linked_ids: set[int] = set()
        for config_json in result.scalars().all():
            config = self._parse_module_config(config_json)
            linked_id = config.get(definition.linked_config_key)
            if isinstance(linked_id, int):
                linked_ids.add(linked_id)

        return sorted(linked_ids)

    async def _delete_surveys(
        self,
        survey_ids: List[int],
        existing_tables: set[str],
    ) -> None:
        """Delete surveys and their related records."""
        if not survey_ids:
            return

        from app.models.quiz import Survey, SurveyResponse, SurveyQuestion

        await self._execute_if_tables_exist(
            delete(SurveyResponse).where(SurveyResponse.survey_id.in_(survey_ids)),
            existing_tables,
            SurveyResponse,
        )
        await self._execute_if_tables_exist(
            delete(SurveyQuestion).where(SurveyQuestion.survey_id.in_(survey_ids)),
            existing_tables,
            SurveyQuestion,
        )
        await self._execute_if_tables_exist(
            delete(Survey).where(Survey.id.in_(survey_ids)),
            existing_tables,
            Survey,
        )

    async def _get_module_assignment_id(
        self,
        module_id: int,
        config: dict,
    ) -> Optional[int]:
        """Resolve linked assignment ID for a module."""
        assignment_id = config.get("assignment_id")
        if isinstance(assignment_id, int):
            return assignment_id

        from app.models.quiz import Assignment

        result = await self.session.execute(
            select(Assignment.id)
            .where(Assignment.course_module_id == module_id)
            .order_by(Assignment.id.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _resolve_clone_source_id(
        self,
        handler: CourseLifecycleHandler,
        module_id: int,
        config: dict,
    ) -> Optional[int]:
        """Resolve the linked entity ID for a module before cloning it."""
        resolver_map = {
            CourseLifecycleHandler.QUIZ: self._get_module_quiz_id,
            CourseLifecycleHandler.SURVEY: self._get_module_survey_id,
            CourseLifecycleHandler.ASSIGNMENT: self._get_module_assignment_id,
        }
        resolver = resolver_map.get(handler)
        if resolver is None:
            return None
        return await resolver(module_id, config)

    async def _clone_quiz_definition(
        self,
        source_quiz_id: int,
        new_module_id: int,
        user_id: int,
    ) -> Optional[int]:
        """Clone a quiz definition and its questions for a new module."""
        from app.models.quiz import Question, Quiz, QuizQuestion

        source_result = await self.session.execute(
            select(Quiz).where(Quiz.id == source_quiz_id)
        )
        source_quiz = source_result.scalar_one_or_none()
        if not source_quiz:
            logger.warning("Quiz %s not found during course clone", source_quiz_id)
            return None

        cloned_quiz = Quiz(
            course_module_id=new_module_id,
            title_ru=source_quiz.title_ru,
            title_tj=source_quiz.title_tj,
            description_ru=source_quiz.description_ru,
            description_tj=source_quiz.description_tj,
            instructions_ru=source_quiz.instructions_ru,
            instructions_tj=source_quiz.instructions_tj,
            quiz_type=source_quiz.quiz_type,
            time_limit_minutes=source_quiz.time_limit_minutes,
            time_per_question=source_quiz.time_per_question,
            max_attempts=source_quiz.max_attempts,
            attempts_delay_hours=source_quiz.attempts_delay_hours,
            passing_score=source_quiz.passing_score,
            show_score=source_quiz.show_score,
            show_correct_answers=source_quiz.show_correct_answers,
            show_explanations=source_quiz.show_explanations,
            questions_count=source_quiz.questions_count,
            randomize_questions=source_quiz.randomize_questions,
            randomize_answers=source_quiz.randomize_answers,
            allow_back_navigation=source_quiz.allow_back_navigation,
            allow_skip=source_quiz.allow_skip,
            require_camera=source_quiz.require_camera,
            require_fullscreen=source_quiz.require_fullscreen,
            block_copy_paste=source_quiz.block_copy_paste,
            is_active=source_quiz.is_active,
            is_published=source_quiz.is_published,
            published_at=source_quiz.published_at,
            created_by=user_id,
        )
        self.session.add(cloned_quiz)
        await self.session.flush()

        questions_result = await self.session.execute(
            select(QuizQuestion, Question)
            .join(Question, Question.id == QuizQuestion.question_id)
            .where(QuizQuestion.quiz_id == source_quiz_id)
            .order_by(QuizQuestion.sort_order)
        )

        for quiz_question, question in questions_result.all():
            cloned_question = Question(
                category_id=question.category_id,
                question_ru=question.question_ru,
                question_tj=question.question_tj,
                explanation_ru=question.explanation_ru,
                explanation_tj=question.explanation_tj,
                question_type=question.question_type,
                points=question.points,
                difficulty=question.difficulty,
                time_limit_seconds=question.time_limit_seconds,
                image_url=question.image_url,
                audio_url=question.audio_url,
                video_url=question.video_url,
                options_json=question.options_json,
                correct_answer=question.correct_answer,
                tags=question.tags,
                is_active=question.is_active,
                usage_count=0,
                created_by=user_id,
            )
            self.session.add(cloned_question)
            await self.session.flush()

            self.session.add(
                QuizQuestion(
                    quiz_id=cloned_quiz.id,
                    question_id=cloned_question.id,
                    sort_order=quiz_question.sort_order,
                    points_override=quiz_question.points_override,
                    is_required=quiz_question.is_required,
                )
            )

        await self.session.flush()
        return cloned_quiz.id

    async def _clone_survey_definition(
        self,
        source_survey_id: int,
        new_course_id: int,
        user_id: int,
    ) -> Optional[int]:
        """Clone a survey definition and its questions for a new course."""
        from app.models.quiz import Survey, SurveyQuestion

        source_result = await self.session.execute(
            select(Survey).where(Survey.id == source_survey_id)
        )
        source_survey = source_result.scalar_one_or_none()
        if not source_survey:
            logger.warning("Survey %s not found during course clone", source_survey_id)
            return None

        cloned_survey = Survey(
            course_id=new_course_id,
            title_ru=source_survey.title_ru,
            title_tj=source_survey.title_tj,
            description_ru=source_survey.description_ru,
            description_tj=source_survey.description_tj,
            is_anonymous=source_survey.is_anonymous,
            allow_multiple_submissions=source_survey.allow_multiple_submissions,
            show_results=source_survey.show_results,
            target_role_id=source_survey.target_role_id,
            target_store_ids=source_survey.target_store_ids,
            start_date=source_survey.start_date,
            end_date=source_survey.end_date,
            is_active=source_survey.is_active,
            is_published=source_survey.is_published,
            published_at=source_survey.published_at,
            created_by=user_id,
        )
        self.session.add(cloned_survey)
        await self.session.flush()

        questions_result = await self.session.execute(
            select(SurveyQuestion)
            .where(SurveyQuestion.survey_id == source_survey_id)
            .order_by(SurveyQuestion.sort_order)
        )
        for question in questions_result.scalars().all():
            self.session.add(
                SurveyQuestion(
                    survey_id=cloned_survey.id,
                    question_ru=question.question_ru,
                    question_tj=question.question_tj,
                    question_type=question.question_type,
                    is_required=question.is_required,
                    sort_order=question.sort_order,
                    options_json=question.options_json,
                )
            )

        await self.session.flush()
        return cloned_survey.id

    async def _clone_assignment_definition(
        self,
        source_assignment_id: int,
        new_module_id: int,
        user_id: int,
    ) -> Optional[int]:
        """Clone an assignment definition for a new module."""
        from app.models.quiz import Assignment

        source_result = await self.session.execute(
            select(Assignment).where(Assignment.id == source_assignment_id)
        )
        source_assignment = source_result.scalar_one_or_none()
        if not source_assignment:
            logger.warning(
                "Assignment %s not found during course clone",
                source_assignment_id,
            )
            return None

        cloned_assignment = Assignment(
            course_module_id=new_module_id,
            title_ru=source_assignment.title_ru,
            title_tj=source_assignment.title_tj,
            description_ru=source_assignment.description_ru,
            description_tj=source_assignment.description_tj,
            instructions_ru=source_assignment.instructions_ru,
            instructions_tj=source_assignment.instructions_tj,
            assignment_type=source_assignment.assignment_type,
            max_points=source_assignment.max_points,
            passing_points=source_assignment.passing_points,
            max_file_size_mb=source_assignment.max_file_size_mb,
            allowed_extensions=source_assignment.allowed_extensions,
            max_files=source_assignment.max_files,
            allow_late_submission=source_assignment.allow_late_submission,
            late_penalty_percent=source_assignment.late_penalty_percent,
            max_late_days=source_assignment.max_late_days,
            allow_resubmission=source_assignment.allow_resubmission,
            max_submissions=source_assignment.max_submissions,
            require_grading=source_assignment.require_grading,
            rubric_json=source_assignment.rubric_json,
            default_deadline_days=source_assignment.default_deadline_days,
            is_active=source_assignment.is_active,
            is_published=source_assignment.is_published,
            published_at=source_assignment.published_at,
            created_by=user_id,
        )
        self.session.add(cloned_assignment)
        await self.session.flush()
        return cloned_assignment.id

    async def _clone_linked_definition(
        self,
        handler: CourseLifecycleHandler,
        source_id: int,
        *,
        new_module_id: int,
        new_course_id: int,
        user_id: int,
    ) -> Optional[int]:
        """Clone a linked activity definition according to registry metadata."""
        clone_call_map = {
            CourseLifecycleHandler.QUIZ: lambda: self._clone_quiz_definition(
                source_quiz_id=source_id,
                new_module_id=new_module_id,
                user_id=user_id,
            ),
            CourseLifecycleHandler.SURVEY: lambda: self._clone_survey_definition(
                source_survey_id=source_id,
                new_course_id=new_course_id,
                user_id=user_id,
            ),
            CourseLifecycleHandler.ASSIGNMENT: lambda: self._clone_assignment_definition(
                source_assignment_id=source_id,
                new_module_id=new_module_id,
                user_id=user_id,
            ),
        }
        clone_call = clone_call_map.get(handler)
        if clone_call is None:
            return None
        return await clone_call()

    async def _clone_module_linked_config(
        self,
        module: CourseModule,
        config: dict,
        *,
        new_module_id: int,
        new_course_id: int,
        user_id: int,
    ) -> dict:
        """Clone linked activity definitions for a module and update config references."""
        updated_config = dict(config)
        activity_key = self._get_module_activity_key(module)
        if not activity_key:
            return updated_config

        definition = get_activity_definition(activity_key)
        if (
            definition is None
            or definition.course_clone_handler is None
            or not definition.linked_config_key
        ):
            return updated_config

        source_id = await self._resolve_clone_source_id(
            definition.course_clone_handler,
            module.id,
            config,
        )
        if source_id is None:
            return updated_config

        cloned_id = await self._clone_linked_definition(
            definition.course_clone_handler,
            source_id,
            new_module_id=new_module_id,
            new_course_id=new_course_id,
            user_id=user_id,
        )
        if cloned_id is not None:
            updated_config[definition.linked_config_key] = cloned_id

        return updated_config

    async def _delete_module_related_records(
        self,
        module_ids: List[int],
        existing_tables: set[str],
    ) -> None:
        """Delete all records that directly reference course modules."""
        if not module_ids:
            return

        from app.models.learning_path import ModuleProgress
        from app.models.quiz import (
            Quiz,
            QuizQuestion,
            QuizAttempt,
            ProctoringViolation,
            QuizAnswer,
            Assignment,
            AssignmentSubmission,
        )
        from app.models.lti import LTIContext, LTILaunch, LTIGrade
        from app.models.activity_restrictions import (
            ActivityRestriction,
            ActivityRestrictionRule,
        )
        from app.models.social import (
            CourseDiscussion,
            DiscussionReply,
            DiscussionVote,
            DiscussionSubscription,
        )
        from app.models.course import ModuleComment
        from app.models.analytics import UserActivityLog
        from app.models.peer_assessment import (
            PeerReview,
            PeerAssessmentConfig,
            PeerReviewAppeal,
        )
        from app.models.plagiarism import PlagiarismReport
        from app.models.xapi import XAPIStatement
        from app.models.gradebook import GradebookEntry

        quizzes_result = await self._execute_if_tables_exist(
            select(Quiz.id).where(Quiz.course_module_id.in_(module_ids)),
            existing_tables,
            Quiz,
        )
        quiz_ids = [q for q in quizzes_result.scalars().all()] if quizzes_result else []

        assignments_result = await self._execute_if_tables_exist(
            select(Assignment.id).where(Assignment.course_module_id.in_(module_ids)),
            existing_tables,
            Assignment,
        )
        assignment_ids = [a for a in assignments_result.scalars().all()] if assignments_result else []

        await self._execute_if_tables_exist(
            delete(GradebookEntry).where(GradebookEntry.course_module_id.in_(module_ids)),
            existing_tables,
            GradebookEntry,
        )

        if quiz_ids:
            quiz_attempt_ids = select(QuizAttempt.id).where(QuizAttempt.quiz_id.in_(quiz_ids))

            await self._execute_if_tables_exist(
                delete(GradebookEntry).where(GradebookEntry.attempt_id.in_(quiz_attempt_ids)),
                existing_tables,
                GradebookEntry,
                QuizAttempt,
            )
            await self._execute_if_tables_exist(
                delete(GradebookEntry).where(
                    GradebookEntry.source_type == "quiz",
                    GradebookEntry.source_id.in_(quiz_ids),
                ),
                existing_tables,
                GradebookEntry,
            )
            await self._execute_if_tables_exist(
                delete(QuizAnswer).where(
                    QuizAnswer.attempt_id.in_(quiz_attempt_ids)
                ),
                existing_tables,
                QuizAnswer,
                QuizAttempt,
            )
            await self._execute_if_tables_exist(
                delete(ProctoringViolation).where(
                    ProctoringViolation.attempt_id.in_(quiz_attempt_ids)
                ),
                existing_tables,
                ProctoringViolation,
                QuizAttempt,
            )
            await self._execute_if_tables_exist(
                delete(QuizAttempt).where(QuizAttempt.quiz_id.in_(quiz_ids)),
                existing_tables,
                QuizAttempt,
            )
            await self._execute_if_tables_exist(
                delete(QuizQuestion).where(QuizQuestion.quiz_id.in_(quiz_ids)),
                existing_tables,
                QuizQuestion,
            )
            await self._execute_if_tables_exist(
                delete(Quiz).where(Quiz.id.in_(quiz_ids)),
                existing_tables,
                Quiz,
            )

        if assignment_ids:
            submissions_result = await self._execute_if_tables_exist(
                select(AssignmentSubmission.id).where(
                    AssignmentSubmission.assignment_id.in_(assignment_ids)
                ),
                existing_tables,
                AssignmentSubmission,
            )
            submission_ids = [s for s in submissions_result.scalars().all()] if submissions_result else []

            if submission_ids:
                await self._execute_if_tables_exist(
                    delete(GradebookEntry).where(
                        GradebookEntry.submission_id.in_(submission_ids)
                    ),
                    existing_tables,
                    GradebookEntry,
                )
                await self._execute_if_tables_exist(
                    delete(PeerReviewAppeal).where(
                        PeerReviewAppeal.peer_review_id.in_(
                            select(PeerReview.id).where(
                                PeerReview.submission_id.in_(submission_ids)
                            )
                        )
                    ),
                    existing_tables,
                    PeerReviewAppeal,
                    PeerReview,
                )
                await self._execute_if_tables_exist(
                    delete(PeerReview).where(PeerReview.submission_id.in_(submission_ids)),
                    existing_tables,
                    PeerReview,
                )
                await self._execute_if_tables_exist(
                    delete(PlagiarismReport).where(
                        PlagiarismReport.submission_id.in_(submission_ids)
                    ),
                    existing_tables,
                    PlagiarismReport,
                )

            await self._execute_if_tables_exist(
                delete(GradebookEntry).where(
                    GradebookEntry.source_type == "assignment",
                    GradebookEntry.source_id.in_(assignment_ids),
                ),
                existing_tables,
                GradebookEntry,
            )
            await self._execute_if_tables_exist(
                delete(AssignmentSubmission).where(
                    AssignmentSubmission.assignment_id.in_(assignment_ids)
                ),
                existing_tables,
                AssignmentSubmission,
            )
            await self._execute_if_tables_exist(
                delete(PeerAssessmentConfig).where(
                    PeerAssessmentConfig.assignment_id.in_(assignment_ids)
                ),
                existing_tables,
                PeerAssessmentConfig,
            )
            await self._execute_if_tables_exist(
                delete(Assignment).where(Assignment.id.in_(assignment_ids)),
                existing_tables,
                Assignment,
            )

        lti_contexts_result = await self._execute_if_tables_exist(
            select(LTIContext.id).where(LTIContext.course_module_id.in_(module_ids)),
            existing_tables,
            LTIContext,
        )
        lti_context_ids = [c for c in lti_contexts_result.scalars().all()] if lti_contexts_result else []
        if lti_context_ids:
            await self._execute_if_tables_exist(
                delete(LTIGrade).where(LTIGrade.context_id.in_(lti_context_ids)),
                existing_tables,
                LTIGrade,
            )
            await self._execute_if_tables_exist(
                delete(LTILaunch).where(LTILaunch.context_id.in_(lti_context_ids)),
                existing_tables,
                LTILaunch,
            )
            await self._execute_if_tables_exist(
                delete(LTIContext).where(LTIContext.id.in_(lti_context_ids)),
                existing_tables,
                LTIContext,
            )

        restrictions_result = await self._execute_if_tables_exist(
            select(ActivityRestriction.id).where(
                ActivityRestriction.course_module_id.in_(module_ids)
            ),
            existing_tables,
            ActivityRestriction,
        )
        restriction_ids = [r for r in restrictions_result.scalars().all()] if restrictions_result else []
        if restriction_ids:
            await self._execute_if_tables_exist(
                delete(ActivityRestrictionRule).where(
                    ActivityRestrictionRule.restriction_id.in_(restriction_ids)
                ),
                existing_tables,
                ActivityRestrictionRule,
            )
        await self._execute_if_tables_exist(
            delete(ActivityRestriction).where(
                ActivityRestriction.course_module_id.in_(module_ids)
            ),
            existing_tables,
            ActivityRestriction,
        )

        discussions_result = await self._execute_if_tables_exist(
            select(CourseDiscussion.id).where(CourseDiscussion.module_id.in_(module_ids)),
            existing_tables,
            CourseDiscussion,
        )
        discussion_ids = [d for d in discussions_result.scalars().all()] if discussions_result else []
        if discussion_ids:
            await self._execute_if_tables_exist(
                delete(DiscussionReply).where(
                    DiscussionReply.discussion_id.in_(discussion_ids)
                ),
                existing_tables,
                DiscussionReply,
            )
            await self._execute_if_tables_exist(
                delete(DiscussionVote).where(
                    DiscussionVote.discussion_id.in_(discussion_ids)
                ),
                existing_tables,
                DiscussionVote,
            )
            await self._execute_if_tables_exist(
                delete(DiscussionSubscription).where(
                    DiscussionSubscription.discussion_id.in_(discussion_ids)
                ),
                existing_tables,
                DiscussionSubscription,
            )
            await self._execute_if_tables_exist(
                delete(CourseDiscussion).where(CourseDiscussion.module_id.in_(module_ids)),
                existing_tables,
                CourseDiscussion,
            )

        await self._execute_if_tables_exist(
            delete(ModuleComment).where(ModuleComment.module_id.in_(module_ids)),
            existing_tables,
            ModuleComment,
        )
        await self._execute_if_tables_exist(
            delete(ModuleProgress).where(ModuleProgress.course_module_id.in_(module_ids)),
            existing_tables,
            ModuleProgress,
        )
        await self._execute_if_tables_exist(
            delete(UserActivityLog).where(UserActivityLog.module_id.in_(module_ids)),
            existing_tables,
            UserActivityLog,
        )
        await self._execute_if_tables_exist(
            delete(XAPIStatement).where(XAPIStatement.module_id.in_(module_ids)),
            existing_tables,
            XAPIStatement,
        )

    async def create_course(
        self, title_ru: str, title_tj: str, created_by: int, **kwargs
    ) -> Course:
        """Create a new course."""
        # Handle JSON fields
        tags = kwargs.pop("tags", None)
        target_roles = kwargs.pop("target_roles", None)
        target_stores = kwargs.pop("target_stores", None)

        course = Course(
            title_ru=title_ru,
            title_tj=title_tj,
            created_by=created_by,
            status=CourseStatus.DRAFT,
            tags=json.dumps(tags) if tags else None,
            target_roles=json.dumps(target_roles) if target_roles else None,
            target_stores=json.dumps(target_stores) if target_stores else None,
            **kwargs,
        )

        self.session.add(course)
        await self.session.commit()
        await self.session.refresh(course)

        # Audit log
        await self._log_audit(
            AuditActionType.COURSE_CREATED,
            "course",
            str(course.id),
            created_by,
            {"title": title_ru},
        )

        return course

    async def get_course(self, course_id: int) -> Optional[Course]:
        """Get course by ID."""
        result = await self.session.execute(
            select(Course).where(Course.id == course_id)
        )
        return result.scalar_one_or_none()

    async def get_course_with_modules(self, course_id: int) -> Optional[Course]:
        """Get course with its modules."""
        # Use selectinload to eagerly load modules in async context
        result = await self.session.execute(
            select(Course)
            .where(Course.id == course_id)
            .options(selectinload(Course.modules))
        )
        return result.scalar_one_or_none()

    def _visibility_filter(
        self, query, user_role_id: Optional[int], user_store_id: Optional[int]
    ):
        """Apply visibility filtering for non-admin users.

        A course is visible if:
        - is_public = True, OR
        - target_roles is NULL AND target_stores is NULL (legacy/untargeted), OR
        - user's role_id is in target_roles, OR
        - user's store_id is in target_stores
        """
        from sqlalchemy import or_, and_

        conditions = [
            Course.is_public == True,
            and_(Course.target_roles.is_(None), Course.target_stores.is_(None)),
        ]
        if user_role_id is not None:
            conditions.append(Course.target_roles.contains(str(user_role_id)))
        if user_store_id is not None:
            conditions.append(Course.target_stores.contains(str(user_store_id)))

        return query.where(or_(*conditions))

    async def list_courses(
        self,
        status: Optional[CourseStatus] = None,
        category_id: Optional[int] = None,
        search: Optional[str] = None,
        created_by: Optional[int] = None,
        limit: int = 20,
        offset: int = 0,
        user_role_id: Optional[int] = None,
        user_store_id: Optional[int] = None,
    ) -> Tuple[List[Course], int]:
        """List courses with filters."""
        query = select(Course)

        if status:
            query = query.where(Course.status == status)
        if category_id:
            query = query.where(Course.category_id == category_id)
        if created_by:
            query = query.where(Course.created_by == created_by)
        if search:
            query = query.where(
                Course.title_ru.ilike(f"%{search}%")
                | Course.title_tj.ilike(f"%{search}%")
            )

        # Apply visibility filter for non-admin users
        if user_role_id is not None or user_store_id is not None:
            query = self._visibility_filter(query, user_role_id, user_store_id)

        # Count total
        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        # Get page
        query = query.order_by(Course.created_at.desc())
        query = query.offset(offset).limit(limit)
        result = await self.session.execute(query)
        courses = list(result.scalars().all())

        # Batch load module counts to avoid N+1 queries
        course_ids = [c.id for c in courses]
        modules_count_map = {}
        if course_ids:
            count_result = await self.session.execute(
                select(CourseModule.course_id, func.count(CourseModule.id))
                .where(CourseModule.course_id.in_(course_ids))
                .group_by(CourseModule.course_id)
            )
            modules_count_map = dict(count_result.all())

        # Attach module counts to courses
        for course in courses:
            object.__setattr__(
                course, "modules_count", modules_count_map.get(course.id, 0)
            )

        return courses, total

    async def update_course(
        self, course_id: int, updated_by: int, create_version: bool = True, **kwargs
    ) -> Optional[Course]:
        """
        Update course.

        Args:
            course_id: Course ID
            updated_by: User ID
            create_version: If True, creates a version snapshot before update
            **kwargs: Fields to update
        """
        course = await self.get_course(course_id)
        if not course:
            return None

        # Create version snapshot before significant updates
        if create_version and course.status == CourseStatus.PUBLISHED:
            await self.create_version_snapshot(
                course_id, updated_by, f"Обновление: {', '.join(kwargs.keys())}"
            )

        # Handle JSON fields
        if "tags" in kwargs:
            kwargs["tags"] = json.dumps(kwargs["tags"]) if kwargs["tags"] else None
        if "target_roles" in kwargs:
            kwargs["target_roles"] = (
                json.dumps(kwargs["target_roles"]) if kwargs["target_roles"] else None
            )
        if "target_stores" in kwargs:
            kwargs["target_stores"] = (
                json.dumps(kwargs["target_stores"]) if kwargs["target_stores"] else None
            )

        for field, value in kwargs.items():
            if value is not None:
                setattr(course, field, value)

        course.updated_by = updated_by
        course.updated_at = utc_now()

        self.session.add(course)
        await self.session.commit()
        await self.session.refresh(course)

        await self._log_audit(
            AuditActionType.COURSE_UPDATED,
            "course",
            str(course_id),
            updated_by,
            {"fields": list(kwargs.keys())},
        )

        return course

    async def publish_course(
        self, course_id: int, published_by: int
    ) -> Tuple[bool, str]:
        """Publish a course."""
        course = await self.get_course_with_modules(course_id)
        if not course:
            return False, "Курс не найден"

        if course.status == CourseStatus.PUBLISHED:
            return False, "Курс уже опубликован"

        # Validate course has modules
        if not course.modules:
            return False, "Добавьте хотя бы один модуль"

        # Create version snapshot before publishing
        await self.create_version_snapshot(
            course_id=course_id,
            user_id=published_by,
            change_summary=f"Публикация курса (версия {course.version + 1})",
        )

        course.status = CourseStatus.PUBLISHED
        course.published_at = utc_now()
        course.published_by = published_by
        course.version += 1

        self.session.add(course)
        await self.session.commit()

        await self._log_audit(
            AuditActionType.COURSE_PUBLISHED,
            "course",
            str(course_id),
            published_by,
            {"version": course.version},
        )

        return True, "Курс опубликован"

    async def archive_course(
        self, course_id: int, archived_by: int
    ) -> Tuple[bool, str]:
        """Archive a course."""
        course = await self.get_course(course_id)
        if not course:
            return False, "Курс не найден"

        course.status = CourseStatus.ARCHIVED
        course.updated_by = archived_by
        course.updated_at = utc_now()

        self.session.add(course)
        await self.session.commit()

        await self._log_audit(
            AuditActionType.COURSE_ARCHIVED, "course", str(course_id), archived_by
        )

        return True, "Курс архивирован"

    # Module methods
    async def add_module(
        self,
        course_id: int,
        title_ru: str,
        title_tj: str,
        module_type: Optional[ModuleType] = None,
        activity_key: Optional[str] = None,
        **kwargs,
    ) -> CourseModule:
        """Add module to course."""
        resolved_activity_key = normalize_activity_key(activity_key, module_type)
        if resolved_activity_key is None:
            raise ValueError("Unsupported activity_key or module_type")

        resolved_module_type = (
            module_type
            if module_type is not None
            else get_legacy_module_type_for_activity(resolved_activity_key)
        )

        # Get max sort order
        result = await self.session.execute(
            select(func.max(CourseModule.sort_order)).where(
                CourseModule.course_id == course_id
            )
        )
        max_order = result.scalar() or 0

        # Handle config_json
        config = kwargs.pop("config_json", None)

        module = CourseModule(
            course_id=course_id,
            title_ru=title_ru,
            title_tj=title_tj,
            module_type=resolved_module_type,
            activity_key=resolved_activity_key,
            sort_order=max_order + 1,
            config_json=json.dumps(config) if config else None,
            **kwargs,
        )

        self.session.add(module)
        await self.session.commit()
        await self.session.refresh(module)

        # Recalculate progress for all enrolled users
        from app.services.learning_path_service import ProgressService

        progress_svc = ProgressService(self.session)
        await progress_svc.recalculate_all_course_progress(course_id)

        return module

    async def update_module(self, module_id: int, **kwargs) -> Optional[CourseModule]:
        """Update module."""
        result = await self.session.execute(
            select(CourseModule).where(CourseModule.id == module_id)
        )
        module = result.scalar_one_or_none()

        if not module:
            return None

        if "config_json" in kwargs:
            kwargs["config_json"] = (
                json.dumps(kwargs["config_json"]) if kwargs["config_json"] else None
            )

        if "activity_key" in kwargs or "module_type" in kwargs:
            resolved_activity_key = normalize_activity_key(
                kwargs.get("activity_key"),
                kwargs.get("module_type"),
            )
            if resolved_activity_key is None:
                raise ValueError("Unsupported activity_key or module_type")

            kwargs["activity_key"] = resolved_activity_key
            if kwargs.get("module_type") is None:
                kwargs["module_type"] = get_legacy_module_type_for_activity(
                    resolved_activity_key
                )

        for field, value in kwargs.items():
            if value is not None:
                setattr(module, field, value)

        module.updated_at = utc_now()

        self.session.add(module)
        await self.session.commit()
        await self.session.refresh(module)

        return module

    async def delete_module(self, module_id: int, course_id: Optional[int] = None) -> bool:
        """Delete module and all related records."""
        query = select(CourseModule).where(CourseModule.id == module_id)
        if course_id is not None:
            query = query.where(CourseModule.course_id == course_id)

        result = await self.session.execute(query)
        module = result.scalar_one_or_none()

        if not module:
            return False

        module_course_id = module.course_id
        existing_tables = await self._get_existing_tables()
        linked_survey_definition = get_activity_definition_for_course_delete_handler(
            CourseLifecycleHandler.SURVEY
        )
        linked_survey_ids = (
            await self._get_linked_config_ids_for_modules(
                [module_id],
                existing_tables,
                linked_survey_definition.key,
            )
            if linked_survey_definition is not None
            else []
        )

        await self._delete_module_related_records([module_id], existing_tables)
        await self._execute_if_tables_exist(
            delete(CourseModule).where(CourseModule.id == module_id),
            existing_tables,
            CourseModule,
        )
        await self._delete_surveys(linked_survey_ids, existing_tables)
        await self.session.commit()

        # Recalculate progress for all enrolled users
        from app.services.learning_path_service import ProgressService

        progress_svc = ProgressService(self.session)
        await progress_svc.recalculate_all_course_progress(module_course_id)

        return True

    async def delete_course(self, course_id: int) -> bool:
        """Delete course and all related data in correct dependency order."""
        from app.models.learning_path import (
            CourseProgress,
            LearningPathItem,
        )
        from app.models.quiz import (
            Survey,
            SurveyResponse,
            SurveyQuestion,
        )
        from app.models.social import (
            CourseDiscussion,
            DiscussionReply,
            DiscussionVote,
            DiscussionSubscription,
        )
        from app.models.course import CourseVersion, ModuleComment
        from app.models.competency import CourseCompetency
        from app.models.feedback import CourseReview, InstructorRating
        from app.models.microlearning import FlashcardDeck, MicroLesson
        from app.models.wiki import Wiki
        from app.models.xapi import XAPIStatement
        from app.models.course_builder import CourseDraft
        from app.models.analytics import UserActivityLog
        from app.models.knowledge_base import KBArticle
        from app.models.gradebook import (
            DailyGradeEntry,
            DailyGradeEntryHistory,
            GradebookEntry,
        )

        result = await self.session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()
        if not course:
            return False

        existing_tables = await self._get_existing_tables()

        # Get all module IDs for this course
        modules_result = await self._execute_if_tables_exist(
            select(CourseModule.id).where(CourseModule.course_id == course_id),
            existing_tables,
            CourseModule,
        )
        module_ids = [m for m in modules_result.scalars().all()] if modules_result else []
        linked_survey_definition = get_activity_definition_for_course_delete_handler(
            CourseLifecycleHandler.SURVEY
        )
        linked_survey_ids = (
            await self._get_linked_config_ids_for_modules(
                module_ids,
                existing_tables,
                linked_survey_definition.key,
            )
            if linked_survey_definition is not None
            else []
        )

        # Surveys are linked directly to the course, not to course modules.
        surveys_result = await self._execute_if_tables_exist(
            select(Survey.id).where(Survey.course_id == course_id),
            existing_tables,
            Survey,
        )
        survey_ids = (
            sorted(
                set([s for s in surveys_result.scalars().all()] if surveys_result else [])
                | set(linked_survey_ids)
            )
        )

        if module_ids:
            await self._delete_module_related_records(module_ids, existing_tables)
            await self._execute_if_tables_exist(
                delete(CourseModule).where(CourseModule.course_id == course_id),
                existing_tables,
                CourseModule,
            )

        # ===== COURSE-LEVEL DATA =====

        # ===== SURVEYS AND RELATED DATA =====
        if survey_ids:
            await self._delete_surveys(survey_ids, existing_tables)

        # Get discussion IDs at course level before deleting
        course_discussions_result = await self._execute_if_tables_exist(
            select(CourseDiscussion.id).where(CourseDiscussion.course_id == course_id),
            existing_tables,
            CourseDiscussion,
        )
        course_discussion_ids = [d for d in course_discussions_result.scalars().all()] if course_discussions_result else []
        if course_discussion_ids:
            await self._execute_if_tables_exist(
                delete(DiscussionReply).where(
                    DiscussionReply.discussion_id.in_(course_discussion_ids)
                ),
                existing_tables,
                DiscussionReply,
            )
            await self._execute_if_tables_exist(
                delete(DiscussionVote).where(
                    DiscussionVote.discussion_id.in_(course_discussion_ids)
                ),
                existing_tables,
                DiscussionVote,
            )
            await self._execute_if_tables_exist(
                delete(DiscussionSubscription).where(
                    DiscussionSubscription.discussion_id.in_(course_discussion_ids)
                ),
                existing_tables,
                DiscussionSubscription,
            )
            await self._execute_if_tables_exist(
                delete(CourseDiscussion).where(CourseDiscussion.course_id == course_id),
                existing_tables,
                CourseDiscussion,
            )

        # Module comments at course level
        await self._execute_if_tables_exist(
            delete(ModuleComment).where(ModuleComment.course_id == course_id),
            existing_tables,
            ModuleComment,
        )

        # Course versions
        await self._execute_if_tables_exist(
            delete(CourseVersion).where(CourseVersion.course_id == course_id),
            existing_tables,
            CourseVersion,
        )

        # Course reviews
        await self._execute_if_tables_exist(
            delete(CourseReview).where(CourseReview.course_id == course_id),
            existing_tables,
            CourseReview,
        )

        # Course competencies
        await self._execute_if_tables_exist(
            delete(CourseCompetency).where(CourseCompetency.course_id == course_id),
            existing_tables,
            CourseCompetency,
        )

        # Learning path items
        await self._execute_if_tables_exist(
            delete(LearningPathItem).where(LearningPathItem.course_id == course_id),
            existing_tables,
            LearningPathItem,
        )

        # Instructor ratings
        await self._execute_if_tables_exist(
            delete(InstructorRating).where(InstructorRating.course_id == course_id),
            existing_tables,
            InstructorRating,
        )

        # Flashcard decks
        await self._execute_if_tables_exist(
            delete(FlashcardDeck).where(FlashcardDeck.course_id == course_id),
            existing_tables,
            FlashcardDeck,
        )

        # Micro lessons
        await self._execute_if_tables_exist(
            delete(MicroLesson).where(MicroLesson.course_id == course_id),
            existing_tables,
            MicroLesson,
        )

        # Wikis
        await self._execute_if_tables_exist(
            delete(Wiki).where(Wiki.course_id == course_id),
            existing_tables,
            Wiki,
        )

        # Course drafts
        await self._execute_if_tables_exist(
            delete(CourseDraft).where(CourseDraft.course_id == course_id),
            existing_tables,
            CourseDraft,
        )

        # User activity logs (course-level)
        await self._execute_if_tables_exist(
            delete(UserActivityLog).where(UserActivityLog.course_id == course_id),
            existing_tables,
            UserActivityLog,
        )

        # XAPI statements (course-level)
        await self._execute_if_tables_exist(
            delete(XAPIStatement).where(XAPIStatement.course_id == course_id),
            existing_tables,
            XAPIStatement,
        )

        # KB articles with related course
        await self._execute_if_tables_exist(
            delete(KBArticle).where(KBArticle.related_course_id == course_id),
            existing_tables,
            KBArticle,
        )

        # ===== GRADEBOOK DATA =====
        await self._execute_if_tables_exist(
            delete(GradebookEntry).where(GradebookEntry.course_id == course_id),
            existing_tables,
            GradebookEntry,
        )
        await self._execute_if_tables_exist(
            delete(DailyGradeEntryHistory).where(
                DailyGradeEntryHistory.course_id == course_id
            ),
            existing_tables,
            DailyGradeEntryHistory,
        )
        await self._execute_if_tables_exist(
            delete(DailyGradeEntry).where(DailyGradeEntry.course_id == course_id),
            existing_tables,
            DailyGradeEntry,
        )

        # ===== COURSE PROGRESS =====
        await self._execute_if_tables_exist(
            delete(CourseProgress).where(CourseProgress.course_id == course_id),
            existing_tables,
            CourseProgress,
        )

        # ===== DELETE THE COURSE =====
        await self.session.delete(course)
        await self.session.commit()

        return True

    async def reorder_modules(self, course_id: int, module_ids: List[int]) -> bool:
        """Reorder modules by given ID list."""
        for index, module_id in enumerate(module_ids):
            result = await self.session.execute(
                select(CourseModule).where(
                    CourseModule.id == module_id, CourseModule.course_id == course_id
                )
            )
            module = result.scalar_one_or_none()
            if module:
                module.sort_order = index
                self.session.add(module)

        await self.session.commit()
        return True

    # Category methods
    async def list_categories(self) -> List[CourseCategory]:
        """List all categories."""
        result = await self.session.execute(
            select(CourseCategory)
            .where(CourseCategory.is_active == True)
            .order_by(CourseCategory.sort_order)
        )
        return list(result.scalars().all())

    async def create_category(
        self,
        code: str,
        name_ru: str,
        name_tj: str,
        parent_id: Optional[int] = None,
        sort_order: int = 0,
    ) -> CourseCategory:
        """Create category."""
        category = CourseCategory(
            code=code,
            name_ru=name_ru,
            name_tj=name_tj,
            parent_id=parent_id,
            sort_order=sort_order,
        )
        self.session.add(category)
        await self.session.commit()
        await self.session.refresh(category)
        return category

    async def clone_course(
        self,
        course_id: int,
        user_id: int,
        new_title_ru: Optional[str] = None,
        new_title_tj: Optional[str] = None,
    ) -> Tuple[Optional[Course], int]:
        """
        Clone a course with all its modules.

        Args:
            course_id: Source course ID
            user_id: User performing the clone
            new_title_ru: Optional new title (RU)
            new_title_tj: Optional new title (TJ)

        Returns:
            Tuple of (cloned course, number of modules cloned)
        """
        # Get source course with modules
        source = await self.get_course_with_modules(course_id)
        if not source:
            return None, 0

        # Create new course with copied fields
        new_course = Course(
            title_ru=new_title_ru or f"{source.title_ru} (Копия)",
            title_tj=new_title_tj or f"{source.title_tj} (Нусха)",
            description_ru=source.description_ru,
            description_tj=source.description_tj,
            short_description_ru=source.short_description_ru,
            short_description_tj=source.short_description_tj,
            cover_url=source.cover_url,
            preview_video_url=source.preview_video_url,
            course_type=source.course_type,
            status=CourseStatus.DRAFT,  # Always start as draft
            estimated_minutes=source.estimated_minutes,
            version=1,  # Reset version
            completion_threshold=source.completion_threshold,
            completion_points=source.completion_points,
            certificate_enabled=source.certificate_enabled,
            category_id=source.category_id,
            tags=source.tags,
            is_public=source.is_public,
            target_roles=source.target_roles,
            target_stores=source.target_stores,
            created_by=user_id,
        )

        self.session.add(new_course)
        await self.session.flush()  # Get the new course ID

        # Clone modules
        modules_cloned = 0
        for module in source.modules:
            config = self._parse_module_config(module.config_json)
            activity_key = self._get_module_activity_key(module)
            new_module = CourseModule(
                course_id=new_course.id,
                title_ru=module.title_ru,
                title_tj=module.title_tj,
                description_ru=module.description_ru,
                description_tj=module.description_tj,
                module_type=module.module_type,
                activity_key=activity_key or ModuleType.TEXT.value,
                config_version=module.config_version,
                sort_order=module.sort_order,
                estimated_minutes=module.estimated_minutes,
                content_id=module.content_id,  # Reuse content (no copy)
                config_json=module.config_json,
                text_content_ru=module.text_content_ru,  # Copy text content for TEXT modules
                text_content_tj=module.text_content_tj,
                is_required=module.is_required,
                completion_type=module.completion_type,
                pass_score=module.pass_score,
                min_watch_percent=module.min_watch_percent,
                is_active=module.is_active,
            )
            self.session.add(new_module)
            await self.session.flush()

            updated_config = await self._clone_module_linked_config(
                module,
                config,
                new_module_id=new_module.id,
                new_course_id=new_course.id,
                user_id=user_id,
            )

            if updated_config != config:
                new_module.config_json = json.dumps(updated_config, ensure_ascii=False)
                self.session.add(new_module)

            modules_cloned += 1

        await self.session.commit()
        await self.session.refresh(new_course)

        # Audit log
        await self._log_audit(
            AuditActionType.COURSE_CREATED,
            "course",
            str(new_course.id),
            user_id,
            {
                "action": "clone",
                "source_course_id": course_id,
                "title": new_course.title_ru,
                "modules_cloned": modules_cloned,
            },
        )

        return new_course, modules_cloned

    # Version Management Methods

    async def create_version_snapshot(
        self, course_id: int, user_id: int, change_summary: Optional[str] = None
    ) -> Optional[CourseVersion]:
        """
        Create a version snapshot of the current course state.

        Args:
            course_id: Course ID to snapshot
            user_id: User creating the snapshot
            change_summary: Optional description of changes

        Returns:
            CourseVersion if created successfully
        """
        course = await self.get_course_with_modules(course_id)
        if not course:
            return None

        # Build modules snapshot
        modules_data = [
            {
                "title_ru": m.title_ru,
                "title_tj": m.title_tj,
                "description_ru": m.description_ru,
                "description_tj": m.description_tj,
                "activity_key": self._get_module_activity_key(m),
                "module_type": m.module_type.value
                if hasattr(m.module_type, "value")
                else m.module_type,
                "config_version": m.config_version,
                "sort_order": m.sort_order,
                "estimated_minutes": m.estimated_minutes,
                "content_id": m.content_id,
                "config_json": m.config_json,
                "text_content_ru": m.text_content_ru,
                "text_content_tj": m.text_content_tj,
                "is_required": m.is_required,
                "completion_type": m.completion_type,
                "pass_score": m.pass_score,
                "min_watch_percent": m.min_watch_percent,
                "is_active": m.is_active,
            }
            for m in course.modules
        ]

        version = CourseVersion(
            course_id=course_id,
            version=course.version,
            title_ru=course.title_ru,
            title_tj=course.title_tj,
            description_ru=course.description_ru,
            description_tj=course.description_tj,
            short_description_ru=course.short_description_ru,
            short_description_tj=course.short_description_tj,
            cover_url=course.cover_url,
            course_type=course.course_type,
            estimated_minutes=course.estimated_minutes,
            completion_threshold=course.completion_threshold,
            completion_points=course.completion_points,
            certificate_enabled=course.certificate_enabled,
            category_id=course.category_id,
            is_public=course.is_public,
            target_roles=course.target_roles,
            target_stores=course.target_stores,
            tags=course.tags,
            modules_snapshot=json.dumps(modules_data, ensure_ascii=False),
            change_summary=change_summary,
            changed_by=user_id,
        )

        self.session.add(version)
        await self.session.commit()
        await self.session.refresh(version)

        return version

    async def get_course_versions(
        self, course_id: int, limit: int = 50
    ) -> List[CourseVersion]:
        """
        Get version history for a course.

        Args:
            course_id: Course ID
            limit: Maximum versions to return

        Returns:
            List of CourseVersion, newest first
        """
        result = await self.session.execute(
            select(CourseVersion)
            .where(CourseVersion.course_id == course_id)
            .order_by(CourseVersion.version.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_version_detail(
        self, course_id: int, version: int
    ) -> Optional[CourseVersion]:
        """
        Get specific version details.

        Args:
            course_id: Course ID
            version: Version number

        Returns:
            CourseVersion if found
        """
        result = await self.session.execute(
            select(CourseVersion).where(
                CourseVersion.course_id == course_id, CourseVersion.version == version
            )
        )
        return result.scalar_one_or_none()

    async def rollback_to_version(
        self, course_id: int, target_version: int, user_id: int
    ) -> Tuple[bool, str, int]:
        """
        Rollback course to a specific version.

        This creates a new version based on the target version's data.

        Args:
            course_id: Course ID
            target_version: Version number to rollback to
            user_id: User performing the rollback

        Returns:
            Tuple of (success, message, new_version_number)
        """
        course = await self.get_course(course_id)
        if not course:
            return False, "Курс не найден", 0

        # Get target version
        version = await self.get_version_detail(course_id, target_version)
        if not version:
            return False, f"Версия {target_version} не найдена", 0

        # Create snapshot of current state before rollback
        await self.create_version_snapshot(
            course_id, user_id, f"Состояние перед откатом к версии {target_version}"
        )

        # Restore course data from version
        course.title_ru = version.title_ru
        course.title_tj = version.title_tj
        course.description_ru = version.description_ru
        course.description_tj = version.description_tj
        course.short_description_ru = version.short_description_ru
        course.short_description_tj = version.short_description_tj
        course.cover_url = version.cover_url
        course.course_type = version.course_type
        course.estimated_minutes = version.estimated_minutes
        course.completion_threshold = version.completion_threshold
        course.completion_points = version.completion_points
        course.certificate_enabled = version.certificate_enabled
        course.category_id = version.category_id
        course.is_public = version.is_public
        course.target_roles = version.target_roles
        course.target_stores = version.target_stores
        course.tags = version.tags
        course.version += 1
        course.updated_by = user_id
        course.updated_at = utc_now()

        self.session.add(course)
        await self.session.flush()

        # Delete current modules
        modules_result = await self.session.execute(
            select(CourseModule).where(CourseModule.course_id == course_id)
        )
        for old_module in modules_result.scalars().all():
            await self.session.delete(old_module)

        # Restore modules from version snapshot
        if version.modules_snapshot:
            modules_data = json.loads(version.modules_snapshot)
            for m_data in modules_data:
                activity_key = (
                    normalize_activity_key(
                        m_data.get("activity_key"),
                        m_data.get("module_type"),
                    )
                    or ModuleType.TEXT.value
                )
                new_module = CourseModule(
                    course_id=course_id,
                    title_ru=m_data.get("title_ru", ""),
                    title_tj=m_data.get("title_tj", ""),
                    description_ru=m_data.get("description_ru"),
                    description_tj=m_data.get("description_tj"),
                    module_type=(
                        get_legacy_module_type_for_activity(activity_key)
                        or ModuleType.TEXT
                    ),
                    activity_key=activity_key,
                    config_version=m_data.get("config_version", 1),
                    sort_order=m_data.get("sort_order", 0),
                    estimated_minutes=m_data.get("estimated_minutes", 0),
                    content_id=m_data.get("content_id"),
                    config_json=m_data.get("config_json"),
                    text_content_ru=m_data.get("text_content_ru"),
                    text_content_tj=m_data.get("text_content_tj"),
                    is_required=m_data.get("is_required", True),
                    completion_type=m_data.get("completion_type", "auto"),
                    pass_score=m_data.get("pass_score"),
                    min_watch_percent=m_data.get("min_watch_percent"),
                    is_active=m_data.get("is_active", True),
                )
                self.session.add(new_module)

        await self.session.commit()

        # Log audit
        await self._log_audit(
            AuditActionType.COURSE_UPDATED,
            "course",
            str(course_id),
            user_id,
            {
                "action": "rollback",
                "from_version": course.version - 1,
                "to_version": target_version,
                "new_version": course.version,
            },
        )

        return True, f"Курс откачен к версии {target_version}", course.version

    async def _log_audit(
        self,
        action_type: AuditActionType,
        entity_type: str,
        entity_id: str,
        user_id: int,
        payload: Optional[dict] = None,
    ):
        """Log audit entry."""
        audit = AuditLog(
            action_type=action_type,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_user_id=user_id,
            payload_json=json.dumps(payload, ensure_ascii=False) if payload else None,
        )
        self.session.add(audit)
        await self.session.commit()

    # ============ Faceted Search ============

    async def faceted_search(
        self,
        query: Optional[str] = None,
        category_ids: Optional[List[int]] = None,
        course_types: Optional[List[str]] = None,
        statuses: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        duration_min: Optional[int] = None,
        duration_max: Optional[int] = None,
        store_ids: Optional[List[int]] = None,
        sort_by: str = "relevance",
        sort_order: str = "desc",
        page: int = 1,
        page_size: int = 20,
        user_role_id: Optional[int] = None,
        user_store_id: Optional[int] = None,
    ) -> dict:
        """
        Faceted search for courses.
        Returns courses matching filters and facet counts for UI.
        """
        # Build base query
        base_query = select(Course)

        # Apply filters
        if query:
            base_query = base_query.where(
                Course.title_ru.ilike(f"%{query}%")
                | Course.title_tj.ilike(f"%{query}%")
                | Course.description_ru.ilike(f"%{query}%")
            )

        if category_ids:
            base_query = base_query.where(Course.category_id.in_(category_ids))

        if course_types:
            base_query = base_query.where(Course.course_type.in_(course_types))

        if statuses:
            base_query = base_query.where(Course.status.in_(statuses))
        else:
            # Default to published only
            base_query = base_query.where(Course.status == CourseStatus.PUBLISHED)

        if tags:
            # Search in JSON tags field
            for tag in tags:
                base_query = base_query.where(Course.tags.contains(tag))

        if duration_min is not None:
            base_query = base_query.where(Course.estimated_minutes >= duration_min)

        if duration_max is not None:
            base_query = base_query.where(Course.estimated_minutes <= duration_max)

        if store_ids:
            # Filter by target stores
            for store_id in store_ids:
                base_query = base_query.where(
                    Course.target_stores.contains(str(store_id))
                )

        # Apply visibility filter for non-admin users
        if user_role_id is not None or user_store_id is not None:
            base_query = self._visibility_filter(
                base_query, user_role_id, user_store_id
            )

        # Count total
        count_query = select(func.count()).select_from(base_query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        # Apply sorting
        if sort_by == "title":
            order_col = Course.title_ru
        elif sort_by == "created_at":
            order_col = Course.created_at
        elif sort_by == "popularity":
            order_col = Course.created_at  # TODO: implement view count
        else:  # relevance
            order_col = Course.created_at

        if sort_order == "asc":
            base_query = base_query.order_by(order_col.asc())
        else:
            base_query = base_query.order_by(order_col.desc())

        # Pagination
        offset = (page - 1) * page_size
        base_query = base_query.offset(offset).limit(page_size)

        result = await self.session.execute(base_query)
        courses = list(result.scalars().all())

        # Batch load module counts
        course_ids = [c.id for c in courses]
        if course_ids:
            count_result = await self.session.execute(
                select(CourseModule.course_id, func.count(CourseModule.id))
                .where(CourseModule.course_id.in_(course_ids))
                .group_by(CourseModule.course_id)
            )
            modules_count_map = dict(count_result.all())
            for course in courses:
                object.__setattr__(
                    course, "modules_count", modules_count_map.get(course.id, 0)
                )

        # Compute facets
        facets = await self._compute_facets(query, statuses)

        return {"courses": courses, "total": total, "facets": facets}

    async def _compute_facets(
        self, query: Optional[str] = None, statuses: Optional[List[str]] = None
    ) -> dict:
        """Compute facet counts for search results."""
        facets = {
            "categories": [],
            "course_types": [],
            "statuses": [],
            "tags": [],
            "duration_ranges": [],
            "stores": [],
        }

        # Base filter for facets (apply text query if present)
        base_filter = []
        if query:
            base_filter.append(
                Course.title_ru.ilike(f"%{query}%")
                | Course.title_tj.ilike(f"%{query}%")
            )

        # Category facets
        cat_query = (
            select(
                CourseCategory.id,
                CourseCategory.name_ru,
                CourseCategory.name_tj,
                func.count(Course.id).label("count"),
            )
            .join(Course, Course.category_id == CourseCategory.id)
            .where(Course.status == CourseStatus.PUBLISHED)
        )
        if base_filter:
            for f in base_filter:
                cat_query = cat_query.where(f)
        cat_query = cat_query.group_by(CourseCategory.id)

        cat_result = await self.session.execute(cat_query)
        for row in cat_result.all():
            facets["categories"].append(
                {"id": row[0], "name_ru": row[1], "name_tj": row[2], "count": row[3]}
            )

        # Course type facets
        type_query = select(Course.course_type, func.count(Course.id)).where(
            Course.status == CourseStatus.PUBLISHED
        )
        if base_filter:
            for f in base_filter:
                type_query = type_query.where(f)
        type_query = type_query.group_by(Course.course_type)

        type_result = await self.session.execute(type_query)
        type_labels = {"standard": "Стандартный", "scorm": "SCORM", "video": "Видео"}
        for row in type_result.all():
            facets["course_types"].append(
                {
                    "value": row[0],
                    "label": type_labels.get(row[0], row[0]),
                    "count": row[1],
                }
            )

        # Status facets (for admins)
        if statuses is None or len(statuses) > 1:
            status_query = select(Course.status, func.count(Course.id)).group_by(
                Course.status
            )
            if base_filter:
                for f in base_filter:
                    status_query = status_query.where(f)

            status_result = await self.session.execute(status_query)
            status_labels = {
                "draft": "Черновик",
                "published": "Опубликован",
                "archived": "Архив",
            }
            for row in status_result.all():
                facets["statuses"].append(
                    {
                        "value": row[0],
                        "label": status_labels.get(row[0], row[0]),
                        "count": row[1],
                    }
                )

        # Duration ranges
        duration_ranges = [
            (0, 30, "До 30 мин"),
            (30, 60, "30-60 мин"),
            (60, 120, "1-2 часа"),
            (120, 300, "2-5 часов"),
            (300, None, "Более 5 часов"),
        ]

        for min_val, max_val, label in duration_ranges:
            dur_query = (
                select(func.count(Course.id))
                .where(Course.status == CourseStatus.PUBLISHED)
                .where(Course.estimated_minutes >= min_val)
            )
            if max_val is not None:
                dur_query = dur_query.where(Course.estimated_minutes < max_val)
            if base_filter:
                for f in base_filter:
                    dur_query = dur_query.where(f)

            dur_result = await self.session.execute(dur_query)
            count = dur_result.scalar() or 0
            if count > 0:
                facets["duration_ranges"].append(
                    {
                        "value": f"{min_val}-{max_val or 'plus'}",
                        "label": label,
                        "count": count,
                    }
                )

        # Store facets
        store_query = (
            select(Store.id, Store.name, func.count(Course.id).label("count"))
            .join(
                Course,
                Course.target_stores.contains(func.cast(Store.id, type_=func.text())),
            )
            .where(Course.status == CourseStatus.PUBLISHED)
        )
        if base_filter:
            for f in base_filter:
                store_query = store_query.where(f)
        store_query = store_query.group_by(Store.id).limit(20)

        try:
            store_result = await self.session.execute(store_query)
            for row in store_result.all():
                facets["stores"].append({"id": row[0], "name": row[1], "count": row[2]})
        except Exception as e:
            # Store facets may fail if target_stores format doesn't match
            logger.warning(f"Failed to compute store facets: {e}")

        return facets
