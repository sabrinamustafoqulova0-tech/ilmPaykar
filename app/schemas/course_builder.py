"""
Course Builder schemas for wizard API.
"""

from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, model_validator

from app.activities import (
    get_legacy_module_type_for_activity,
    normalize_activity_key,
)


def _normalize_module_identity(data: Dict[str, Any]) -> Dict[str, Any]:
    """Keep builder payloads compatible with both activity_key and module_type."""
    normalized = dict(data)
    activity_key = normalize_activity_key(
        normalized.get("activity_key"),
        normalized.get("module_type"),
    ) or "text"

    legacy_module_type = get_legacy_module_type_for_activity(activity_key)
    normalized["activity_key"] = activity_key
    normalized["module_type"] = (
        legacy_module_type.value
        if legacy_module_type is not None
        else normalized.get("module_type") or activity_key
    )
    return normalized


class WizardStep(str, Enum):
    BASIC_INFO = "basic_info"
    STRUCTURE = "structure"
    CONTENT = "content"
    COMPLETION = "completion"
    TARGETING = "targeting"
    ASSIGNMENT = "assignment"
    PREVIEW = "preview"


class InlineQuestionType(str, Enum):
    """Question types for inline quiz."""
    single_choice = "single_choice"
    multiple_choice = "multiple_choice"
    true_false = "true_false"
    text_input = "text_input"
    text_area = "text_area"
    scale = "scale"
    rating = "rating"


# Inline Quiz Configuration for Course Builder
class InlineQuestionOption(BaseModel):
    """Option for inline question."""
    text_ru: str = Field(..., max_length=1000)
    text_tj: Optional[str] = Field(None, max_length=1000)
    is_correct: bool = False


class InlineQuestionConfig(BaseModel):
    """Question configuration for inline quiz in course builder."""
    question_ru: str = Field(..., min_length=1, max_length=2000)
    question_tj: Optional[str] = Field(None, max_length=2000)
    question_type: InlineQuestionType = InlineQuestionType.single_choice
    points: int = Field(default=1, ge=1, le=100)
    options: List[InlineQuestionOption] = Field(default_factory=list)
    correct_answer: Optional[str] = None  # For text_input type
    explanation_ru: Optional[str] = None
    explanation_tj: Optional[str] = None


class InlineQuizConfig(BaseModel):
    """Inline quiz configuration for course builder wizard.

    Allows creating a quiz directly within the course builder
    without needing to use the separate quiz management UI.
    """
    title_ru: str = Field(..., min_length=1, max_length=500)
    title_tj: Optional[str] = Field(None, max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    passing_score: int = Field(default=70, ge=0, le=100)
    max_attempts: int = Field(default=3, ge=1, le=10)
    time_limit_minutes: Optional[int] = Field(None, ge=1, le=180)
    randomize_questions: bool = True
    randomize_answers: bool = True
    show_correct_answers: bool = True
    show_explanations: bool = True
    questions: List[InlineQuestionConfig] = Field(default_factory=list)


class InlineSurveyQuestionConfig(BaseModel):
    """Question configuration for inline survey in course builder."""
    question_ru: str = Field(..., min_length=1, max_length=2000)
    question_tj: Optional[str] = Field(None, max_length=2000)
    question_type: InlineQuestionType = InlineQuestionType.single_choice
    is_required: bool = True
    options: List[InlineQuestionOption] = Field(default_factory=list)


class InlineSurveyConfig(BaseModel):
    """Inline survey configuration for course builder wizard."""
    title_ru: str = Field(..., min_length=1, max_length=500)
    title_tj: Optional[str] = Field(None, max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    is_anonymous: bool = True
    allow_multiple_submissions: bool = False
    show_results: bool = False
    questions: List[InlineSurveyQuestionConfig] = Field(default_factory=list)


# Step 1: Basic Info
class BasicInfoData(BaseModel):
    """Step 1: Course basic information."""
    title_ru: str = Field(..., min_length=1, max_length=500)
    title_tj: str = Field(..., min_length=1, max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    short_description_ru: Optional[str] = Field(None, max_length=500)
    short_description_tj: Optional[str] = Field(None, max_length=500)
    cover_url: Optional[str] = None
    category_id: Optional[int] = None
    estimated_minutes: int = Field(default=0, ge=0)
    tags: Optional[List[str]] = None


# Step 2: Structure
class ModuleStructureItem(BaseModel):
    """Module in structure."""
    id: Optional[int] = None  # Null for new modules
    temp_id: Optional[str] = None  # Temporary ID for new modules
    title_ru: str
    title_tj: str
    activity_key: str = Field(default="text")
    module_type: str = Field(default="text")
    sort_order: int
    estimated_minutes: int = 0

    @model_validator(mode="before")
    @classmethod
    def _normalize_activity_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return _normalize_module_identity(value)
        return value


class StructureData(BaseModel):
    """Step 2: Course structure (modules list)."""
    modules: List[ModuleStructureItem] = []


# Step 3: Content
class ModuleContentConfig(BaseModel):
    """Content configuration for a module."""
    module_id: Optional[int] = None
    temp_id: Optional[str] = None
    content_id: Optional[int] = None  # Reference to content bank
    config: Optional[Dict[str, Any]] = None  # Module-specific config

    # For text modules
    text_content_ru: Optional[str] = None
    text_content_tj: Optional[str] = None

    # For video modules
    video_url: Optional[str] = None

    # For quiz modules - inline quiz created within course builder
    inline_quiz: Optional[InlineQuizConfig] = None
    inline_survey: Optional[InlineSurveyConfig] = None

    # Legacy field for backward compatibility
    quiz_config: Optional[Dict[str, Any]] = None  # Deprecated, use inline_quiz


class ContentData(BaseModel):
    """Step 3: Module content configuration."""
    modules_content: List[ModuleContentConfig] = []


# Step 4: Completion Rules
class ModuleCompletionRule(BaseModel):
    """Completion rule for a module."""
    module_id: Optional[int] = None
    temp_id: Optional[str] = None
    completion_type: str = "auto"  # auto, manual, score
    is_required: bool = True
    pass_score: Optional[int] = None  # For quiz/scorm (0-100)
    min_watch_percent: Optional[int] = None  # For video (0-100)
    max_attempts: Optional[int] = None  # For quiz


class CompletionData(BaseModel):
    """Step 4: Completion rules."""
    course_completion_threshold: int = Field(default=100, ge=0, le=100)
    completion_points: int = Field(default=100, ge=0)
    certificate_enabled: bool = False
    modules_rules: List[ModuleCompletionRule] = []


# Step 5: Targeting
class TargetingData(BaseModel):
    """Step 5: Target audience."""
    is_public: bool = False
    target_roles: Optional[List[int]] = None  # Role IDs
    target_stores: Optional[List[int]] = None  # Store IDs
    target_departments: Optional[List[str]] = None


# Step 6: Assignment Rules
class AssignmentRule(BaseModel):
    """Auto-assignment rule."""
    rule_type: str  # "role", "store", "department", "all"
    target_id: Optional[int] = None  # Role/Store ID
    target_value: Optional[str] = None  # Department name
    deadline_days: Optional[int] = None  # Days from assignment to deadline
    deadline_date: Optional[datetime] = None  # Fixed deadline


class AssignmentData(BaseModel):
    """Step 6: Assignment rules."""
    auto_assign: bool = False
    rules: List[AssignmentRule] = []
    send_notification: bool = True
    reminder_days: List[int] = [7, 3, 1]  # Days before deadline


# Wizard State
class WizardState(BaseModel):
    """Current wizard state."""
    draft_id: int
    course_id: Optional[int] = None
    current_step: WizardStep
    completed_steps: List[WizardStep] = []
    can_publish: bool = False
    validation_errors: Dict[str, List[str]] = {}


class WizardStepData(BaseModel):
    """Generic step data wrapper."""
    step: WizardStep
    data: Dict[str, Any]


class DraftCreateResponse(BaseModel):
    """Response when creating a new draft."""
    draft_id: int
    course_id: Optional[int] = None
    current_step: WizardStep


class DraftSaveRequest(BaseModel):
    """Request to save draft step."""
    step: WizardStep
    data: Dict[str, Any]
    auto_save: bool = False


class DraftSaveResponse(BaseModel):
    """Response after saving draft."""
    success: bool
    draft_id: int
    step: WizardStep
    validation_errors: List[str] = []
    next_step: Optional[WizardStep] = None


class PublishRequest(BaseModel):
    """Request to publish course from draft."""
    send_notifications: bool = True


class PublishResponse(BaseModel):
    """Response after publishing."""
    success: bool
    course_id: int
    message: str


# Module Templates
class ModuleTemplateRead(BaseModel):
    """Module template response."""
    id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    activity_key: str = Field(default="text")
    module_type: str = Field(default="text")
    category: Optional[str] = None
    icon: Optional[str] = None
    default_config: Optional[Dict[str, Any]] = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_activity_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return _normalize_module_identity(value)
        return value

    class Config:
        from_attributes = True


# Preview
class CoursePreview(BaseModel):
    """Course preview for wizard step 7."""
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    cover_url: Optional[str] = None
    estimated_minutes: int
    modules_count: int
    modules: List[ModuleStructureItem]
    target_audience: str  # "Все сотрудники" or specific roles/stores
    completion_threshold: int
    certificate_enabled: bool
    auto_assign: bool
    validation_warnings: List[str] = []


# Advanced Operations Schemas

class DuplicateModuleResponse(BaseModel):
    """Response after duplicating a module."""
    success: bool
    module: Optional[Dict[str, Any]] = None
    message: Optional[str] = None


class BulkReorderRequest(BaseModel):
    """Request to bulk reorder modules."""
    new_order: List[int] = Field(..., description="New order of module indices")


class BulkDeleteRequest(BaseModel):
    """Request to bulk delete modules."""
    module_indices: List[int] = Field(..., description="Indices of modules to delete")


class ImportModulesRequest(BaseModel):
    """Request to import modules from another course."""
    source_course_id: int
    module_ids: Optional[List[int]] = None  # None = import all modules


class ImportModulesResponse(BaseModel):
    """Response after importing modules."""
    success: bool
    imported_count: int
    message: Optional[str] = None


class ImportableCourse(BaseModel):
    """Course available for import."""
    id: int
    title_ru: str
    title_tj: str
    modules_count: int
    cover_url: Optional[str] = None


class ImportableModule(BaseModel):
    """Module available for import."""
    id: int
    title_ru: str
    title_tj: str
    activity_key: str = Field(default="text")
    module_type: str = Field(default="text")
    estimated_minutes: int

    @model_validator(mode="before")
    @classmethod
    def _normalize_activity_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return _normalize_module_identity(value)
        return value


class ValidationResult(BaseModel):
    """Validation result for draft."""
    is_valid: bool
    can_publish: bool
    errors: Dict[str, List[str]] = {}
    warnings: List[str] = []


class CourseTemplateType(str, Enum):
    """Course template types."""
    BASIC = "basic"  # Simple course with video + quiz
    COMPLIANCE = "compliance"  # Compliance training with test
    PRODUCT = "product"  # Product knowledge training
    SKILLS = "skills"  # Skills development


class CreateFromTemplateRequest(BaseModel):
    """Request to create draft from template."""
    template_type: CourseTemplateType


class HistorySnapshot(BaseModel):
    """Draft history snapshot."""
    index: int
    timestamp: datetime
    step: WizardStep
    summary: str  # Human-readable summary of changes


class DraftHistoryResponse(BaseModel):
    """Response with draft history."""
    current_index: int
    snapshots: List[HistorySnapshot]
    can_undo: bool
    can_redo: bool


# Enhanced Module Operations

class MoveModuleRequest(BaseModel):
    """Request to move module up or down."""
    direction: str = Field(..., pattern="^(up|down)$")


class AddModuleRequest(BaseModel):
    """Request to add a new module."""
    title_ru: str = Field(..., min_length=1, max_length=500)
    title_tj: str = Field(..., min_length=1, max_length=500)
    activity_key: str = Field(default="text")
    module_type: str = Field(default="text")
    estimated_minutes: int = Field(default=10, ge=1)
    position: int = Field(default=-1, description="-1 to append at end")

    @model_validator(mode="before")
    @classmethod
    def _normalize_activity_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return _normalize_module_identity(value)
        return value


class CloneDraftRequest(BaseModel):
    """Request to clone a draft."""
    title_suffix: str = Field(default=" (копия)", max_length=100)


class DraftStatistics(BaseModel):
    """Draft statistics response."""
    draft_id: int
    title: str
    current_step: str
    completed_steps_count: int
    total_steps: int
    progress_percent: int
    modules: Dict[str, Any]
    estimated_duration: Dict[str, Any]
    has_certificate: bool
    completion_threshold: int
    last_updated: Optional[str] = None
    created_at: Optional[str] = None


class ModuleGroupRequest(BaseModel):
    """Request to create a module group."""
    name_ru: str = Field(..., min_length=1, max_length=255)
    name_tj: str = Field(..., min_length=1, max_length=255)
    module_indices: List[int] = Field(..., min_length=1)


class ModuleGroupUpdateRequest(BaseModel):
    """Request to update a module group."""
    name_ru: Optional[str] = Field(None, max_length=255)
    name_tj: Optional[str] = Field(None, max_length=255)
    module_indices: Optional[List[int]] = None
    collapsed: Optional[bool] = None


class ModuleGroup(BaseModel):
    """Module group response."""
    id: str
    name_ru: str
    name_tj: str
    module_indices: List[int]
    collapsed: bool = False


class SetPrerequisitesRequest(BaseModel):
    """Request to set module prerequisites."""
    prerequisite_indices: List[int] = Field(default_factory=list)


class ModuleSearchResult(BaseModel):
    """Module search result."""
    index: int
    title_ru: str
    title_tj: Optional[str] = None
    activity_key: str = Field(default="text")
    module_type: str = Field(default="text")
    match_field: str

    @model_validator(mode="before")
    @classmethod
    def _normalize_activity_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return _normalize_module_identity(value)
        return value


class ModulePreview(BaseModel):
    """Module preview response."""
    index: int
    module: Dict[str, Any]
    content: Dict[str, Any]
    completion_rule: Dict[str, Any]
    has_content: bool
    prerequisites: List[int] = []


class BulkModuleUpdate(BaseModel):
    """Single module update in bulk operation."""
    index: int
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    estimated_minutes: Optional[int] = None
    module_type: Optional[str] = None
    activity_key: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_activity_fields(cls, value: Any) -> Any:
        if isinstance(value, dict) and (value.get("activity_key") is not None or value.get("module_type") is not None):
            return _normalize_module_identity(value)
        return value


class BulkModuleUpdateRequest(BaseModel):
    """Request for bulk module updates."""
    updates: List[BulkModuleUpdate]


class CopyModuleRequest(BaseModel):
    """Request to copy module to another draft."""
    target_draft_id: int
    module_index: int
