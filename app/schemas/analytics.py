"""
Analytics and reporting schemas.
"""

from datetime import datetime, date
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

from app.models.analytics import ReportType, ReportFormat, ReportStatus


# ============ Dashboard ============

class DashboardStats(BaseModel):
    """Main dashboard statistics."""
    # Users
    total_users: int
    active_users_today: int
    active_users_week: int
    active_users_month: int
    new_users_week: int

    # Learning
    total_courses: int
    published_courses: int
    total_learning_paths: int
    active_enrollments: int

    # Progress
    courses_completed_today: int
    courses_completed_week: int
    avg_completion_rate: float

    # Quizzes
    quiz_attempts_today: int
    quiz_pass_rate: float

    # Time
    total_learning_hours_week: float


class TrendData(BaseModel):
    """Time series trend data."""
    labels: List[str]  # Date labels
    values: List[int]  # Values


class DashboardTrends(BaseModel):
    """Dashboard trend charts."""
    course_completions: TrendData
    active_users: TrendData
    quiz_attempts: TrendData
    learning_time: TrendData


class StoreStats(BaseModel):
    """Per-store statistics."""
    store_id: int
    store_name: str
    total_users: int
    active_users: int
    courses_completed: int
    avg_progress: float
    avg_score: float
    overdue_count: int


class LeaderboardEntry(BaseModel):
    """Leaderboard entry."""
    user_id: int
    user_name: str
    store_name: Optional[str]
    courses_completed: int
    avg_score: float
    total_time_hours: float
    rank: int


# ============ Reports ============

class ReportRequestCreate(BaseModel):
    """Request report generation."""
    report_type: ReportType
    report_format: ReportFormat = ReportFormat.xlsx
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    store_id: Optional[int] = None
    role_id: Optional[int] = None
    course_id: Optional[int] = None
    learning_path_id: Optional[int] = None
    filters: Optional[Dict[str, Any]] = None


class ReportRequestRead(BaseModel):
    """Report request response."""
    id: int
    report_type: ReportType
    report_format: ReportFormat
    status: ReportStatus
    date_from: Optional[date]
    date_to: Optional[date]
    store_id: Optional[int]
    role_id: Optional[int]
    course_id: Optional[int]
    learning_path_id: Optional[int]
    file_url: Optional[str]
    file_name: Optional[str]
    file_size: Optional[int]
    row_count: Optional[int]
    error_message: Optional[str]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime

    model_config = {"from_attributes": True}


# ============ Activity ============

class ActivityLog(BaseModel):
    """Activity log entry."""
    activity_type: str
    activity_time: datetime
    course_id: Optional[int]
    course_title: Optional[str]
    module_id: Optional[int]
    module_title: Optional[str]
    details: Optional[Dict[str, Any]]
    duration_seconds: Optional[int]


class UserActivitySummary(BaseModel):
    """User activity summary."""
    user_id: int
    user_name: str
    last_active: Optional[datetime]
    total_time_hours: float
    courses_started: int
    courses_completed: int
    quizzes_taken: int
    avg_quiz_score: float
    recent_activity: List[ActivityLog]


# ============ Course Analytics ============

class CourseAnalytics(BaseModel):
    """Course analytics."""
    course_id: int
    course_title: str
    total_enrollments: int
    started_count: int
    completed_count: int
    completion_rate: float
    avg_score: float
    avg_time_hours: float
    drop_off_module: Optional[str]  # Where most users stop


class ModuleAnalytics(BaseModel):
    """Module analytics."""
    module_id: int
    module_title: str
    module_type: str
    started_count: int
    completed_count: int
    completion_rate: float
    avg_score: Optional[float]
    avg_time_minutes: float


# ============ Learning Path Analytics ============

class LearningPathAnalytics(BaseModel):
    """Learning path analytics."""
    learning_path_id: int
    title: str
    total_enrollments: int
    active_enrollments: int
    completed_count: int
    completion_rate: float
    avg_days_to_complete: float
    overdue_count: int
    course_stats: List[Dict[str, Any]]

# ============ Export Data ============

class ExportUserProgress(BaseModel):
    """User progress export row."""
    user_id: int
    employee_number: str
    full_name: str
    phone: str
    store_name: str
    role_name: str
    course_title: str
    status: str
    progress_percent: int
    score: Optional[int]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
