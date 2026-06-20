"""
Gradebook models - academic grades and aggregated learning results.
"""

from datetime import date, datetime
from enum import Enum
from typing import Optional

from sqlalchemy import Column, Date, String, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.utils.datetime_utils import utc_now


class GradeSourceType(str, Enum):
    """Supported academic grade sources."""

    QUIZ = "quiz"
    ASSIGNMENT = "assignment"
    SCORM = "scorm"
    H5P = "h5p"
    MANUAL = "manual"


class GradebookEntry(SQLModel, table=True):
    """Normalized gradebook entry for a learner and a graded source."""

    __tablename__ = "gradebook_entries"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id", index=True)
    course_module_id: Optional[int] = Field(default=None, foreign_key="course_modules.id", index=True)

    source_type: str = Field(sa_column=Column(String(30), nullable=False, index=True))
    source_id: Optional[int] = Field(default=None, index=True)

    attempt_id: Optional[int] = Field(default=None, foreign_key="quiz_attempts.id", index=True)
    submission_id: Optional[int] = Field(default=None, foreign_key="assignment_submissions.id", index=True)

    earned_points: int = Field(default=0)
    max_points: int = Field(default=0)
    score_percent: int = Field(default=0)
    weight: float = Field(default=1.0)
    passed: Optional[bool] = Field(default=None)
    is_final: bool = Field(default=True, index=True)

    graded_by: Optional[int] = Field(default=None, foreign_key="users.id")
    graded_at: datetime = Field(default_factory=utc_now, index=True)
    metadata_json: Optional[str] = None

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DailyGradeEntry(SQLModel, table=True):
    """Daily 1-5 grade assigned to a learner within a course."""

    __tablename__ = "daily_grade_entries"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "course_id",
            "grade_date",
            name="uq_daily_grade_entries_user_course_date",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    course_id: int = Field(foreign_key="courses.id", index=True)
    grade_value: int = Field(default=1, ge=1, le=5)
    grade_date: date = Field(sa_column=Column(Date, nullable=False, index=True))
    note: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))

    graded_by: int = Field(foreign_key="users.id")

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DailyGradeEntryHistory(SQLModel, table=True):
    """Immutable audit trail for daily grade changes."""

    __tablename__ = "daily_grade_entry_history"

    id: Optional[int] = Field(default=None, primary_key=True)
    daily_grade_entry_id: int = Field(foreign_key="daily_grade_entries.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    course_id: int = Field(foreign_key="courses.id", index=True)
    grade_date: date = Field(sa_column=Column(Date, nullable=False, index=True))

    action: str = Field(sa_column=Column(String(20), nullable=False, index=True))
    previous_grade_value: Optional[int] = Field(default=None, ge=1, le=5)
    new_grade_value: int = Field(ge=1, le=5)
    previous_note: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    new_note: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))

    changed_by: int = Field(foreign_key="users.id")
    changed_at: datetime = Field(default_factory=utc_now, index=True)
