"""
Course Builder Service - wizard workflow management.
"""

import json
import logging
from datetime import datetime
from typing import Optional, List, Tuple, Dict, Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func
from sqlmodel import select

from app.activities import (
    BuilderCompletionField,
    BuilderInlineHandler,
    BuilderValidationLevel,
    get_activity_definition,
    get_builder_missing_content_message,
    get_legacy_module_type_for_activity,
    is_builder_content_configured,
    normalize_activity_key,
)
from app.utils.datetime_utils import utc_now

from app.models.course_builder import CourseDraft, WizardStep, ModuleTemplate
from app.models.course import Course, CourseModule, CourseStatus, ModuleType
from app.models.audit_log import AuditLog, AuditActionType
from app.models.quiz import (
    Quiz, Question, QuizQuestion, QuestionType, QuizType,
    Survey, SurveyQuestion,
)
from app.schemas.course_builder import (
    BasicInfoData, StructureData, ContentData,
    CompletionData, TargetingData, AssignmentData,
    WizardState, CoursePreview, ModuleStructureItem
)

logger = logging.getLogger(__name__)

# Step order for navigation
STEP_ORDER = [
    WizardStep.BASIC_INFO,
    WizardStep.STRUCTURE,
    WizardStep.CONTENT,
    WizardStep.COMPLETION,
    WizardStep.TARGETING,
    WizardStep.ASSIGNMENT,
    WizardStep.PREVIEW,
]

class CourseBuilderService:
    """Service for course builder wizard."""

    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _activity_key_from_module_data(module_data: Dict[str, Any], default: str = "text") -> str:
        """Resolve canonical builder activity key from new or legacy fields."""
        return (
            normalize_activity_key(
                module_data.get("activity_key"),
                module_data.get("module_type"),
            )
            or default
        )

    @staticmethod
    def _activity_definition_from_module_data(module_data: Dict[str, Any]):
        """Resolve activity definition for builder module payload."""
        return get_activity_definition(
            CourseBuilderService._activity_key_from_module_data(module_data)
        )

    @staticmethod
    def _normalize_completion_rule(activity_key: str, rule: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize builder completion rule against activity metadata."""
        definition = get_activity_definition(activity_key)
        normalized = dict(rule)
        completion_modes = definition.completion_modes if definition is not None else ("auto",)
        completion_type = normalized.get("completion_type") or completion_modes[0]
        if completion_type not in completion_modes:
            completion_type = completion_modes[0]
        normalized["completion_type"] = completion_type

        completion_fields = set(definition.builder_completion_fields if definition is not None else ())
        if BuilderCompletionField.PASS_SCORE not in completion_fields:
            normalized["pass_score"] = None
        if BuilderCompletionField.MIN_WATCH_PERCENT not in completion_fields:
            normalized["min_watch_percent"] = None

        return normalized

    async def _serialize_inline_builder_payload(
        self,
        activity_key: str,
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Serialize linked inline builder content based on registry metadata."""
        definition = get_activity_definition(activity_key)
        if (
            definition is None
            or not definition.builder_inline_payload_key
            or not definition.builder_link_config_key
        ):
            return {}

        linked_id = config.get(definition.builder_link_config_key)
        if not isinstance(linked_id, int):
            return {}

        serializer_map = {
            BuilderInlineHandler.QUIZ: self._serialize_quiz_for_builder,
            BuilderInlineHandler.SURVEY: self._serialize_survey_for_builder,
        }
        serializer = serializer_map.get(definition.builder_inline_handler)
        if serializer is None:
            return {}

        payload = await serializer(linked_id)
        if not payload:
            return {}

        return {definition.builder_inline_payload_key: payload}

    async def _create_inline_builder_content(
        self,
        activity_key: str,
        normalized_module: Dict[str, Any],
        content_config: Dict[str, Any],
        module: CourseModule,
        course: Course,
        user_id: int,
    ) -> Optional[Dict[str, int]]:
        """Persist inline builder content and return module config patch."""
        definition = get_activity_definition(activity_key)
        if (
            definition is None
            or not definition.builder_inline_payload_key
            or not definition.builder_link_config_key
        ):
            return None

        inline_payload = content_config.get(definition.builder_inline_payload_key)
        if not inline_payload:
            return None

        payload = {
            **inline_payload,
            "title_ru": (
                inline_payload.get("title_ru")
                or normalized_module.get("title_ru")
                or definition.builder_inline_default_title_ru
                or definition.label_ru
            ),
            "title_tj": (
                inline_payload.get("title_tj")
                or normalized_module.get("title_tj")
                or normalized_module.get("title_ru")
                or definition.builder_inline_default_title_tj
                or definition.label_tj
            ),
        }

        creator_map = {
            BuilderInlineHandler.QUIZ: lambda: self._create_inline_quiz(payload, module.id, user_id),
            BuilderInlineHandler.SURVEY: lambda: self._create_inline_survey(payload, course.id, user_id),
        }
        creator = creator_map.get(definition.builder_inline_handler)
        linked_id = await creator() if creator is not None else None

        if not linked_id:
            return None

        return {definition.builder_link_config_key: linked_id}

    @staticmethod
    def _normalize_module_payload(module_data: Dict[str, Any], default: str = "text") -> Dict[str, Any]:
        """Ensure builder module payload carries both activity_key and module_type."""
        normalized = dict(module_data)
        activity_key = CourseBuilderService._activity_key_from_module_data(normalized, default=default)
        legacy_module_type = get_legacy_module_type_for_activity(activity_key)
        normalized["activity_key"] = activity_key
        normalized["module_type"] = (
            legacy_module_type.value
            if legacy_module_type is not None
            else normalized.get("module_type") or activity_key
        )
        return normalized

    @classmethod
    def _normalize_modules_payload(cls, modules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Normalize a builder structure module list."""
        return [
            cls._normalize_module_payload(module)
            for module in modules
        ]

    # Draft Management

    async def create_draft(
        self,
        user_id: int,
        course_id: Optional[int] = None
    ) -> CourseDraft:
        """Create a new course draft."""
        draft = CourseDraft(
            course_id=course_id,
            created_by=user_id,
            current_step=WizardStep.BASIC_INFO,
            completed_steps=json.dumps([])
        )

        # If editing existing course, load its data
        if course_id:
            await self._load_course_to_draft(draft, course_id)

        self.session.add(draft)
        await self.session.commit()
        await self.session.refresh(draft)

        return draft

    async def get_draft(self, draft_id: int) -> Optional[CourseDraft]:
        """Get draft by ID."""
        result = await self.session.execute(
            select(CourseDraft).where(CourseDraft.id == draft_id)
        )
        return result.scalar_one_or_none()

    async def get_user_drafts(self, user_id: int) -> List[CourseDraft]:
        """Get all drafts for a user."""
        result = await self.session.execute(
            select(CourseDraft)
            .where(CourseDraft.created_by == user_id)
            .order_by(CourseDraft.updated_at.desc())
        )
        return list(result.scalars().all())

    async def delete_draft(self, draft_id: int) -> bool:
        """Delete a draft."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        await self.session.delete(draft)
        await self.session.commit()
        return True

    async def _load_course_to_draft(self, draft: CourseDraft, course_id: int):
        """Load existing course data into draft."""
        result = await self.session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()
        if not course:
            return

        # Load basic info
        basic_info = {
            "title_ru": course.title_ru,
            "title_tj": course.title_tj,
            "description_ru": course.description_ru,
            "description_tj": course.description_tj,
            "short_description_ru": course.short_description_ru,
            "short_description_tj": course.short_description_tj,
            "cover_url": course.cover_url,
            "category_id": course.category_id,
            "estimated_minutes": course.estimated_minutes,
            "tags": json.loads(course.tags) if course.tags else None
        }
        draft.basic_info_data = json.dumps(basic_info, ensure_ascii=False)

        # Load modules
        modules_result = await self.session.execute(
            select(CourseModule)
            .where(CourseModule.course_id == course_id)
            .order_by(CourseModule.sort_order)
        )
        modules = modules_result.scalars().all()

        structure = {
            "modules": [
                self._normalize_module_payload({
                    "id": m.id,
                    "title_ru": m.title_ru,
                    "title_tj": m.title_tj,
                    "activity_key": m.activity_key,
                    "module_type": m.module_type.value if hasattr(m.module_type, 'value') else m.module_type,
                    "sort_order": m.sort_order,
                    "estimated_minutes": m.estimated_minutes,
                })
                for m in modules
            ]
        }
        draft.structure_data = json.dumps(structure, ensure_ascii=False)

        content_entries = []
        for module in modules:
            module_type = self._activity_key_from_module_data({
                "activity_key": module.activity_key,
                "module_type": module.module_type.value if hasattr(module.module_type, 'value') else module.module_type,
            })
            config = json.loads(module.config_json) if module.config_json else {}
            content_entry: Dict[str, Any] = {
                "module_id": module.id,
                "content_id": module.content_id,
                "text_content_ru": module.text_content_ru,
                "text_content_tj": module.text_content_tj,
                "video_url": config.get("video_url"),
                "config": config,
            }
            content_entry.update(
                await self._serialize_inline_builder_payload(module_type, config)
            )

            content_entries.append(content_entry)

        draft.content_data = json.dumps({"modules_content": content_entries}, ensure_ascii=False)

        # Load completion data
        completion = {
            "course_completion_threshold": course.completion_threshold,
            "completion_points": course.completion_points,
            "certificate_enabled": course.certificate_enabled,
            "modules_rules": [
                {
                    "module_id": m.id,
                    "completion_type": m.completion_type,
                    "is_required": m.is_required,
                    "pass_score": m.pass_score,
                    "min_watch_percent": m.min_watch_percent
                }
                for m in modules
            ]
        }
        draft.completion_data = json.dumps(completion, ensure_ascii=False)

        # Load targeting data
        targeting = {
            "is_public": course.is_public,
            "target_roles": json.loads(course.target_roles) if course.target_roles else None,
            "target_stores": json.loads(course.target_stores) if course.target_stores else None
        }
        draft.targeting_data = json.dumps(targeting, ensure_ascii=False)

    async def _serialize_quiz_for_builder(self, quiz_id: int) -> Optional[Dict[str, Any]]:
        """Load a linked quiz into builder-friendly inline config."""
        quiz_result = await self.session.execute(
            select(Quiz).where(Quiz.id == quiz_id)
        )
        quiz = quiz_result.scalar_one_or_none()
        if not quiz:
            return None

        questions_result = await self.session.execute(
            select(QuizQuestion, Question)
            .join(Question, Question.id == QuizQuestion.question_id)
            .where(QuizQuestion.quiz_id == quiz_id)
            .order_by(QuizQuestion.sort_order)
        )

        questions: List[Dict[str, Any]] = []
        for _, question in questions_result.all():
            options = json.loads(question.options_json) if question.options_json else []
            questions.append({
                "question_ru": question.question_ru,
                "question_tj": question.question_tj,
                "question_type": question.question_type.value if hasattr(question.question_type, "value") else question.question_type,
                "points": question.points,
                "correct_answer": question.correct_answer,
                "explanation_ru": question.explanation_ru,
                "explanation_tj": question.explanation_tj,
                "options": [
                    {
                        "text_ru": opt.get("text_ru", ""),
                        "text_tj": opt.get("text_tj", opt.get("text_ru", "")),
                        "is_correct": opt.get("is_correct", False),
                    }
                    for opt in options
                ],
            })

        return {
            "title_ru": quiz.title_ru,
            "title_tj": quiz.title_tj,
            "description_ru": quiz.description_ru,
            "description_tj": quiz.description_tj,
            "passing_score": quiz.passing_score,
            "max_attempts": quiz.max_attempts,
            "time_limit_minutes": quiz.time_limit_minutes,
            "randomize_questions": quiz.randomize_questions,
            "randomize_answers": quiz.randomize_answers,
            "show_correct_answers": quiz.show_correct_answers,
            "show_explanations": quiz.show_explanations,
            "questions": questions,
        }

    async def _serialize_survey_for_builder(self, survey_id: int) -> Optional[Dict[str, Any]]:
        """Load a linked survey into builder-friendly inline config."""
        survey_result = await self.session.execute(
            select(Survey).where(Survey.id == survey_id)
        )
        survey = survey_result.scalar_one_or_none()
        if not survey:
            return None

        questions_result = await self.session.execute(
            select(SurveyQuestion)
            .where(SurveyQuestion.survey_id == survey_id)
            .order_by(SurveyQuestion.sort_order)
        )
        questions = []
        for question in questions_result.scalars().all():
            options = json.loads(question.options_json) if question.options_json else []
            questions.append({
                "question_ru": question.question_ru,
                "question_tj": question.question_tj,
                "question_type": question.question_type,
                "is_required": question.is_required,
                "options": [
                    {
                        "text_ru": opt.get("text_ru", ""),
                        "text_tj": opt.get("text_tj", opt.get("text_ru", "")),
                    }
                    for opt in options
                ],
            })

        return {
            "title_ru": survey.title_ru,
            "title_tj": survey.title_tj,
            "description_ru": survey.description_ru,
            "description_tj": survey.description_tj,
            "is_anonymous": survey.is_anonymous,
            "allow_multiple_submissions": survey.allow_multiple_submissions,
            "show_results": survey.show_results,
            "questions": questions,
        }

    # Step Navigation

    def get_next_step(self, current: WizardStep) -> Optional[WizardStep]:
        """Get next step in wizard."""
        try:
            idx = STEP_ORDER.index(current)
            if idx < len(STEP_ORDER) - 1:
                return STEP_ORDER[idx + 1]
        except ValueError:
            pass
        return None

    def get_prev_step(self, current: WizardStep) -> Optional[WizardStep]:
        """Get previous step in wizard."""
        try:
            idx = STEP_ORDER.index(current)
            if idx > 0:
                return STEP_ORDER[idx - 1]
        except ValueError:
            pass
        return None

    # Step Saving

    async def save_step(
        self,
        draft_id: int,
        step: WizardStep,
        data: Dict[str, Any],
        auto_save: bool = False
    ) -> Tuple[bool, List[str], Optional[WizardStep]]:
        """
        Save step data to draft.

        Returns:
            Tuple of (success, validation_errors, next_step)
        """
        draft = await self.get_draft(draft_id)
        if not draft:
            return False, ["Черновик не найден"], None

        if step == WizardStep.STRUCTURE:
            data = {
                **data,
                "modules": self._normalize_modules_payload(data.get("modules", [])),
            }

        # Validate step data
        errors = self._validate_step(step, data)

        # Save data regardless of validation (for auto-save)
        data_json = json.dumps(data, ensure_ascii=False)

        if step == WizardStep.BASIC_INFO:
            draft.basic_info_data = data_json
        elif step == WizardStep.STRUCTURE:
            draft.structure_data = data_json
        elif step == WizardStep.CONTENT:
            draft.content_data = data_json
        elif step == WizardStep.COMPLETION:
            draft.completion_data = data_json
        elif step == WizardStep.TARGETING:
            draft.targeting_data = data_json
        elif step == WizardStep.ASSIGNMENT:
            draft.assignment_data = data_json

        # Update completed steps if no errors
        completed = json.loads(draft.completed_steps or "[]")
        if not errors and step.value not in completed:
            completed.append(step.value)
            draft.completed_steps = json.dumps(completed)

        # Update current step
        if not errors and not auto_save:
            next_step = self.get_next_step(step)
            if next_step:
                draft.current_step = next_step
        else:
            next_step = None

        draft.updated_at = utc_now()
        if auto_save:
            draft.last_auto_save = utc_now()

        draft.validation_errors = json.dumps(errors) if errors else None

        self.session.add(draft)
        await self.session.commit()

        return len(errors) == 0, errors, next_step

    def _validate_step(self, step: WizardStep, data: Dict[str, Any]) -> List[str]:
        """Validate step data."""
        errors = []

        if step == WizardStep.BASIC_INFO:
            if not data.get("title_ru"):
                errors.append("Название курса (RU) обязательно")
            if not data.get("title_tj"):
                errors.append("Название курса (TJ) обязательно")

        elif step == WizardStep.STRUCTURE:
            modules = self._normalize_modules_payload(data.get("modules", []))
            if not modules:
                errors.append("Добавьте хотя бы один модуль")
            for i, m in enumerate(modules):
                if not m.get("title_ru"):
                    errors.append(f"Модуль {i+1}: название (RU) обязательно")
                if not self._activity_key_from_module_data(m):
                    errors.append(f"Модуль {i+1}: тип модуля обязателен")

        elif step == WizardStep.CONTENT:
            # Content validation is module-type specific
            pass

        elif step == WizardStep.COMPLETION:
            threshold = data.get("course_completion_threshold", 100)
            if not (0 <= threshold <= 100):
                errors.append("Порог завершения должен быть от 0 до 100")
            points = data.get("completion_points", 100)
            if points is None or int(points) < 0:
                errors.append("Баллы за завершение не могут быть отрицательными")

        elif step == WizardStep.TARGETING:
            # At least one target or public
            if not data.get("is_public"):
                if not data.get("target_roles") and not data.get("target_stores"):
                    errors.append("Выберите целевую аудиторию или сделайте курс публичным")

        return errors

    # Get Wizard State

    async def get_wizard_state(self, draft_id: int) -> Optional[WizardState]:
        """Get current wizard state."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return None

        completed = json.loads(draft.completed_steps or "[]")
        completed_steps = [WizardStep(s) for s in completed]

        # Check if can publish
        required_steps = [WizardStep.BASIC_INFO, WizardStep.STRUCTURE]
        can_publish = all(s.value in completed for s in required_steps)

        errors = {}
        if draft.validation_errors:
            errors = {draft.current_step.value: json.loads(draft.validation_errors)}

        return WizardState(
            draft_id=draft.id,
            course_id=draft.course_id,
            current_step=draft.current_step,
            completed_steps=completed_steps,
            can_publish=can_publish,
            validation_errors=errors
        )

    async def get_step_data(
        self,
        draft_id: int,
        step: WizardStep
    ) -> Optional[Dict[str, Any]]:
        """Get data for a specific step."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return None

        data_field = {
            WizardStep.BASIC_INFO: draft.basic_info_data,
            WizardStep.STRUCTURE: draft.structure_data,
            WizardStep.CONTENT: draft.content_data,
            WizardStep.COMPLETION: draft.completion_data,
            WizardStep.TARGETING: draft.targeting_data,
            WizardStep.ASSIGNMENT: draft.assignment_data,
        }.get(step)

        if data_field:
            data = json.loads(data_field)
            if step == WizardStep.STRUCTURE:
                data["modules"] = self._normalize_modules_payload(data.get("modules", []))
            return data
        return {}

    # Preview

    async def get_preview(self, draft_id: int) -> Optional[CoursePreview]:
        """Generate course preview from draft."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return None

        basic_info = json.loads(draft.basic_info_data or "{}")
        structure = json.loads(draft.structure_data or '{"modules": []}')
        completion = json.loads(draft.completion_data or "{}")
        targeting = json.loads(draft.targeting_data or "{}")
        assignment = json.loads(draft.assignment_data or "{}")

        modules = [
            ModuleStructureItem(**self._normalize_module_payload(m))
            for m in structure.get("modules", [])
        ]

        # Build target audience description
        audience = "Все сотрудники"
        if not targeting.get("is_public"):
            parts = []
            if targeting.get("target_roles"):
                parts.append(f"{len(targeting['target_roles'])} ролей")
            if targeting.get("target_stores"):
                parts.append(f"{len(targeting['target_stores'])} магазинов")
            if parts:
                audience = ", ".join(parts)

        # Validation warnings
        warnings = []
        if not modules:
            warnings.append("Нет модулей")
        if not basic_info.get("cover_url"):
            warnings.append("Нет обложки курса")

        return CoursePreview(
            title_ru=basic_info.get("title_ru", ""),
            title_tj=basic_info.get("title_tj", ""),
            description_ru=basic_info.get("description_ru"),
            cover_url=basic_info.get("cover_url"),
            estimated_minutes=basic_info.get("estimated_minutes", 0),
            modules_count=len(modules),
            modules=modules,
            target_audience=audience,
            completion_threshold=completion.get("course_completion_threshold", 100),
            certificate_enabled=completion.get("certificate_enabled", False),
            auto_assign=assignment.get("auto_assign", False),
            validation_warnings=warnings
        )

    # Publish

    async def publish_course(
        self,
        draft_id: int,
        user_id: int,
        send_notifications: bool = True
    ) -> Tuple[bool, str, Optional[int]]:
        """
        Publish course from draft.

        Returns:
            Tuple of (success, message, course_id)
        """
        draft = await self.get_draft(draft_id)
        if not draft:
            return False, "Черновик не найден", None

        # Validate required steps
        completed = json.loads(draft.completed_steps or "[]")
        if WizardStep.BASIC_INFO.value not in completed:
            return False, "Заполните основную информацию", None
        if WizardStep.STRUCTURE.value not in completed:
            return False, "Добавьте модули курса", None

        basic_info = json.loads(draft.basic_info_data or "{}")
        structure = json.loads(draft.structure_data or '{"modules": []}')
        content = json.loads(draft.content_data or '{"modules_content": []}')
        completion = json.loads(draft.completion_data or "{}")
        targeting = json.loads(draft.targeting_data or "{}")

        try:
            if draft.course_id:
                # Update existing course
                result = await self.session.execute(
                    select(Course).where(Course.id == draft.course_id)
                )
                course = result.scalar_one_or_none()
                if not course:
                    return False, "Курс не найден", None
            else:
                # Create new course
                course = Course(
                    created_by=user_id,
                    status=CourseStatus.DRAFT
                )

            # Update course fields
            course.title_ru = basic_info.get("title_ru", "")
            course.title_tj = basic_info.get("title_tj", "")
            course.description_ru = basic_info.get("description_ru")
            course.description_tj = basic_info.get("description_tj")
            course.short_description_ru = basic_info.get("short_description_ru")
            course.short_description_tj = basic_info.get("short_description_tj")
            course.cover_url = basic_info.get("cover_url")
            course.category_id = basic_info.get("category_id")
            course.estimated_minutes = basic_info.get("estimated_minutes", 0)
            course.tags = json.dumps(basic_info.get("tags")) if basic_info.get("tags") else None

            course.completion_threshold = completion.get("course_completion_threshold", 100)
            course.completion_points = completion.get("completion_points", 100)
            course.certificate_enabled = completion.get("certificate_enabled", False)

            course.is_public = targeting.get("is_public", False)
            course.target_roles = json.dumps(targeting.get("target_roles")) if targeting.get("target_roles") else None
            course.target_stores = json.dumps(targeting.get("target_stores")) if targeting.get("target_stores") else None

            course.status = CourseStatus.PUBLISHED
            course.published_at = utc_now()
            course.published_by = user_id
            course.updated_by = user_id
            course.updated_at = utc_now()
            course.version += 1

            self.session.add(course)
            await self.session.flush()

            # Create/update modules
            modules_data = structure.get("modules", [])
            completion_rules = {
                r.get("module_id") or r.get("temp_id"): r
                for r in completion.get("modules_rules", [])
            }
            content_configs = {
                c.get("module_id") or c.get("temp_id"): c
                for c in content.get("modules_content", [])
            }

            # Delete old modules if editing
            if draft.course_id:
                old_modules = await self.session.execute(
                    select(CourseModule).where(CourseModule.course_id == course.id)
                )
                for old in old_modules.scalars().all():
                    await self.session.delete(old)

            # Create new modules
            for i, m_data in enumerate(modules_data):
                normalized_module = self._normalize_module_payload(m_data)
                activity_key = normalized_module["activity_key"]
                legacy_module_type = get_legacy_module_type_for_activity(activity_key)
                module_key = m_data.get("id") or m_data.get("temp_id")
                rule = self._normalize_completion_rule(
                    activity_key,
                    completion_rules.get(module_key, {}),
                )
                content_config = content_configs.get(module_key, {})

                module = CourseModule(
                    course_id=course.id,
                    title_ru=normalized_module.get("title_ru", ""),
                    title_tj=normalized_module.get("title_tj", ""),
                    activity_key=activity_key,
                    module_type=legacy_module_type or ModuleType.TEXT,
                    sort_order=i,
                    estimated_minutes=normalized_module.get("estimated_minutes", 0),
                    content_id=content_config.get("content_id"),
                    text_content_ru=content_config.get("text_content_ru"),
                    text_content_tj=content_config.get("text_content_tj"),
                    is_required=rule.get("is_required", True),
                    completion_type=rule.get("completion_type", "auto"),
                    pass_score=rule.get("pass_score"),
                    min_watch_percent=rule.get("min_watch_percent")
                )
                self.session.add(module)
                await self.session.flush()  # Get module ID

                config_patch = await self._create_inline_builder_content(
                    activity_key=activity_key,
                    normalized_module=normalized_module,
                    content_config=content_config,
                    module=module,
                    course=course,
                    user_id=user_id,
                )
                if config_patch:
                    module.config_json = json.dumps(config_patch, ensure_ascii=False)
                    self.session.add(module)
                    logger.info(
                        "Created inline %s for module %s",
                        activity_key,
                        module.id,
                    )

            await self.session.commit()

            # Delete draft
            await self.session.delete(draft)
            await self.session.commit()

            # Audit log
            audit = AuditLog(
                action_type=AuditActionType.COURSE_PUBLISHED,
                entity_type="course",
                entity_id=str(course.id),
                actor_user_id=user_id,
                payload_json=json.dumps({
                    "title": course.title_ru,
                    "modules_count": len(modules_data)
                })
            )
            self.session.add(audit)
            await self.session.commit()

            return True, "Курс опубликован", course.id

        except Exception as e:
            logger.error(f"Failed to publish course: {e}")
            return False, f"Ошибка публикации: {str(e)}", None

    # Inline Quiz Creation

    async def _create_inline_quiz(
        self,
        quiz_config: Dict[str, Any],
        module_id: int,
        user_id: int
    ) -> Optional[int]:
        """
        Create a quiz from inline configuration in course builder.

        Args:
            quiz_config: Inline quiz configuration dict
            module_id: Course module ID to link quiz to
            user_id: User creating the quiz

        Returns:
            Quiz ID if created successfully, None otherwise
        """
        try:
            # Create quiz
            quiz = Quiz(
                course_module_id=module_id,
                title_ru=quiz_config.get("title_ru", "Тест"),
                title_tj=quiz_config.get("title_tj", "Озмоиш"),
                description_ru=quiz_config.get("description_ru"),
                description_tj=quiz_config.get("description_tj"),
                quiz_type=QuizType.graded,
                time_limit_minutes=quiz_config.get("time_limit_minutes"),
                max_attempts=quiz_config.get("max_attempts", 3),
                passing_score=quiz_config.get("passing_score", 70),
                show_correct_answers=quiz_config.get("show_correct_answers", True),
                show_explanations=quiz_config.get("show_explanations", True),
                randomize_questions=quiz_config.get("randomize_questions", True),
                randomize_answers=quiz_config.get("randomize_answers", True),
                is_active=True,
                is_published=True,
                published_at=utc_now(),
                created_by=user_id
            )
            self.session.add(quiz)
            await self.session.flush()

            # Create questions and link to quiz
            questions_config = quiz_config.get("questions", [])
            for i, q_config in enumerate(questions_config):
                # Map inline question type to model question type
                q_type_str = q_config.get("question_type", "single_choice")
                try:
                    q_type = QuestionType(q_type_str)
                except ValueError:
                    q_type = QuestionType.single_choice

                # Build options JSON
                options = q_config.get("options", [])
                options_json = json.dumps([
                    {
                        "id": idx + 1,
                        "text_ru": opt.get("text_ru", ""),
                        "text_tj": opt.get("text_tj", opt.get("text_ru", "")),
                        "is_correct": opt.get("is_correct", False)
                    }
                    for idx, opt in enumerate(options)
                ], ensure_ascii=False)

                # Determine correct answer
                correct_answer = q_config.get("correct_answer")
                if not correct_answer and q_type in [QuestionType.single_choice, QuestionType.multiple_choice]:
                    # Extract from options
                    correct_ids = [
                        str(idx + 1)
                        for idx, opt in enumerate(options)
                        if opt.get("is_correct", False)
                    ]
                    correct_answer = ",".join(correct_ids)

                # Create question
                question = Question(
                    question_ru=q_config.get("question_ru", ""),
                    question_tj=q_config.get("question_tj", q_config.get("question_ru", "")),
                    explanation_ru=q_config.get("explanation_ru"),
                    explanation_tj=q_config.get("explanation_tj"),
                    question_type=q_type,
                    points=q_config.get("points", 1),
                    difficulty=1,
                    options_json=options_json if options else None,
                    correct_answer=correct_answer,
                    is_active=True,
                    created_by=user_id
                )
                self.session.add(question)
                await self.session.flush()

                # Link question to quiz
                quiz_question = QuizQuestion(
                    quiz_id=quiz.id,
                    question_id=question.id,
                    sort_order=i,
                    is_required=True
                )
                self.session.add(quiz_question)

            await self.session.flush()
            return quiz.id

        except Exception as e:
            logger.error(f"Failed to create inline quiz: {e}")
            return None

    async def _create_inline_survey(
        self,
        survey_config: Dict[str, Any],
        course_id: int,
        user_id: int,
    ) -> Optional[int]:
        """Create a survey from inline configuration in course builder."""
        try:
            survey = Survey(
                course_id=course_id,
                title_ru=survey_config.get("title_ru", "Опрос"),
                title_tj=survey_config.get("title_tj", "Пурсиш"),
                description_ru=survey_config.get("description_ru"),
                description_tj=survey_config.get("description_tj"),
                is_anonymous=survey_config.get("is_anonymous", True),
                allow_multiple_submissions=survey_config.get("allow_multiple_submissions", False),
                show_results=survey_config.get("show_results", False),
                is_active=True,
                is_published=True,
                published_at=utc_now(),
                created_by=user_id,
            )
            self.session.add(survey)
            await self.session.flush()

            questions_config = survey_config.get("questions", [])
            for i, q_config in enumerate(questions_config):
                question = SurveyQuestion(
                    survey_id=survey.id,
                    question_ru=q_config.get("question_ru", ""),
                    question_tj=q_config.get("question_tj", q_config.get("question_ru", "")),
                    question_type=q_config.get("question_type", "single_choice"),
                    is_required=q_config.get("is_required", True),
                    sort_order=i,
                    options_json=json.dumps(q_config.get("options", []), ensure_ascii=False) if q_config.get("options") else None,
                )
                self.session.add(question)

            await self.session.flush()
            return survey.id
        except Exception as e:
            logger.error(f"Failed to create inline survey: {e}")
            return None

    # Module Templates

    async def get_module_templates(self) -> List[ModuleTemplate]:
        """Get available module templates."""
        result = await self.session.execute(
            select(ModuleTemplate)
            .where(ModuleTemplate.is_active == True)
            .order_by(ModuleTemplate.sort_order)
        )
        return list(result.scalars().all())

    # ============ Advanced Operations ============

    async def duplicate_module(
        self,
        draft_id: int,
        module_index: int
    ) -> Tuple[bool, Optional[Dict]]:
        """Duplicate a module within the draft."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False, None

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = structure.get("modules", [])

        if module_index < 0 or module_index >= len(modules):
            return False, None

        # Clone module
        original = self._normalize_module_payload(modules[module_index])
        cloned = self._normalize_module_payload({
            "temp_id": f"dup_{original.get('temp_id', original.get('id'))}_{int(datetime.utcnow().timestamp())}",
            "title_ru": f"{original.get('title_ru', '')} (копия)",
            "title_tj": f"{original.get('title_tj', '')} (нусха)",
            "activity_key": original.get("activity_key"),
            "module_type": original.get("module_type"),
            "sort_order": len(modules),
            "estimated_minutes": original.get("estimated_minutes", 0)
        })

        modules.append(cloned)
        structure["modules"] = modules
        draft.structure_data = json.dumps(structure, ensure_ascii=False)

        # Clone content config if exists
        content = json.loads(draft.content_data or '{"modules_content": []}')
        original_key = original.get("id") or original.get("temp_id")

        for config in content.get("modules_content", []):
            if (config.get("module_id") or config.get("temp_id")) == original_key:
                cloned_content = config.copy()
                cloned_content["temp_id"] = cloned["temp_id"]
                cloned_content["module_id"] = None
                content["modules_content"].append(cloned_content)
                break

        draft.content_data = json.dumps(content, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True, cloned

    async def bulk_reorder_modules(
        self,
        draft_id: int,
        new_order: List[int]  # List of module indices in new order
    ) -> bool:
        """Reorder modules in bulk."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = structure.get("modules", [])

        if len(new_order) != len(modules):
            return False

        # Reorder
        reordered = []
        for idx in new_order:
            if 0 <= idx < len(modules):
                module = modules[idx]
                module["sort_order"] = len(reordered)
                reordered.append(module)

        structure["modules"] = reordered
        draft.structure_data = json.dumps(structure, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True

    async def delete_modules(
        self,
        draft_id: int,
        module_indices: List[int]
    ) -> bool:
        """Delete multiple modules at once."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = structure.get("modules", [])

        # Get module keys to delete
        keys_to_delete = set()
        for idx in sorted(module_indices, reverse=True):
            if 0 <= idx < len(modules):
                m = modules[idx]
                keys_to_delete.add(m.get("id") or m.get("temp_id"))
                modules.pop(idx)

        # Update sort orders
        for i, m in enumerate(modules):
            m["sort_order"] = i

        structure["modules"] = modules
        draft.structure_data = json.dumps(structure, ensure_ascii=False)

        # Remove content configs
        content = json.loads(draft.content_data or '{"modules_content": []}')
        content["modules_content"] = [
            c for c in content.get("modules_content", [])
            if (c.get("module_id") or c.get("temp_id")) not in keys_to_delete
        ]
        draft.content_data = json.dumps(content, ensure_ascii=False)

        # Remove completion rules
        completion = json.loads(draft.completion_data or '{"modules_rules": []}')
        completion["modules_rules"] = [
            r for r in completion.get("modules_rules", [])
            if (r.get("module_id") or r.get("temp_id")) not in keys_to_delete
        ]
        draft.completion_data = json.dumps(completion, ensure_ascii=False)

        draft.updated_at = utc_now()
        await self.session.commit()
        return True

    async def import_modules_from_course(
        self,
        draft_id: int,
        source_course_id: int,
        module_ids: Optional[List[int]] = None
    ) -> Tuple[bool, int]:
        """Import modules from another course."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False, 0

        # Get source modules
        query = select(CourseModule).where(CourseModule.course_id == source_course_id)
        if module_ids:
            query = query.where(CourseModule.id.in_(module_ids))
        query = query.order_by(CourseModule.sort_order)

        result = await self.session.execute(query)
        source_modules = list(result.scalars().all())

        if not source_modules:
            return False, 0

        structure = json.loads(draft.structure_data or '{"modules": []}')
        content = json.loads(draft.content_data or '{"modules_content": []}')
        modules = structure.get("modules", [])
        content_configs = content.get("modules_content", [])

        imported_count = 0
        for sm in source_modules:
            temp_id = f"imp_{sm.id}_{int(datetime.utcnow().timestamp())}"

            # Add module
            modules.append(self._normalize_module_payload({
                "temp_id": temp_id,
                "title_ru": sm.title_ru,
                "title_tj": sm.title_tj,
                "activity_key": sm.activity_key,
                "module_type": sm.module_type.value if hasattr(sm.module_type, 'value') else sm.module_type,
                "sort_order": len(modules),
                "estimated_minutes": sm.estimated_minutes
            }))

            # Add content config
            config = json.loads(sm.config_json) if sm.config_json else {}
            content_configs.append({
                "temp_id": temp_id,
                "content_id": sm.content_id,
                "text_content_ru": sm.text_content_ru,
                "text_content_tj": sm.text_content_tj,
                "video_url": config.get("video_url"),
                "config": config
            })

            imported_count += 1

        structure["modules"] = modules
        content["modules_content"] = content_configs

        draft.structure_data = json.dumps(structure, ensure_ascii=False)
        draft.content_data = json.dumps(content, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True, imported_count

    async def get_importable_courses(
        self,
        user_id: int,
        search: Optional[str] = None,
        limit: int = 20
    ) -> List[Dict]:
        """Get courses available for importing modules."""
        query = select(Course).where(
            Course.status == CourseStatus.PUBLISHED
        )

        if search:
            query = query.where(
                Course.title_ru.ilike(f"%{search}%") |
                Course.title_tj.ilike(f"%{search}%")
            )

        query = query.order_by(Course.title_ru).limit(limit)
        result = await self.session.execute(query)
        courses = result.scalars().all()

        # Get module counts
        course_ids = [c.id for c in courses]
        modules_count = {}
        if course_ids:
            count_result = await self.session.execute(
                select(CourseModule.course_id, func.count(CourseModule.id))
                .where(CourseModule.course_id.in_(course_ids))
                .group_by(CourseModule.course_id)
            )
            modules_count = dict(count_result.all())

        return [
            {
                "id": c.id,
                "title_ru": c.title_ru,
                "title_tj": c.title_tj,
                "modules_count": modules_count.get(c.id, 0),
                "cover_url": c.cover_url
            }
            for c in courses
        ]

    async def get_course_modules_for_import(
        self,
        course_id: int
    ) -> List[Dict]:
        """Get modules from a course for selective import."""
        result = await self.session.execute(
            select(CourseModule)
            .where(CourseModule.course_id == course_id)
            .order_by(CourseModule.sort_order)
        )
        modules = result.scalars().all()

        return [
            self._normalize_module_payload({
                "id": m.id,
                "title_ru": m.title_ru,
                "title_tj": m.title_tj,
                "activity_key": m.activity_key,
                "module_type": m.module_type.value if hasattr(m.module_type, 'value') else m.module_type,
                "estimated_minutes": m.estimated_minutes
            })
            for m in modules
        ]

    async def validate_draft(self, draft_id: int) -> Dict:
        """Comprehensive draft validation before publish."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return {"valid": False, "errors": ["Черновик не найден"]}

        errors = []
        warnings = []

        # Validate basic info
        basic_info = json.loads(draft.basic_info_data or "{}")
        if not basic_info.get("title_ru"):
            errors.append("Название курса (RU) обязательно")
        if not basic_info.get("title_tj"):
            errors.append("Название курса (TJ) обязательно")
        if len(basic_info.get("title_ru", "")) < 5:
            warnings.append("Название курса слишком короткое")
        if not basic_info.get("description_ru"):
            warnings.append("Рекомендуется добавить описание курса")
        if not basic_info.get("cover_url"):
            warnings.append("Рекомендуется добавить обложку курса")

        # Validate structure
        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = self._normalize_modules_payload(structure.get("modules", []))
        if not modules:
            errors.append("Добавьте хотя бы один модуль")
        else:
            for i, m in enumerate(modules):
                if not m.get("title_ru"):
                    errors.append(f"Модуль {i+1}: название (RU) обязательно")

        # Validate content
        content = json.loads(draft.content_data or '{"modules_content": []}')
        content_configs = {
            c.get("module_id") or c.get("temp_id"): c
            for c in content.get("modules_content", [])
        }

        for i, m in enumerate(modules):
            module_key = m.get("id") or m.get("temp_id")
            config = content_configs.get(module_key, {})
            activity_key = self._activity_key_from_module_data(m)
            definition = get_activity_definition(activity_key)

            if not is_builder_content_configured(activity_key, config):
                message = get_builder_missing_content_message(
                    activity_key=activity_key,
                    module_title=m.get("title_ru") or "Без названия",
                    module_index=i + 1,
                )
                if message:
                    if definition and definition.builder_missing_content_level == BuilderValidationLevel.WARNING:
                        warnings.append(message)
                    else:
                        errors.append(message)

        # Validate completion
        completion = json.loads(draft.completion_data or "{}")
        threshold = completion.get("course_completion_threshold", 100)
        if threshold < 50:
            warnings.append("Порог завершения курса очень низкий (менее 50%)")

        # Validate targeting
        targeting = json.loads(draft.targeting_data or "{}")
        if not targeting.get("is_public") and not targeting.get("target_roles") and not targeting.get("target_stores"):
            warnings.append("Курс не настроен на целевую аудиторию и не является публичным")

        return {
            "is_valid": len(errors) == 0,
            "errors": {"validation": errors} if errors else {},
            "warnings": warnings,
            "can_publish": len(errors) == 0,
            "stats": {
                "modules_count": len(modules),
                "total_minutes": sum(m.get("estimated_minutes", 0) for m in modules),
                "has_quizzes": any(self._activity_key_from_module_data(m) == "quiz" for m in modules),
                "has_video": any(self._activity_key_from_module_data(m) == "video" for m in modules)
            }
        }

    async def create_from_template(
        self,
        user_id: int,
        template_type: str  # "basic", "compliance", "product", "skills"
    ) -> CourseDraft:
        """Create a draft from a predefined template."""
        draft = CourseDraft(
            created_by=user_id,
            current_step=WizardStep.BASIC_INFO,
            completed_steps=json.dumps([])
        )

        if template_type == "basic":
            # Basic course template with intro, content, quiz
            draft.structure_data = json.dumps({
                "modules": [
                    {"temp_id": "intro", "title_ru": "Введение", "title_tj": "Муқаддима", "module_type": "text", "sort_order": 0, "estimated_minutes": 5},
                    {"temp_id": "main", "title_ru": "Основной материал", "title_tj": "Маводи асосӣ", "module_type": "video", "sort_order": 1, "estimated_minutes": 15},
                    {"temp_id": "quiz", "title_ru": "Проверка знаний", "title_tj": "Санҷиши дониш", "module_type": "quiz", "sort_order": 2, "estimated_minutes": 10}
                ]
            }, ensure_ascii=False)

        elif template_type == "compliance":
            # Compliance training with mandatory test
            draft.structure_data = json.dumps({
                "modules": [
                    {"temp_id": "intro", "title_ru": "Введение в требования", "title_tj": "Муқаддима ба талаботҳо", "module_type": "text", "sort_order": 0, "estimated_minutes": 5},
                    {"temp_id": "main", "title_ru": "Основные требования", "title_tj": "Талаботҳои асосӣ", "module_type": "text", "sort_order": 1, "estimated_minutes": 20},
                    {"temp_id": "cases", "title_ru": "Примеры и ситуации", "title_tj": "Мисолҳо ва ҳолатҳо", "module_type": "text", "sort_order": 2, "estimated_minutes": 15},
                    {"temp_id": "quiz", "title_ru": "Обязательный тест", "title_tj": "Озмоиши ҳатмӣ", "module_type": "quiz", "sort_order": 3, "estimated_minutes": 20}
                ]
            }, ensure_ascii=False)
            # Compliance requires high pass score
            draft.completion_data = json.dumps({
                "course_completion_threshold": 100,
                "certificate_enabled": True,
                "modules_rules": [
                    {"temp_id": "quiz", "is_required": True, "pass_score": 80}
                ]
            }, ensure_ascii=False)

        elif template_type == "product":
            # Product knowledge training
            draft.structure_data = json.dumps({
                "modules": [
                    {"temp_id": "overview", "title_ru": "Обзор продукта", "title_tj": "Шарҳи маҳсулот", "module_type": "video", "sort_order": 0, "estimated_minutes": 10},
                    {"temp_id": "features", "title_ru": "Характеристики и преимущества", "title_tj": "Хусусиятҳо ва бартариятҳо", "module_type": "text", "sort_order": 1, "estimated_minutes": 15},
                    {"temp_id": "demo", "title_ru": "Демонстрация", "title_tj": "Намоиш", "module_type": "video", "sort_order": 2, "estimated_minutes": 15},
                    {"temp_id": "faq", "title_ru": "Частые вопросы", "title_tj": "Саволҳои маъмулӣ", "module_type": "text", "sort_order": 3, "estimated_minutes": 10},
                    {"temp_id": "quiz", "title_ru": "Проверка знаний", "title_tj": "Санҷиши дониш", "module_type": "quiz", "sort_order": 4, "estimated_minutes": 10}
                ]
            }, ensure_ascii=False)

        elif template_type == "skills":
            # Skills development course
            draft.structure_data = json.dumps({
                "modules": [
                    {"temp_id": "theory", "title_ru": "Теоретическая часть", "title_tj": "Қисми назариявӣ", "module_type": "text", "sort_order": 0, "estimated_minutes": 20},
                    {"temp_id": "video1", "title_ru": "Видео-урок 1", "title_tj": "Видео-дарс 1", "module_type": "video", "sort_order": 1, "estimated_minutes": 15},
                    {"temp_id": "practice1", "title_ru": "Практика 1", "title_tj": "Амалия 1", "module_type": "assignment", "sort_order": 2, "estimated_minutes": 30},
                    {"temp_id": "video2", "title_ru": "Видео-урок 2", "title_tj": "Видео-дарс 2", "module_type": "video", "sort_order": 3, "estimated_minutes": 15},
                    {"temp_id": "practice2", "title_ru": "Практика 2", "title_tj": "Амалия 2", "module_type": "assignment", "sort_order": 4, "estimated_minutes": 30},
                    {"temp_id": "final", "title_ru": "Финальный тест", "title_tj": "Озмоиши ниҳоӣ", "module_type": "quiz", "sort_order": 5, "estimated_minutes": 15}
                ]
            }, ensure_ascii=False)

        self.session.add(draft)
        await self.session.commit()
        await self.session.refresh(draft)
        return draft

    async def save_draft_snapshot(self, draft_id: int) -> bool:
        """Save current draft state as a snapshot for undo."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        # Store snapshot in draft metadata
        snapshot = {
            "timestamp": utc_now().isoformat(),
            "step": draft.current_step.value if draft.current_step else "basic_info",
            "basic_info_data": draft.basic_info_data,
            "structure_data": draft.structure_data,
            "content_data": draft.content_data,
            "completion_data": draft.completion_data,
            "targeting_data": draft.targeting_data,
            "assignment_data": draft.assignment_data
        }

        # Keep last 10 snapshots
        history = json.loads(draft.history_json or "[]")

        # If we're not at the end of history, truncate
        if draft.history_index >= 0 and draft.history_index < len(history) - 1:
            history = history[:draft.history_index + 1]

        history.append(snapshot)
        history = history[-10:]
        draft.history_json = json.dumps(history)
        draft.history_index = len(history) - 1

        await self.session.commit()
        return True

    async def restore_draft_snapshot(
        self,
        draft_id: int,
        snapshot_index: int = -1  # -1 = latest/previous
    ) -> bool:
        """Restore draft from a snapshot (undo)."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        history = json.loads(draft.history_json or "[]")
        if not history:
            return False

        # Calculate actual index
        actual_index = snapshot_index
        if actual_index == -1:
            # Undo: go to previous snapshot
            actual_index = draft.history_index - 1 if draft.history_index > 0 else 0

        if actual_index < 0 or actual_index >= len(history):
            return False

        try:
            snapshot = history[actual_index]
        except IndexError:
            return False

        # Restore
        draft.basic_info_data = snapshot.get("basic_info_data")
        draft.structure_data = snapshot.get("structure_data")
        draft.content_data = snapshot.get("content_data")
        draft.completion_data = snapshot.get("completion_data")
        draft.targeting_data = snapshot.get("targeting_data")
        draft.assignment_data = snapshot.get("assignment_data")
        draft.history_index = actual_index
        draft.updated_at = utc_now()

        await self.session.commit()
        return True

    async def get_draft_history(self, draft_id: int) -> List[Dict]:
        """Get draft change history."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return []

        history = json.loads(draft.history_json or "[]")
        result = []
        for i, h in enumerate(history):
            # Parse structure to get modules count
            structure = json.loads(h.get("structure_data") or '{"modules":[]}')
            modules = structure.get("modules", [])
            modules_count = len(modules)

            # Determine step from available data
            step = WizardStep.BASIC_INFO
            if h.get("assignment_data"):
                step = WizardStep.ASSIGNMENT
            elif h.get("targeting_data"):
                step = WizardStep.TARGETING
            elif h.get("completion_data"):
                step = WizardStep.COMPLETION
            elif h.get("content_data"):
                step = WizardStep.CONTENT
            elif h.get("structure_data"):
                step = WizardStep.STRUCTURE

            # Build summary
            summary = f"{modules_count} модулей"

            result.append({
                "index": i,
                "timestamp": h.get("timestamp"),
                "step": step,
                "summary": summary
            })

        return result

    # ============ Enhanced Module Operations ============

    async def move_module(
        self,
        draft_id: int,
        module_index: int,
        direction: str  # "up" or "down"
    ) -> bool:
        """Move a module up or down in the list."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = structure.get("modules", [])

        if module_index < 0 or module_index >= len(modules):
            return False

        new_index = module_index - 1 if direction == "up" else module_index + 1
        if new_index < 0 or new_index >= len(modules):
            return False

        # Swap modules
        modules[module_index], modules[new_index] = modules[new_index], modules[module_index]

        # Update sort orders
        for i, m in enumerate(modules):
            m["sort_order"] = i

        structure["modules"] = modules
        draft.structure_data = json.dumps(structure, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True

    async def add_module_at_position(
        self,
        draft_id: int,
        module_data: Dict,
        position: int = -1  # -1 = append at end
    ) -> Tuple[bool, Optional[Dict]]:
        """Add a new module at a specific position."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False, None

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = structure.get("modules", [])

        # Generate temp_id
        temp_id = f"new_{int(datetime.utcnow().timestamp())}_{len(modules)}"

        new_module = {
            "activity_key": module_data.get("activity_key"),
            "temp_id": temp_id,
            "title_ru": module_data.get("title_ru", "Новый модуль"),
            "title_tj": module_data.get("title_tj", "Модули нав"),
            "module_type": module_data.get("module_type", "text"),
            "sort_order": 0,
            "estimated_minutes": module_data.get("estimated_minutes", 10)
        }
        new_module = self._normalize_module_payload(new_module)

        # Insert at position
        if position < 0 or position >= len(modules):
            modules.append(new_module)
        else:
            modules.insert(position, new_module)

        # Update sort orders
        for i, m in enumerate(modules):
            m["sort_order"] = i

        structure["modules"] = modules
        draft.structure_data = json.dumps(structure, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True, new_module

    async def clone_draft(
        self,
        draft_id: int,
        user_id: int,
        new_title_suffix: str = " (копия)"
    ) -> Optional[CourseDraft]:
        """Clone an entire draft."""
        source = await self.get_draft(draft_id)
        if not source:
            return None

        # Create new draft
        new_draft = CourseDraft(
            created_by=user_id,
            current_step=source.current_step,
            completed_steps=source.completed_steps,
            basic_info_data=source.basic_info_data,
            structure_data=source.structure_data,
            content_data=source.content_data,
            completion_data=source.completion_data,
            targeting_data=source.targeting_data,
            assignment_data=source.assignment_data
        )

        # Update title with suffix
        if new_draft.basic_info_data:
            basic_info = json.loads(new_draft.basic_info_data)
            basic_info["title_ru"] = basic_info.get("title_ru", "") + new_title_suffix
            basic_info["title_tj"] = basic_info.get("title_tj", "") + " (нусха)"
            new_draft.basic_info_data = json.dumps(basic_info, ensure_ascii=False)

        self.session.add(new_draft)
        await self.session.commit()
        await self.session.refresh(new_draft)

        return new_draft

    async def get_draft_statistics(self, draft_id: int) -> Dict:
        """Get comprehensive statistics about the draft."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return {}

        # Parse data
        basic_info = json.loads(draft.basic_info_data or "{}")
        structure = json.loads(draft.structure_data or '{"modules": []}')
        content = json.loads(draft.content_data or '{"modules_content": []}')
        completion = json.loads(draft.completion_data or "{}")

        modules = structure.get("modules", [])
        content_configs = {
            c.get("module_id") or c.get("temp_id"): c
            for c in content.get("modules_content", [])
        }

        # Calculate stats
        total_minutes = sum(m.get("estimated_minutes", 0) for m in modules)
        module_types = {}
        configured_modules = 0
        unconfigured_modules = []

        for m in modules:
            normalized_module = self._normalize_module_payload(m, default="unknown")
            m_type = normalized_module.get("activity_key", "unknown")
            module_types[m_type] = module_types.get(m_type, 0) + 1

            # Check if configured
            key = normalized_module.get("id") or normalized_module.get("temp_id")
            config = content_configs.get(key, {})
            has_content = is_builder_content_configured(m_type, config)

            if has_content:
                configured_modules += 1
            else:
                unconfigured_modules.append(normalized_module.get("title_ru", "Без названия"))

        # Completion status
        completed_steps = json.loads(draft.completed_steps or "[]")

        return {
            "draft_id": draft_id,
            "title": basic_info.get("title_ru", "Без названия"),
            "current_step": draft.current_step.value if draft.current_step else "basic_info",
            "completed_steps_count": len(completed_steps),
            "total_steps": 7,
            "progress_percent": int(len(completed_steps) / 7 * 100),
            "modules": {
                "total": len(modules),
                "configured": configured_modules,
                "unconfigured": len(unconfigured_modules),
                "unconfigured_list": unconfigured_modules[:5],  # First 5
                "by_type": module_types
            },
            "estimated_duration": {
                "minutes": total_minutes,
                "hours": round(total_minutes / 60, 1),
                "formatted": f"{total_minutes // 60}ч {total_minutes % 60}мин" if total_minutes >= 60 else f"{total_minutes} мин"
            },
            "has_certificate": completion.get("certificate_enabled", False),
            "completion_threshold": completion.get("course_completion_threshold", 100),
            "last_updated": draft.updated_at.isoformat() if draft.updated_at else None,
            "created_at": draft.created_at.isoformat() if draft.created_at else None
        }

    async def auto_calculate_duration(self, draft_id: int) -> int:
        """Auto-calculate total course duration based on module content."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return 0

        structure = json.loads(draft.structure_data or '{"modules": []}')
        content = json.loads(draft.content_data or '{"modules_content": []}')

        modules = self._normalize_modules_payload(structure.get("modules", []))
        content_configs = {
            c.get("module_id") or c.get("temp_id"): c
            for c in content.get("modules_content", [])
        }

        total_minutes = 0

        for m in modules:
            m_type = self._activity_key_from_module_data(m)
            key = m.get("id") or m.get("temp_id")
            config = content_configs.get(key, {})

            if m_type == "text":
                # Estimate based on text length (avg reading speed: 200 words/min)
                text = config.get("text_content_ru", "")
                word_count = len(text.split()) if text else 0
                estimated = max(1, word_count // 200)
                total_minutes += estimated
                m["estimated_minutes"] = estimated

            elif m_type == "video":
                # Use configured duration or default
                total_minutes += m.get("estimated_minutes", 10)

            elif m_type == "quiz":
                # Estimate based on questions (2 min per question)
                quiz_config = config.get("inline_quiz", {})
                questions = quiz_config.get("questions", [])
                estimated = max(5, len(questions) * 2)
                total_minutes += estimated
                m["estimated_minutes"] = estimated
            elif m_type == "survey":
                survey_config = config.get("inline_survey", {})
                questions = survey_config.get("questions", [])
                estimated = max(3, len(questions) * 2) if questions else 5
                total_minutes += estimated
                m["estimated_minutes"] = estimated

            else:
                total_minutes += m.get("estimated_minutes", 10)

        # Update structure with new estimates
        structure["modules"] = modules
        draft.structure_data = json.dumps(structure, ensure_ascii=False)

        # Update basic info
        basic_info = json.loads(draft.basic_info_data or "{}")
        basic_info["estimated_minutes"] = total_minutes
        draft.basic_info_data = json.dumps(basic_info, ensure_ascii=False)

        draft.updated_at = utc_now()
        await self.session.commit()

        return total_minutes

    async def copy_module_to_draft(
        self,
        source_draft_id: int,
        module_index: int,
        target_draft_id: int
    ) -> Tuple[bool, Optional[Dict]]:
        """Copy a module from one draft to another."""
        source = await self.get_draft(source_draft_id)
        target = await self.get_draft(target_draft_id)

        if not source or not target:
            return False, None

        # Get source module
        source_structure = json.loads(source.structure_data or '{"modules": []}')
        source_modules = source_structure.get("modules", [])

        if module_index < 0 or module_index >= len(source_modules):
            return False, None

        source_module = self._normalize_module_payload(source_modules[module_index])
        source_key = source_module.get("id") or source_module.get("temp_id")

        # Get source content config
        source_content = json.loads(source.content_data or '{"modules_content": []}')
        source_config = None
        for c in source_content.get("modules_content", []):
            if (c.get("module_id") or c.get("temp_id")) == source_key:
                source_config = c.copy()
                break

        # Create new module in target
        target_structure = json.loads(target.structure_data or '{"modules": []}')
        target_content = json.loads(target.content_data or '{"modules_content": []}')
        target_modules = target_structure.get("modules", [])

        new_temp_id = f"copy_{int(datetime.utcnow().timestamp())}"

        new_module = self._normalize_module_payload({
            "temp_id": new_temp_id,
            "title_ru": source_module.get("title_ru", ""),
            "title_tj": source_module.get("title_tj", ""),
            "activity_key": source_module.get("activity_key"),
            "module_type": source_module.get("module_type"),
            "sort_order": len(target_modules),
            "estimated_minutes": source_module.get("estimated_minutes", 0)
        })

        target_modules.append(new_module)
        target_structure["modules"] = target_modules

        # Copy content config
        if source_config:
            new_config = source_config.copy()
            new_config["temp_id"] = new_temp_id
            new_config["module_id"] = None
            target_content["modules_content"].append(new_config)

        target.structure_data = json.dumps(target_structure, ensure_ascii=False)
        target.content_data = json.dumps(target_content, ensure_ascii=False)
        target.updated_at = utc_now()

        await self.session.commit()
        return True, new_module

    async def create_module_group(
        self,
        draft_id: int,
        group_name_ru: str,
        group_name_tj: str,
        module_indices: List[int]
    ) -> Tuple[bool, Optional[Dict]]:
        """Group modules under a section header."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False, None

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = self._normalize_modules_payload(structure.get("modules", []))
        groups = structure.get("groups", [])

        # Validate indices
        valid_indices = [i for i in module_indices if 0 <= i < len(modules)]
        if not valid_indices:
            return False, None

        # Create group
        group = {
            "id": f"group_{int(datetime.utcnow().timestamp())}",
            "name_ru": group_name_ru,
            "name_tj": group_name_tj,
            "module_indices": valid_indices,
            "collapsed": False
        }

        groups.append(group)
        structure["groups"] = groups

        draft.structure_data = json.dumps(structure, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True, group

    async def update_module_group(
        self,
        draft_id: int,
        group_id: str,
        name_ru: Optional[str] = None,
        name_tj: Optional[str] = None,
        module_indices: Optional[List[int]] = None,
        collapsed: Optional[bool] = None
    ) -> bool:
        """Update a module group."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        structure = json.loads(draft.structure_data or '{"modules": [], "groups": []}')
        groups = structure.get("groups", [])

        for group in groups:
            if group.get("id") == group_id:
                if name_ru is not None:
                    group["name_ru"] = name_ru
                if name_tj is not None:
                    group["name_tj"] = name_tj
                if module_indices is not None:
                    group["module_indices"] = module_indices
                if collapsed is not None:
                    group["collapsed"] = collapsed
                break
        else:
            return False

        structure["groups"] = groups
        draft.structure_data = json.dumps(structure, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True

    async def delete_module_group(self, draft_id: int, group_id: str) -> bool:
        """Delete a module group (modules remain)."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        structure = json.loads(draft.structure_data or '{"modules": [], "groups": []}')
        groups = structure.get("groups", [])

        structure["groups"] = [g for g in groups if g.get("id") != group_id]

        draft.structure_data = json.dumps(structure, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True

    async def set_module_prerequisites(
        self,
        draft_id: int,
        module_index: int,
        prerequisite_indices: List[int]
    ) -> bool:
        """Set prerequisite modules that must be completed first."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = structure.get("modules", [])

        if module_index < 0 or module_index >= len(modules):
            return False

        # Validate prerequisite indices
        valid_prereqs = [i for i in prerequisite_indices if 0 <= i < len(modules) and i != module_index]

        modules[module_index]["prerequisites"] = valid_prereqs

        structure["modules"] = modules
        draft.structure_data = json.dumps(structure, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True

    async def search_modules_in_draft(
        self,
        draft_id: int,
        query: str
    ) -> List[Dict]:
        """Search modules within a draft."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return []

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = structure.get("modules", [])

        query_lower = query.lower()
        results = []

        for i, m in enumerate(modules):
            title_ru = m.get("title_ru", "").lower()
            title_tj = m.get("title_tj", "").lower()
            normalized_module = self._normalize_module_payload(m)
            module_type = normalized_module.get("activity_key", "").lower()

            if query_lower in title_ru or query_lower in title_tj or query_lower in module_type:
                results.append({
                    "index": i,
                    "title_ru": normalized_module.get("title_ru"),
                    "title_tj": normalized_module.get("title_tj"),
                    "activity_key": normalized_module.get("activity_key"),
                    "module_type": normalized_module.get("module_type"),
                    "match_field": "title_ru" if query_lower in title_ru else ("title_tj" if query_lower in title_tj else "module_type")
                })

        return results

    async def get_module_preview(
        self,
        draft_id: int,
        module_index: int
    ) -> Optional[Dict]:
        """Get preview data for a specific module."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return None

        structure = json.loads(draft.structure_data or '{"modules": []}')
        content = json.loads(draft.content_data or '{"modules_content": []}')
        completion = json.loads(draft.completion_data or '{"modules_rules": []}')

        modules = structure.get("modules", [])
        if module_index < 0 or module_index >= len(modules):
            return None

        module = modules[module_index]
        module_key = module.get("id") or module.get("temp_id")

        # Find content config
        config = {}
        for c in content.get("modules_content", []):
            if (c.get("module_id") or c.get("temp_id")) == module_key:
                config = c
                break

        # Find completion rule
        rule = {}
        for r in completion.get("modules_rules", []):
            if (r.get("module_id") or r.get("temp_id")) == module_key:
                rule = r
                break

        return {
            "index": module_index,
            "module": module,
            "content": config,
            "completion_rule": rule,
            "has_content": bool(
                config.get("text_content_ru")
                or config.get("video_url")
                or config.get("content_id")
                or config.get("inline_quiz")
                or config.get("inline_survey")
            ),
            "prerequisites": module.get("prerequisites", [])
        }

    async def bulk_update_modules(
        self,
        draft_id: int,
        updates: List[Dict]  # [{"index": 0, "title_ru": "...", "estimated_minutes": 10}, ...]
    ) -> bool:
        """Bulk update multiple modules at once."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return False

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = structure.get("modules", [])

        for update in updates:
            idx = update.get("index")
            if idx is None or idx < 0 or idx >= len(modules):
                continue

            module = modules[idx]
            for key, value in update.items():
                if key != "index" and key in ["title_ru", "title_tj", "estimated_minutes", "module_type", "activity_key"]:
                    module[key] = value

            modules[idx] = self._normalize_module_payload(module)

        structure["modules"] = modules
        draft.structure_data = json.dumps(structure, ensure_ascii=False)
        draft.updated_at = utc_now()

        await self.session.commit()
        return True

    async def suggest_module_order(self, draft_id: int) -> List[int]:
        """Suggest optimal module order based on type and dependencies."""
        draft = await self.get_draft(draft_id)
        if not draft:
            return []

        structure = json.loads(draft.structure_data or '{"modules": []}')
        modules = self._normalize_modules_payload(structure.get("modules", []))

        if not modules:
            return []

        # Priority order by type
        type_priority = {
            "text": 1,      # Theory first
            "video": 2,     # Then video
            "scorm": 3,     # Interactive content
            "h5p": 3,
            "assignment": 4,  # Practice
            "quiz": 5,      # Assessment last
            "survey": 6
        }

        # Create list with original indices
        indexed_modules = [(i, m) for i, m in enumerate(modules)]

        # Sort by type priority
        sorted_modules = sorted(
            indexed_modules,
            key=lambda x: type_priority.get(self._activity_key_from_module_data(x[1]), 10)
        )

        return [i for i, _ in sorted_modules]
