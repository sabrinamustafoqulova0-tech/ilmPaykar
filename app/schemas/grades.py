"""
Schemas for gradebook and academic leaderboard endpoints.
"""

from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, model_validator


class GradebookEntryRead(BaseModel):
    id: int
    user_id: int
    course_id: Optional[int] = None
    course_module_id: Optional[int] = None
    source_type: str
    source_id: Optional[int] = None
    attempt_id: Optional[int] = None
    submission_id: Optional[int] = None
    earned_points: int
    max_points: int
    score_percent: int
    weight: float
    passed: Optional[bool] = None
    is_final: bool
    graded_by: Optional[int] = None
    graded_at: datetime
    metadata: Optional[dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class UserGradebookResponse(BaseModel):
    user_id: int
    average_score: Optional[float] = None
    courses_with_grade: int = 0
    graded_items_count: int = 0
    final_entries_count: int = 0
    entries: list[GradebookEntryRead]


class UserGradeSummaryRead(BaseModel):
    user_id: int
    average_score: Optional[float] = None
    courses_with_grade: int = 0
    graded_items_count: int = 0
    final_entries_count: int = 0


class ManualGradeCreate(BaseModel):
    user_id: int = Field(gt=0)
    course_id: Optional[int] = Field(default=None, gt=0)
    course_module_id: Optional[int] = Field(default=None, gt=0)
    score_percent: int = Field(ge=0, le=100)
    passed: Optional[bool] = None
    weight: float = Field(default=1.0, gt=0)
    source_id: Optional[int] = Field(default=None, gt=0)
    metadata: Optional[dict[str, Any]] = None

    @model_validator(mode="after")
    def validate_scope(self) -> "ManualGradeCreate":
        if self.course_id is None and self.course_module_id is None:
            raise ValueError("Either course_id or course_module_id is required")
        return self


class ManualGradeUpdate(BaseModel):
    course_id: Optional[int] = Field(default=None, gt=0)
    course_module_id: Optional[int] = Field(default=None, gt=0)
    score_percent: int = Field(ge=0, le=100)
    passed: Optional[bool] = None
    weight: float = Field(default=1.0, gt=0)
    source_id: Optional[int] = Field(default=None, gt=0)
    metadata: Optional[dict[str, Any]] = None

    @model_validator(mode="after")
    def validate_scope(self) -> "ManualGradeUpdate":
        if self.course_id is None and self.course_module_id is None:
            raise ValueError("Either course_id or course_module_id is required")
        return self


class DailyGradeCreate(BaseModel):
    user_id: int = Field(gt=0)
    course_id: int = Field(gt=0)
    grade_value: int = Field(ge=1, le=5)
    grade_date: date
    note: Optional[str] = None


class DailyGradeRead(BaseModel):
    id: int
    user_id: int
    course_id: int
    course_title_ru: Optional[str] = None
    course_title_tj: Optional[str] = None
    grade_value: int
    grade_date: date
    note: Optional[str] = None
    graded_by: int
    graded_by_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    history: list["DailyGradeHistoryRead"] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class DailyGradeHistoryRead(BaseModel):
    id: int
    daily_grade_entry_id: int
    action: str
    previous_grade_value: Optional[int] = None
    new_grade_value: int
    previous_note: Optional[str] = None
    new_note: Optional[str] = None
    changed_by: int
    changed_by_name: Optional[str] = None
    changed_at: datetime

    model_config = {"from_attributes": True}


class DailyActivityEventRead(BaseModel):
    event_type: str
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    happened_at: datetime
    course_id: int
    course_module_id: Optional[int] = None


class DailyActiveCourseRead(BaseModel):
    course_id: int
    course_title_ru: str
    course_title_tj: str
    status: str
    progress_percent: int
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    last_accessed_at: Optional[datetime] = None
    activity_count: int = 0
    events: list[DailyActivityEventRead] = Field(default_factory=list)


class DailyReportDateOptionRead(BaseModel):
    date: date
    has_course_activity: bool = False
    has_daily_grades: bool = False
    activity_count: int = 0
    grade_count: int = 0


class UserDailyGradesResponse(BaseModel):
    user_id: int
    date: date
    had_course_activity: bool = False
    daily_grades: list[DailyGradeRead] = Field(default_factory=list)
    active_courses: list[DailyActiveCourseRead] = Field(default_factory=list)
    available_dates: list[DailyReportDateOptionRead] = Field(default_factory=list)


class UserCourseGradeRead(BaseModel):
    course_id: int
    course_title_ru: str
    course_title_tj: str
    course_cover_url: Optional[str] = None
    status: str
    progress_percent: int
    completed_modules: int
    total_modules: int
    score: Optional[int] = None
    passed: Optional[bool] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    graded_items_count: int = 0
    last_graded_at: Optional[datetime] = None


class CourseGradeParticipantRead(BaseModel):
    progress_id: int
    user_id: int
    user_name: str
    avatar_url: Optional[str] = None
    store_id: Optional[int] = None
    store_name: Optional[str] = None
    status: str
    progress_percent: int
    score: Optional[int] = None
    passed: Optional[bool] = None
    graded_items_count: int = 0
    last_graded_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    last_accessed_at: Optional[datetime] = None


class AcademicLeaderboardEntry(BaseModel):
    rank: int
    user_id: int
    user_name: str
    store_id: Optional[int] = None
    store_name: Optional[str] = None
    average_score: float
    completed_courses: int
    graded_items_count: int = 0
    last_graded_at: Optional[datetime] = None


class AcademicLeaderboardResponse(BaseModel):
    period: str
    scope: str
    scope_id: Optional[int] = None
    entries: list[AcademicLeaderboardEntry]
    computed_at: datetime


DailyGradeRead.model_rebuild()
