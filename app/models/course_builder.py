"""
Course Builder models - wizard state and draft management.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional
from sqlmodel import SQLModel, Field
from enum import Enum


class WizardStep(str, Enum):
    """Course builder wizard steps."""
    BASIC_INFO = "basic_info"       # Step 1: Title, description, cover
    STRUCTURE = "structure"          # Step 2: Add/reorder modules
    CONTENT = "content"              # Step 3: Configure module content
    COMPLETION = "completion"        # Step 4: Completion rules
    TARGETING = "targeting"          # Step 5: Target audience (roles/stores)
    ASSIGNMENT = "assignment"        # Step 6: Assignment rules & deadlines
    PREVIEW = "preview"              # Step 7: Preview & publish


class CourseDraft(SQLModel, table=True):
    """
    Course draft - stores wizard state for course creation/editing.
    Allows saving progress and resuming later.
    """

    __tablename__ = "course_drafts"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Link to course (null if new course)
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id", index=True)

    # Current wizard step
    current_step: WizardStep = Field(default=WizardStep.BASIC_INFO)

    # Step completion status (JSON)
    completed_steps: Optional[str] = Field(default=None, description="JSON array of completed steps")

    # Draft data for each step (JSON)
    basic_info_data: Optional[str] = Field(default=None)
    structure_data: Optional[str] = Field(default=None)
    content_data: Optional[str] = Field(default=None)
    completion_data: Optional[str] = Field(default=None)
    targeting_data: Optional[str] = Field(default=None)
    assignment_data: Optional[str] = Field(default=None)

    # Validation errors (JSON)
    validation_errors: Optional[str] = Field(default=None)

    # History for undo/redo (JSON array of snapshots)
    history_json: Optional[str] = Field(default=None, description="JSON array of draft snapshots")
    history_index: int = Field(default=-1, description="Current position in history")

    # Auto-save timestamp
    last_auto_save: Optional[datetime] = Field(default=None)

    # Owner
    created_by: int = Field(foreign_key="users.id", index=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ModuleTemplate(SQLModel, table=True):
    """
    Predefined module templates for quick course building.
    """

    __tablename__ = "module_templates"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)

    # Template type
    module_type: str = Field(max_length=50)

    # Default configuration (JSON)
    default_config: Optional[str] = Field(default=None)

    # Default completion settings
    default_completion_type: str = Field(default="auto")
    default_pass_score: Optional[int] = Field(default=None)
    default_min_watch_percent: Optional[int] = Field(default=None)

    # Categorization
    category: Optional[str] = Field(default=None, max_length=100)
    icon: Optional[str] = Field(default=None, max_length=100)

    # Status
    is_active: bool = Field(default=True)
    sort_order: int = Field(default=0)

    created_at: datetime = Field(default_factory=utc_now)
