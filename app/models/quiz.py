"""
Quiz, Survey, and Assignment models.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List
from enum import Enum
from sqlmodel import SQLModel, Field, Relationship
from sqlalchemy import Column, String
import json


class QuestionType(str, Enum):
    """Question types."""
    single_choice = "single_choice"      # Один правильный ответ
    multiple_choice = "multiple_choice"  # Несколько правильных ответов
    true_false = "true_false"            # Да/Нет
    text_input = "text_input"            # Короткий текст
    text_area = "text_area"              # Развернутый ответ
    matching = "matching"                # Сопоставление
    ordering = "ordering"                # Упорядочивание
    fill_blank = "fill_blank"            # Заполнить пропуск
    scale = "scale"                      # Шкала (1-5, 1-10)
    rating = "rating"                    # Оценка звездами


class QuizType(str, Enum):
    """Quiz types."""
    practice = "practice"        # Тренировочный (без оценки)
    graded = "graded"           # Оцениваемый
    survey = "survey"           # Опрос (анонимный или нет)


class AssignmentType(str, Enum):
    """Assignment types."""
    file_upload = "file_upload"     # Загрузка файла
    text_response = "text_response"  # Текстовый ответ
    link = "link"                    # Ссылка на работу
    mixed = "mixed"                  # Комбинированный


class AssignmentStatus(str, Enum):
    """Assignment submission status."""
    not_started = "not_started"
    in_progress = "in_progress"
    submitted = "submitted"
    returned = "returned"       # Возвращено на доработку
    graded = "graded"
    approved = "approved"


# ============ Question Bank ============

class QuestionCategory(SQLModel, table=True):
    """Question categories for organization."""
    __tablename__ = "question_categories"

    id: Optional[int] = Field(default=None, primary_key=True)
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    parent_id: Optional[int] = Field(default=None, foreign_key="question_categories.id")
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    questions: List["Question"] = Relationship(back_populates="category")


class Question(SQLModel, table=True):
    """Question bank - reusable questions."""
    __tablename__ = "questions"

    id: Optional[int] = Field(default=None, primary_key=True)
    category_id: Optional[int] = Field(default=None, foreign_key="question_categories.id", index=True)

    # Question content (bilingual)
    question_ru: str = Field(max_length=2000)
    question_tj: str = Field(max_length=2000)
    explanation_ru: Optional[str] = None  # Пояснение к правильному ответу
    explanation_tj: Optional[str] = None

    # Type and settings
    question_type: str = Field(sa_column=Column(String(50), nullable=False, server_default="single_choice"))
    points: int = Field(default=1)
    difficulty: int = Field(default=1)  # 1-5
    time_limit_seconds: Optional[int] = None  # Лимит на вопрос

    # Media
    image_url: Optional[str] = Field(default=None, max_length=500)
    audio_url: Optional[str] = Field(default=None, max_length=500)
    video_url: Optional[str] = Field(default=None, max_length=500)

    # Options stored as JSON
    # For single/multiple choice: [{"id": 1, "text_ru": "...", "text_tj": "...", "is_correct": true}]
    # For matching: {"left": [...], "right": [...], "pairs": [[0,1], [1,0]]}
    # For scale: {"min": 1, "max": 5, "labels": {"1": "Плохо", "5": "Отлично"}}
    options_json: Optional[str] = None

    # Correct answer(s) - depends on type
    # single_choice: "1"
    # multiple_choice: "1,3,4"
    # text_input: "correct answer" or JSON array of acceptable answers
    # fill_blank: JSON with blank positions and answers
    correct_answer: Optional[str] = Field(default=None, max_length=2000)

    # Metadata
    tags: Optional[str] = None  # Comma-separated tags
    is_active: bool = Field(default=True)
    usage_count: int = Field(default=0)

    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    category: Optional[QuestionCategory] = Relationship(back_populates="questions")

    @property
    def options(self) -> list:
        """Parse options JSON."""
        if self.options_json:
            return json.loads(self.options_json)
        return []

    @options.setter
    def options(self, value: list):
        """Set options as JSON."""
        self.options_json = json.dumps(value, ensure_ascii=False)


# ============ Quiz ============

class Quiz(SQLModel, table=True):
    """Quiz/Test definition."""
    __tablename__ = "quizzes"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Can be standalone or linked to course module
    course_module_id: Optional[int] = Field(default=None, foreign_key="course_modules.id", index=True)

    # Quiz info
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    instructions_ru: Optional[str] = None  # Инструкции перед началом
    instructions_tj: Optional[str] = None

    # Type and settings
    quiz_type: str = Field(sa_column=Column(String(30), nullable=False, server_default="graded"))

    # Time settings
    time_limit_minutes: Optional[int] = None  # Общий лимит времени
    time_per_question: Optional[int] = None   # Секунды на вопрос

    # Attempts
    max_attempts: int = Field(default=0)  # 0 = unlimited
    attempts_delay_hours: int = Field(default=0)  # Пауза между попытками

    # Scoring
    passing_score: int = Field(default=70)  # Процент для прохождения
    show_score: bool = Field(default=True)
    show_correct_answers: bool = Field(default=True)
    show_explanations: bool = Field(default=True)

    # Question settings
    questions_count: Optional[int] = None  # Сколько вопросов выбрать (если меньше общего)
    randomize_questions: bool = Field(default=True)
    randomize_answers: bool = Field(default=True)

    # Navigation
    allow_back_navigation: bool = Field(default=True)
    allow_skip: bool = Field(default=True)

    # Proctoring for strict quiz modes
    require_camera: bool = Field(default=False)
    require_fullscreen: bool = Field(default=False)
    block_copy_paste: bool = Field(default=False)

    # Status
    is_active: bool = Field(default=True)
    is_published: bool = Field(default=False)

    created_by: int = Field(foreign_key="users.id")
    published_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    questions: List["QuizQuestion"] = Relationship(back_populates="quiz")
    attempts: List["QuizAttempt"] = Relationship(back_populates="quiz")


class QuizQuestion(SQLModel, table=True):
    """Link between quiz and questions with ordering."""
    __tablename__ = "quiz_questions"

    id: Optional[int] = Field(default=None, primary_key=True)
    quiz_id: int = Field(foreign_key="quizzes.id", index=True)
    question_id: int = Field(foreign_key="questions.id", index=True)
    sort_order: int = Field(default=0)
    points_override: Optional[int] = None  # Override question points
    is_required: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    quiz: Quiz = Relationship(back_populates="questions")
    question: Question = Relationship()


class QuizAttempt(SQLModel, table=True):
    """User's quiz attempt."""
    __tablename__ = "quiz_attempts"

    id: Optional[int] = Field(default=None, primary_key=True)
    quiz_id: int = Field(foreign_key="quizzes.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    attempt_number: int = Field(default=1)

    # Status
    status: str = Field(default="in_progress")  # in_progress, completed, abandoned, timed_out

    # Timing
    started_at: datetime = Field(default_factory=utc_now)
    finished_at: Optional[datetime] = None
    time_spent_seconds: int = Field(default=0)

    # Results
    total_questions: int = Field(default=0)
    answered_questions: int = Field(default=0)
    correct_answers: int = Field(default=0)
    total_points: int = Field(default=0)
    earned_points: int = Field(default=0)
    score_percent: int = Field(default=0)
    passed: Optional[bool] = None

    # Question order for this attempt (JSON array of question IDs)
    question_order_json: Optional[str] = None
    current_question_index: int = Field(default=0)

    # Proctoring data
    proctoring_violations: int = Field(default=0)
    proctoring_data_json: Optional[str] = None

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    quiz: Quiz = Relationship(back_populates="attempts")
    answers: List["QuizAnswer"] = Relationship(back_populates="attempt")
    violations: List["ProctoringViolation"] = Relationship(back_populates="attempt")


class ProctoringViolationType(str, Enum):
    """Types of proctoring violations."""
    TAB_SWITCH = "tab_switch"           # Switched browser tab
    WINDOW_BLUR = "window_blur"         # Window lost focus
    FULLSCREEN_EXIT = "fullscreen_exit" # Exited fullscreen mode
    COPY_ATTEMPT = "copy_attempt"       # Tried to copy
    PASTE_ATTEMPT = "paste_attempt"     # Tried to paste
    RIGHT_CLICK = "right_click"         # Right-click context menu
    SCREENSHOT = "screenshot"           # Screenshot attempt detected
    FACE_NOT_DETECTED = "face_not_detected"  # Camera: no face
    MULTIPLE_FACES = "multiple_faces"   # Camera: multiple faces
    CAMERA_BLOCKED = "camera_blocked"   # Camera was blocked/covered
    SUSPICIOUS_MOVEMENT = "suspicious_movement"  # Unusual eye/head movement


class ProctoringViolation(SQLModel, table=True):
    """Individual proctoring violation record."""
    __tablename__ = "proctoring_violations"

    id: Optional[int] = Field(default=None, primary_key=True)
    attempt_id: int = Field(foreign_key="quiz_attempts.id", index=True)

    violation_type: str = Field(sa_column=Column(String(50), nullable=False))
    severity: int = Field(default=1)  # 1-3: 1=warning, 2=moderate, 3=severe
    details: Optional[str] = None     # Additional context
    screenshot_url: Optional[str] = None  # Captured screenshot if available

    # Client info
    client_timestamp: Optional[datetime] = None  # When it happened on client
    user_agent: Optional[str] = None

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    attempt: "QuizAttempt" = Relationship(back_populates="violations")


class QuizAnswer(SQLModel, table=True):
    """User's answer to a quiz question."""
    __tablename__ = "quiz_answers"

    id: Optional[int] = Field(default=None, primary_key=True)
    attempt_id: int = Field(foreign_key="quiz_attempts.id", index=True)
    question_id: int = Field(foreign_key="questions.id", index=True)

    # User's answer
    # single_choice: "2"
    # multiple_choice: "1,3"
    # text: "user answer"
    # matching: JSON with pairs
    user_answer: Optional[str] = Field(default=None, max_length=5000)

    # Grading
    is_correct: Optional[bool] = None
    points_earned: int = Field(default=0)

    # For manual grading (text answers)
    graded_by: Optional[int] = Field(default=None, foreign_key="users.id")
    grader_comment: Optional[str] = None
    graded_at: Optional[datetime] = None

    # Timing
    time_spent_seconds: int = Field(default=0)
    answered_at: Optional[datetime] = None

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    attempt: QuizAttempt = Relationship(back_populates="answers")


# ============ Survey ============

class Survey(SQLModel, table=True):
    """Survey (anonymous or named)."""
    __tablename__ = "surveys"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Can be standalone or linked to course
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id", index=True)

    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None

    # Settings
    is_anonymous: bool = Field(default=True)
    allow_multiple_submissions: bool = Field(default=False)
    show_results: bool = Field(default=False)  # Show aggregated results to users

    # Targeting
    target_role_id: Optional[int] = Field(default=None, foreign_key="roles.id")
    target_store_ids: Optional[str] = None  # Comma-separated

    # Schedule
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None

    is_active: bool = Field(default=True)
    is_published: bool = Field(default=False)

    created_by: int = Field(foreign_key="users.id")
    published_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    questions: List["SurveyQuestion"] = Relationship(back_populates="survey")


class SurveyQuestion(SQLModel, table=True):
    """Survey question (embedded, not from bank)."""
    __tablename__ = "survey_questions"

    id: Optional[int] = Field(default=None, primary_key=True)
    survey_id: int = Field(foreign_key="surveys.id", index=True)

    question_ru: str = Field(max_length=2000)
    question_tj: str = Field(max_length=2000)

    question_type: str = Field(sa_column=Column(String(50), nullable=False, server_default="single_choice"))
    is_required: bool = Field(default=True)
    sort_order: int = Field(default=0)

    # Options JSON
    options_json: Optional[str] = None

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    survey: Survey = Relationship(back_populates="questions")


class SurveyResponse(SQLModel, table=True):
    """Survey submission."""
    __tablename__ = "survey_responses"

    id: Optional[int] = Field(default=None, primary_key=True)
    survey_id: int = Field(foreign_key="surveys.id", index=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)  # Null if anonymous

    # All answers as JSON
    answers_json: str  # {"question_id": "answer", ...}

    submitted_at: datetime = Field(default_factory=utc_now)
    ip_address: Optional[str] = Field(default=None, max_length=45)
    user_agent: Optional[str] = Field(default=None, max_length=500)


# ============ Assignment ============

class Assignment(SQLModel, table=True):
    """Assignment/Homework definition."""
    __tablename__ = "assignments"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Can be standalone or linked to course module
    course_module_id: Optional[int] = Field(default=None, foreign_key="course_modules.id", index=True)

    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    instructions_ru: Optional[str] = None
    instructions_tj: Optional[str] = None

    assignment_type: str = Field(sa_column=Column(String(30), nullable=False, server_default="file_upload"))

    # Settings
    max_points: int = Field(default=100)
    passing_points: int = Field(default=60)

    # Files
    max_file_size_mb: int = Field(default=50)
    allowed_extensions: Optional[str] = None  # "pdf,doc,docx,zip"
    max_files: int = Field(default=5)

    # Submission
    allow_late_submission: bool = Field(default=False)
    late_penalty_percent: int = Field(default=0)  # Per day
    max_late_days: int = Field(default=0)

    # Resubmission
    allow_resubmission: bool = Field(default=True)
    max_submissions: int = Field(default=3)

    # Grading
    require_grading: bool = Field(default=True)  # Manual grading needed
    rubric_json: Optional[str] = None  # Grading rubric

    # Deadlines (can be set per enrollment)
    default_deadline_days: Optional[int] = None

    is_active: bool = Field(default=True)
    is_published: bool = Field(default=False)

    created_by: int = Field(foreign_key="users.id")
    published_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    submissions: List["AssignmentSubmission"] = Relationship(back_populates="assignment")


class AssignmentSubmission(SQLModel, table=True):
    """User's assignment submission."""
    __tablename__ = "assignment_submissions"

    id: Optional[int] = Field(default=None, primary_key=True)
    assignment_id: int = Field(foreign_key="assignments.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    submission_number: int = Field(default=1)

    status: str = Field(sa_column=Column(String(30), nullable=False, server_default="in_progress"))

    # Content
    text_response: Optional[str] = None
    link_url: Optional[str] = Field(default=None, max_length=1000)

    # Files (JSON array of file info)
    files_json: Optional[str] = None  # [{"name": "...", "url": "...", "size": 123}]

    # Submission time
    submitted_at: Optional[datetime] = None
    is_late: bool = Field(default=False)
    days_late: int = Field(default=0)

    # Grading
    points_earned: Optional[int] = None
    passed: Optional[bool] = None
    graded_by: Optional[int] = Field(default=None, foreign_key="users.id")
    grader_feedback: Optional[str] = None
    graded_at: Optional[datetime] = None

    # Rubric scores (if rubric used)
    rubric_scores_json: Optional[str] = None

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    assignment: Assignment = Relationship(back_populates="submissions")
