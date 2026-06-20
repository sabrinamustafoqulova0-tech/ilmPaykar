"""
Builtin activity registry.

Phase 1 keeps the current module set but exposes it through a registry so
future activity types can be added without hardcoding frontend/backend lists.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Any

from app.models.course import ModuleType


class ActivityKind(str, Enum):
    RESOURCE = "resource"
    ACTIVITY = "activity"


class BuilderContentMode(str, Enum):
    NONE = "none"
    TEXT = "text"
    VIDEO_OR_CONTENT_BANK = "video_or_content_bank"
    INLINE_QUIZ_OR_CONTENT_BANK = "inline_quiz_or_content_bank"
    INLINE_SURVEY = "inline_survey"
    CONTENT_BANK = "content_bank"


class BuilderValidationLevel(str, Enum):
    NONE = "none"
    WARNING = "warning"
    ERROR = "error"


class BuilderCompletionField(str, Enum):
    PASS_SCORE = "pass_score"
    MIN_WATCH_PERCENT = "min_watch_percent"


class BuilderInlineHandler(str, Enum):
    QUIZ = "quiz"
    SURVEY = "survey"


class CourseLifecycleHandler(str, Enum):
    QUIZ = "quiz"
    SURVEY = "survey"
    ASSIGNMENT = "assignment"


class RuntimeCompletionHandler(str, Enum):
    VIDEO = "video"
    QUIZ = "quiz"
    ASSIGNMENT = "assignment"
    PACKAGE = "package"


class ModuleGradeHandler(str, Enum):
    SCORM = "scorm"
    H5P = "h5p"


@dataclass(frozen=True)
class ActivityDefinition:
    key: str
    label_ru: str
    label_tj: str
    kind: ActivityKind
    icon_key: str
    legacy_module_type: Optional[ModuleType] = None
    supports_content_bank: bool = False
    supports_inline_content: bool = False
    completion_modes: tuple[str, ...] = ("auto", "manual")
    builder_content_mode: BuilderContentMode = BuilderContentMode.NONE
    builder_missing_content_level: BuilderValidationLevel = BuilderValidationLevel.NONE
    builder_completion_fields: tuple[BuilderCompletionField, ...] = ()
    builder_inline_payload_key: Optional[str] = None
    builder_link_config_key: Optional[str] = None
    builder_inline_default_title_ru: Optional[str] = None
    builder_inline_default_title_tj: Optional[str] = None
    builder_inline_handler: Optional[BuilderInlineHandler] = None
    linked_config_key: Optional[str] = None
    course_clone_handler: Optional[CourseLifecycleHandler] = None
    course_delete_handler: Optional[CourseLifecycleHandler] = None
    completion_handler: Optional[RuntimeCompletionHandler] = None
    requires_pass_for_course_completion: bool = False
    module_grade_handler: Optional[ModuleGradeHandler] = None


_BUILTIN_ACTIVITY_DEFINITIONS: tuple[ActivityDefinition, ...] = (
    ActivityDefinition(
        key=ModuleType.TEXT.value,
        label_ru="Текст",
        label_tj="Матн",
        kind=ActivityKind.RESOURCE,
        icon_key="type",
        legacy_module_type=ModuleType.TEXT,
        supports_inline_content=True,
        completion_modes=("auto", "manual"),
        builder_content_mode=BuilderContentMode.TEXT,
        builder_missing_content_level=BuilderValidationLevel.WARNING,
    ),
    ActivityDefinition(
        key=ModuleType.VIDEO.value,
        label_ru="Видео",
        label_tj="Видео",
        kind=ActivityKind.RESOURCE,
        icon_key="video",
        legacy_module_type=ModuleType.VIDEO,
        supports_content_bank=True,
        supports_inline_content=True,
        completion_modes=("auto", "manual", "score"),
        builder_content_mode=BuilderContentMode.VIDEO_OR_CONTENT_BANK,
        builder_missing_content_level=BuilderValidationLevel.ERROR,
        builder_completion_fields=(BuilderCompletionField.MIN_WATCH_PERCENT,),
        completion_handler=RuntimeCompletionHandler.VIDEO,
    ),
    ActivityDefinition(
        key=ModuleType.SCORM.value,
        label_ru="SCORM",
        label_tj="SCORM",
        kind=ActivityKind.ACTIVITY,
        icon_key="package",
        legacy_module_type=ModuleType.SCORM,
        supports_content_bank=True,
        completion_modes=("auto", "manual", "score"),
        builder_content_mode=BuilderContentMode.CONTENT_BANK,
        builder_missing_content_level=BuilderValidationLevel.ERROR,
        builder_completion_fields=(BuilderCompletionField.PASS_SCORE,),
        completion_handler=RuntimeCompletionHandler.PACKAGE,
        requires_pass_for_course_completion=True,
        module_grade_handler=ModuleGradeHandler.SCORM,
    ),
    ActivityDefinition(
        key=ModuleType.H5P.value,
        label_ru="H5P",
        label_tj="H5P",
        kind=ActivityKind.ACTIVITY,
        icon_key="package",
        legacy_module_type=ModuleType.H5P,
        supports_content_bank=True,
        completion_modes=("auto", "manual", "score"),
        builder_content_mode=BuilderContentMode.CONTENT_BANK,
        builder_missing_content_level=BuilderValidationLevel.ERROR,
        builder_completion_fields=(BuilderCompletionField.PASS_SCORE,),
        completion_handler=RuntimeCompletionHandler.PACKAGE,
        requires_pass_for_course_completion=True,
        module_grade_handler=ModuleGradeHandler.H5P,
    ),
    ActivityDefinition(
        key=ModuleType.QUIZ.value,
        label_ru="Тест",
        label_tj="Санҷиш",
        kind=ActivityKind.ACTIVITY,
        icon_key="file-question",
        legacy_module_type=ModuleType.QUIZ,
        supports_inline_content=True,
        completion_modes=("auto", "score"),
        builder_content_mode=BuilderContentMode.INLINE_QUIZ_OR_CONTENT_BANK,
        builder_missing_content_level=BuilderValidationLevel.ERROR,
        builder_completion_fields=(BuilderCompletionField.PASS_SCORE,),
        builder_inline_payload_key="inline_quiz",
        builder_link_config_key="quiz_id",
        builder_inline_default_title_ru="Тест",
        builder_inline_default_title_tj="Озмоиш",
        builder_inline_handler=BuilderInlineHandler.QUIZ,
        linked_config_key="quiz_id",
        course_clone_handler=CourseLifecycleHandler.QUIZ,
        completion_handler=RuntimeCompletionHandler.QUIZ,
        requires_pass_for_course_completion=True,
    ),
    ActivityDefinition(
        key=ModuleType.SURVEY.value,
        label_ru="Опрос",
        label_tj="Пурсиш",
        kind=ActivityKind.ACTIVITY,
        icon_key="clipboard-list",
        legacy_module_type=ModuleType.SURVEY,
        supports_inline_content=True,
        completion_modes=("auto",),
        builder_content_mode=BuilderContentMode.INLINE_SURVEY,
        builder_missing_content_level=BuilderValidationLevel.ERROR,
        builder_inline_payload_key="inline_survey",
        builder_link_config_key="survey_id",
        builder_inline_default_title_ru="Опрос",
        builder_inline_default_title_tj="Пурсиш",
        builder_inline_handler=BuilderInlineHandler.SURVEY,
        linked_config_key="survey_id",
        course_clone_handler=CourseLifecycleHandler.SURVEY,
        course_delete_handler=CourseLifecycleHandler.SURVEY,
    ),
    ActivityDefinition(
        key=ModuleType.ASSIGNMENT.value,
        label_ru="Задание",
        label_tj="Супориш",
        kind=ActivityKind.ACTIVITY,
        icon_key="clipboard-check",
        legacy_module_type=ModuleType.ASSIGNMENT,
        supports_inline_content=True,
        completion_modes=("auto", "manual", "score"),
        linked_config_key="assignment_id",
        course_clone_handler=CourseLifecycleHandler.ASSIGNMENT,
        completion_handler=RuntimeCompletionHandler.ASSIGNMENT,
    ),
    ActivityDefinition(
        key=ModuleType.FILE.value,
        label_ru="Файл",
        label_tj="Файл",
        kind=ActivityKind.RESOURCE,
        icon_key="file",
        legacy_module_type=ModuleType.FILE,
        supports_content_bank=True,
        completion_modes=("auto", "manual"),
        builder_content_mode=BuilderContentMode.CONTENT_BANK,
        builder_missing_content_level=BuilderValidationLevel.ERROR,
    ),
)

_DEFINITIONS_BY_KEY = {definition.key: definition for definition in _BUILTIN_ACTIVITY_DEFINITIONS}


def list_activity_definitions() -> tuple[ActivityDefinition, ...]:
    """Return builtin activity definitions in UI order."""
    return _BUILTIN_ACTIVITY_DEFINITIONS


def get_activity_definition(key: str) -> Optional[ActivityDefinition]:
    """Return activity definition by key."""
    return _DEFINITIONS_BY_KEY.get(key)


def get_activity_definition_for_course_delete_handler(
    handler: CourseLifecycleHandler,
) -> Optional[ActivityDefinition]:
    """Return the activity definition bound to a course-delete lifecycle handler."""
    for definition in _BUILTIN_ACTIVITY_DEFINITIONS:
        if definition.course_delete_handler == handler:
            return definition
    return None


def normalize_activity_key(
    activity_key: Optional[str] = None,
    module_type: Optional[ModuleType | str] = None,
) -> Optional[str]:
    """Resolve canonical activity key from new or legacy identifiers."""
    if activity_key:
        key = activity_key.strip()
        if key in _DEFINITIONS_BY_KEY:
            return key

    if module_type is not None:
        legacy_value = module_type.value if hasattr(module_type, "value") else str(module_type)
        if legacy_value in _DEFINITIONS_BY_KEY:
            return legacy_value

    return None


def get_legacy_module_type_for_activity(key: str) -> Optional[ModuleType]:
    """Map activity key back to the legacy module type when available."""
    definition = get_activity_definition(key)
    if not definition:
        return None
    return definition.legacy_module_type


def is_builder_content_configured(
    activity_key: str,
    content_config: Optional[dict[str, Any]],
) -> bool:
    """Return whether the builder content step is configured for this activity."""
    definition = get_activity_definition(activity_key)
    if definition is None:
        return True

    config = content_config or {}
    mode = definition.builder_content_mode
    if mode == BuilderContentMode.NONE:
        return True
    if mode == BuilderContentMode.TEXT:
        return bool(config.get("text_content_ru"))
    if mode == BuilderContentMode.VIDEO_OR_CONTENT_BANK:
        return bool(config.get("video_url") or config.get("content_id"))
    if mode == BuilderContentMode.INLINE_QUIZ_OR_CONTENT_BANK:
        return bool(config.get("inline_quiz") or config.get("content_id"))
    if mode == BuilderContentMode.INLINE_SURVEY:
        return bool(config.get("inline_survey"))
    if mode == BuilderContentMode.CONTENT_BANK:
        return bool(config.get("content_id"))
    return True


def get_builder_missing_content_message(activity_key: str, module_title: str, module_index: int) -> Optional[str]:
    """Return the localized builder validation message for missing content."""
    definition = get_activity_definition(activity_key)
    if definition is None or definition.builder_missing_content_level == BuilderValidationLevel.NONE:
        return None

    prefix = f"Модуль {module_index} ({module_title})"
    mode = definition.builder_content_mode
    if mode == BuilderContentMode.TEXT:
        return f"{prefix}: нет текстового контента"
    if mode == BuilderContentMode.VIDEO_OR_CONTENT_BANK:
        return f"{prefix}: укажите видео"
    if mode == BuilderContentMode.INLINE_QUIZ_OR_CONTENT_BANK:
        return f"{prefix}: создайте тест"
    if mode == BuilderContentMode.INLINE_SURVEY:
        return f"{prefix}: настройте опрос"
    if mode == BuilderContentMode.CONTENT_BANK:
        return f"{prefix}: выберите файл из контент-банка или загрузите его"
    return None
