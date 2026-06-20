"""
Quiz, Survey, and Assignment schemas.
"""

from datetime import datetime
from typing import Optional, List, Any, Dict
from pydantic import BaseModel, Field

from app.models.quiz import QuestionType, QuizType, AssignmentType, AssignmentStatus


# ============ Question Bank ============

class QuestionCategoryCreate(BaseModel):
    """Create question category."""
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    parent_id: Optional[int] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None


class QuestionCategoryRead(BaseModel):
    """Question category response."""
    id: int
    name_ru: str
    name_tj: str
    parent_id: Optional[int]
    description_ru: Optional[str]
    description_tj: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class QuestionOptionCreate(BaseModel):
    """Question option."""
    text_ru: str
    text_tj: str
    is_correct: bool = False
    image_url: Optional[str] = None


class QuestionCreate(BaseModel):
    """Create question."""
    category_id: Optional[int] = None
    question_ru: str = Field(max_length=2000)
    question_tj: str = Field(max_length=2000)
    explanation_ru: Optional[str] = None
    explanation_tj: Optional[str] = None
    question_type: QuestionType = QuestionType.single_choice
    points: int = 1
    difficulty: int = Field(default=1, ge=1, le=5)
    time_limit_seconds: Optional[int] = None
    image_url: Optional[str] = None
    audio_url: Optional[str] = None
    video_url: Optional[str] = None
    options: Optional[List[QuestionOptionCreate]] = None
    correct_answer: Optional[str] = None
    tags: Optional[str] = None


class QuestionUpdate(BaseModel):
    """Update question."""
    category_id: Optional[int] = None
    question_ru: Optional[str] = None
    question_tj: Optional[str] = None
    explanation_ru: Optional[str] = None
    explanation_tj: Optional[str] = None
    question_type: Optional[QuestionType] = None
    points: Optional[int] = None
    difficulty: Optional[int] = None
    time_limit_seconds: Optional[int] = None
    image_url: Optional[str] = None
    audio_url: Optional[str] = None
    video_url: Optional[str] = None
    options: Optional[List[QuestionOptionCreate]] = None
    correct_answer: Optional[str] = None
    tags: Optional[str] = None
    is_active: Optional[bool] = None


class QuestionRead(BaseModel):
    """Question response."""
    id: int
    category_id: Optional[int]
    question_ru: str
    question_tj: str
    explanation_ru: Optional[str]
    explanation_tj: Optional[str]
    question_type: QuestionType
    points: int
    difficulty: int
    time_limit_seconds: Optional[int]
    image_url: Optional[str]
    audio_url: Optional[str]
    video_url: Optional[str]
    options: List[Dict[str, Any]] = []
    correct_answer: Optional[str]
    tags: Optional[str]
    is_active: bool
    usage_count: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class QuestionReadLearner(BaseModel):
    """Question for learner (no correct answers)."""
    id: int
    question_ru: str
    question_tj: str
    question_type: QuestionType
    points: int
    time_limit_seconds: Optional[int]
    image_url: Optional[str]
    audio_url: Optional[str]
    video_url: Optional[str]
    options: List[Dict[str, Any]] = []  # Without is_correct

    model_config = {"from_attributes": True}


# ============ Quiz ============

class QuizQuestionAdd(BaseModel):
    """Add question to quiz."""
    question_id: int
    points_override: Optional[int] = None
    is_required: bool = True


class QuizCreate(BaseModel):
    """Create quiz."""
    course_module_id: Optional[int] = None
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    instructions_ru: Optional[str] = None
    instructions_tj: Optional[str] = None
    quiz_type: QuizType = QuizType.graded
    time_limit_minutes: Optional[int] = None
    time_per_question: Optional[int] = None
    max_attempts: int = 3
    attempts_delay_hours: int = 0
    passing_score: int = 70
    show_score: bool = True
    show_correct_answers: bool = True
    show_explanations: bool = True
    questions_count: Optional[int] = None
    randomize_questions: bool = True
    randomize_answers: bool = True
    allow_back_navigation: bool = True
    allow_skip: bool = True
    require_camera: bool = False
    require_fullscreen: bool = False
    block_copy_paste: bool = False
    question_ids: Optional[List[int]] = None  # Optional: add questions on create


class QuizUpdate(BaseModel):
    """Update quiz."""
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    instructions_ru: Optional[str] = None
    instructions_tj: Optional[str] = None
    quiz_type: Optional[QuizType] = None
    time_limit_minutes: Optional[int] = None
    time_per_question: Optional[int] = None
    max_attempts: Optional[int] = None
    attempts_delay_hours: Optional[int] = None
    passing_score: Optional[int] = None
    show_score: Optional[bool] = None
    show_correct_answers: Optional[bool] = None
    show_explanations: Optional[bool] = None
    questions_count: Optional[int] = None
    randomize_questions: Optional[bool] = None
    randomize_answers: Optional[bool] = None
    allow_back_navigation: Optional[bool] = None
    allow_skip: Optional[bool] = None
    require_camera: Optional[bool] = None
    require_fullscreen: Optional[bool] = None
    block_copy_paste: Optional[bool] = None
    is_active: Optional[bool] = None


class QuizRead(BaseModel):
    """Quiz response."""
    id: int
    course_module_id: Optional[int]
    title_ru: str
    title_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    instructions_ru: Optional[str]
    instructions_tj: Optional[str]
    quiz_type: QuizType
    time_limit_minutes: Optional[int]
    time_per_question: Optional[int]
    max_attempts: int
    attempts_delay_hours: int
    passing_score: int
    show_score: bool
    show_correct_answers: bool
    show_explanations: bool
    questions_count: Optional[int]
    randomize_questions: bool
    randomize_answers: bool
    allow_back_navigation: bool
    allow_skip: bool
    require_camera: bool
    require_fullscreen: bool
    block_copy_paste: bool
    is_active: bool
    is_published: bool
    total_questions: int = 0
    total_points: int = 0
    created_at: datetime
    updated_at: datetime
    published_at: Optional[datetime]

    model_config = {"from_attributes": True}


# ============ Quiz Attempt ============

class QuizStartResponse(BaseModel):
    """Response when starting a quiz."""
    attempt_id: int
    quiz_id: int
    attempt_number: int
    total_questions: int
    total_points: int
    time_limit_minutes: Optional[int]
    started_at: datetime
    questions: List[QuestionReadLearner]  # Questions without correct answers


class AnswerSubmit(BaseModel):
    """Submit answer to a question."""
    question_id: int
    answer: str  # User's answer
    time_spent_seconds: int = 0


class QuizProgress(BaseModel):
    """Current quiz progress."""
    attempt_id: int
    current_question_index: int
    total_questions: int
    answered_questions: int
    time_spent_seconds: int
    time_remaining_seconds: Optional[int]


class QuizResult(BaseModel):
    """Quiz result after completion."""
    attempt_id: int
    quiz_id: int
    total_questions: int
    answered_questions: int
    correct_answers: int
    total_points: int
    earned_points: int
    score_percent: int
    passed: bool
    time_spent_seconds: int
    started_at: datetime
    finished_at: datetime
    show_correct_answers: bool
    answers: Optional[List[Dict[str, Any]]] = None  # Detailed answers if allowed


class QuizAttemptRead(BaseModel):
    """Quiz attempt summary."""
    id: int
    quiz_id: int
    attempt_number: int
    status: str
    total_questions: int
    answered_questions: int
    correct_answers: int
    total_points: int
    earned_points: int
    score_percent: int
    passed: Optional[bool]
    time_spent_seconds: int
    started_at: datetime
    finished_at: Optional[datetime]

    model_config = {"from_attributes": True}


# ============ Survey ============

class SurveyQuestionCreate(BaseModel):
    """Survey question."""
    question_ru: str = Field(max_length=2000)
    question_tj: str = Field(max_length=2000)
    question_type: QuestionType = QuestionType.single_choice
    is_required: bool = True
    options: Optional[List[Dict[str, Any]]] = None


class SurveyCreate(BaseModel):
    """Create survey."""
    course_id: Optional[int] = None
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    is_anonymous: bool = True
    allow_multiple_submissions: bool = False
    show_results: bool = False
    target_role_id: Optional[int] = None
    target_store_ids: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    questions: Optional[List[SurveyQuestionCreate]] = None


class SurveyUpdate(BaseModel):
    """Update survey."""
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    is_anonymous: Optional[bool] = None
    allow_multiple_submissions: Optional[bool] = None
    show_results: Optional[bool] = None
    target_role_id: Optional[int] = None
    target_store_ids: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    is_active: Optional[bool] = None


class SurveyQuestionRead(BaseModel):
    """Survey question response."""
    id: int
    question_ru: str
    question_tj: str
    question_type: QuestionType
    is_required: bool
    sort_order: int
    options: List[Dict[str, Any]] = []

    model_config = {"from_attributes": True}


class SurveyRead(BaseModel):
    """Survey response."""
    id: int
    course_id: Optional[int]
    title_ru: str
    title_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    is_anonymous: bool
    allow_multiple_submissions: bool
    show_results: bool
    target_role_id: Optional[int]
    target_store_ids: Optional[str]
    start_date: Optional[datetime]
    end_date: Optional[datetime]
    is_active: bool
    is_published: bool
    questions_count: int = 0
    responses_count: int = 0
    created_at: datetime
    published_at: Optional[datetime]

    model_config = {"from_attributes": True}


class SurveySubmit(BaseModel):
    """Submit survey response."""
    answers: Dict[str, Any]  # {question_id: answer}


class SurveyResultSummary(BaseModel):
    """Aggregated survey results."""
    survey_id: int
    total_responses: int
    questions: List[Dict[str, Any]]  # Question with aggregated answers


# ============ Assignment ============

class AssignmentCreate(BaseModel):
    """Create assignment."""
    course_module_id: Optional[int] = None
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    instructions_ru: Optional[str] = None
    instructions_tj: Optional[str] = None
    assignment_type: AssignmentType = AssignmentType.file_upload
    max_points: int = 100
    passing_points: int = 60
    max_file_size_mb: int = 50
    allowed_extensions: Optional[str] = None
    max_files: int = 5
    allow_late_submission: bool = False
    late_penalty_percent: int = 0
    max_late_days: int = 0
    allow_resubmission: bool = True
    max_submissions: int = 3
    require_grading: bool = True
    rubric_json: Optional[str] = None
    default_deadline_days: Optional[int] = None


class AssignmentUpdate(BaseModel):
    """Update assignment."""
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    instructions_ru: Optional[str] = None
    instructions_tj: Optional[str] = None
    assignment_type: Optional[AssignmentType] = None
    max_points: Optional[int] = None
    passing_points: Optional[int] = None
    max_file_size_mb: Optional[int] = None
    allowed_extensions: Optional[str] = None
    max_files: Optional[int] = None
    allow_late_submission: Optional[bool] = None
    late_penalty_percent: Optional[int] = None
    max_late_days: Optional[int] = None
    allow_resubmission: Optional[bool] = None
    max_submissions: Optional[int] = None
    require_grading: Optional[bool] = None
    rubric_json: Optional[str] = None
    default_deadline_days: Optional[int] = None
    is_active: Optional[bool] = None


class AssignmentRead(BaseModel):
    """Assignment response."""
    id: int
    course_module_id: Optional[int]
    title_ru: str
    title_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    instructions_ru: Optional[str]
    instructions_tj: Optional[str]
    assignment_type: AssignmentType
    max_points: int
    passing_points: int
    max_file_size_mb: int
    allowed_extensions: Optional[str]
    max_files: int
    allow_late_submission: bool
    late_penalty_percent: int
    max_late_days: int
    allow_resubmission: bool
    max_submissions: int
    require_grading: bool
    rubric: Optional[Dict[str, Any]] = None
    default_deadline_days: Optional[int]
    is_active: bool
    is_published: bool
    submissions_count: int = 0
    pending_grading_count: int = 0
    created_at: datetime
    published_at: Optional[datetime]

    model_config = {"from_attributes": True}


class FileInfo(BaseModel):
    """File info in submission."""
    name: str
    url: str
    size: int
    uploaded_at: datetime


class AssignmentSubmitCreate(BaseModel):
    """Create/update assignment submission."""
    text_response: Optional[str] = None
    link_url: Optional[str] = None
    files: Optional[List[FileInfo]] = None
    submit: bool = False  # True to submit, False to save draft


class AssignmentGrade(BaseModel):
    """Grade assignment."""
    points_earned: int
    feedback: Optional[str] = None
    rubric_scores: Optional[Dict[str, int]] = None
    return_for_revision: bool = False  # True to return for revision


class AssignmentSubmissionRead(BaseModel):
    """Assignment submission response."""
    id: int
    assignment_id: int
    user_id: int
    submission_number: int
    status: AssignmentStatus
    text_response: Optional[str]
    link_url: Optional[str]
    files: List[FileInfo] = []
    submitted_at: Optional[datetime]
    is_late: bool
    days_late: int
    points_earned: Optional[int]
    passed: Optional[bool]
    grader_feedback: Optional[str]
    graded_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ============ Proctoring ============

class ProctoringViolationCreate(BaseModel):
    """Create proctoring violation event."""
    violation_type: str  # tab_switch, fullscreen_exit, copy_attempt, etc.
    severity: int = Field(default=1, ge=1, le=3)
    details: Optional[str] = None
    client_timestamp: Optional[datetime] = None
    user_agent: Optional[str] = None


class ProctoringViolationRead(BaseModel):
    """Proctoring violation response."""
    id: int
    attempt_id: int
    violation_type: str
    severity: int
    details: Optional[str]
    client_timestamp: Optional[datetime]
    created_at: datetime

    model_config = {"from_attributes": True}


class ProctoringStatus(BaseModel):
    """Current proctoring status for an attempt."""
    attempt_id: int
    require_camera: bool
    require_fullscreen: bool
    block_copy_paste: bool
    total_violations: int
    violations_by_type: Dict[str, int]
    is_flagged: bool  # True if violations exceed threshold
    max_violations_allowed: int


class ProctoringHeartbeat(BaseModel):
    """Heartbeat from client to confirm proctoring state."""
    is_fullscreen: bool
    camera_active: bool
    face_detected: bool
    faces_count: int = 1
    client_timestamp: datetime


class ProctoringReport(BaseModel):
    """Proctoring report for an attempt."""
    attempt_id: int
    user_id: int
    user_name: str
    quiz_title: str
    started_at: datetime
    finished_at: Optional[datetime]
    total_violations: int
    is_flagged: bool
    violations: List[ProctoringViolationRead]
    summary: Dict[str, int]  # violation_type -> count
