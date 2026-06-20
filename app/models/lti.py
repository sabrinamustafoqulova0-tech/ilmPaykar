"""
LTI (Learning Tools Interoperability) models.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.course import Course, CourseModule


class LTIPrivacyLevel(str, Enum):
    ANONYMOUS = "anonymous"
    NAME_ONLY = "name_only"
    EMAIL_ONLY = "email_only"
    PUBLIC = "public"


class LTIVersion(str, Enum):
    V1_1 = "1.1"
    V1_3 = "1.3"


class LTIToolStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    SUSPENDED = "suspended"


class LTILaunchStatus(str, Enum):
    INITIATED = "initiated"
    AUTHORIZED = "authorized"
    LAUNCHED = "launched"
    FAILED = "failed"


class LTITool(SQLModel, table=True):
    """External LTI tool configuration."""

    __tablename__ = "lti_tools"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name: str = Field(max_length=255)
    description: Optional[str] = Field(default=None)

    # URLs
    tool_url: str = Field(max_length=500)
    login_url: Optional[str] = Field(default=None, max_length=500)
    launch_url: Optional[str] = Field(default=None, max_length=500)
    deep_link_url: Optional[str] = Field(default=None, max_length=500)

    # Authentication (LTI 1.3)
    client_id: str = Field(max_length=255)
    deployment_id: str = Field(max_length=255)
    public_key: Optional[str] = Field(default=None)
    public_key_set_url: Optional[str] = Field(default=None, max_length=500)

    # Version
    lti_version: str = Field(default=LTIVersion.V1_3)

    # Display
    icon_url: Optional[str] = Field(default=None, max_length=500)
    custom_params_json: Optional[str] = Field(default=None)

    # Privacy
    privacy_level: str = Field(default=LTIPrivacyLevel.ANONYMOUS)
    send_name: bool = Field(default=False)
    send_email: bool = Field(default=False)

    # Services
    services_json: Optional[str] = Field(default=None, description="Supported LTI services")

    # Status
    status: str = Field(default=LTIToolStatus.ACTIVE)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    contexts: List["LTIContext"] = Relationship(back_populates="tool")


class LTIContext(SQLModel, table=True):
    """LTI context - links tool to course/module."""

    __tablename__ = "lti_contexts"

    id: Optional[int] = Field(default=None, primary_key=True)
    tool_id: int = Field(foreign_key="lti_tools.id")
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    course_module_id: Optional[int] = Field(default=None, foreign_key="course_modules.id")

    # LTI identifiers
    context_id: str = Field(max_length=255)
    resource_link_id: str = Field(max_length=255)
    resource_link_title: Optional[str] = Field(default=None, max_length=255)
    resource_link_description: Optional[str] = Field(default=None)

    # Custom parameters
    custom_params_json: Optional[str] = Field(default=None)

    # Grade passback
    lineitem_url: Optional[str] = Field(default=None, max_length=500)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    tool: Optional[LTITool] = Relationship(back_populates="contexts")
    launches: List["LTILaunch"] = Relationship(back_populates="context")
    grades: List["LTIGrade"] = Relationship(back_populates="context")


class LTILaunch(SQLModel, table=True):
    """LTI launch record."""

    __tablename__ = "lti_launches"

    id: Optional[int] = Field(default=None, primary_key=True)
    context_id: int = Field(foreign_key="lti_contexts.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Launch details
    message_type: str = Field(max_length=50, description="LtiResourceLinkRequest, etc.")
    lti_message_hint: Optional[str] = Field(default=None, max_length=255)
    target_link_uri: Optional[str] = Field(default=None, max_length=500)
    roles_json: Optional[str] = Field(default=None)

    # Security
    state: Optional[str] = Field(default=None, max_length=100)
    nonce: Optional[str] = Field(default=None, max_length=100)
    id_token: Optional[str] = Field(default=None)

    # Response
    response_json: Optional[str] = Field(default=None)

    # Status
    status: str = Field(default=LTILaunchStatus.INITIATED)
    error_message: Optional[str] = Field(default=None)

    # Timestamps
    launched_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)

    # Relationships
    context: Optional[LTIContext] = Relationship(back_populates="launches")


class LTIGrade(SQLModel, table=True):
    """LTI grade from external tool."""

    __tablename__ = "lti_grades"

    id: Optional[int] = Field(default=None, primary_key=True)
    context_id: int = Field(foreign_key="lti_contexts.id")
    user_id: int = Field(foreign_key="users.id")

    # Score
    score_given: Optional[float] = Field(default=None)
    score_maximum: Optional[float] = Field(default=None)
    activity_progress: Optional[str] = Field(default=None, max_length=20)
    grading_progress: Optional[str] = Field(default=None, max_length=20)
    comment: Optional[str] = Field(default=None)

    # Timestamp
    timestamp: datetime = Field(default_factory=utc_now)

    # Sync status
    synced: bool = Field(default=False)
    synced_at: Optional[datetime] = Field(default=None)
    sync_error: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    context: Optional[LTIContext] = Relationship(back_populates="grades")
