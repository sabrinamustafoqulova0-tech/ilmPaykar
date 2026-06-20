"""
xAPI / Tin Can models - learning record store.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, TYPE_CHECKING
from sqlmodel import SQLModel, Field
from enum import Enum
import uuid

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.course import Course, CourseModule


class XAPIStatement(SQLModel, table=True):
    """xAPI Statement - learning activity record."""

    __tablename__ = "xapi_statements"

    id: Optional[int] = Field(default=None, primary_key=True)
    statement_id: str = Field(max_length=100, unique=True, default_factory=lambda: str(uuid.uuid4()))

    # Statement components (JSON)
    actor_json: str = Field(description="Actor who performed the activity")
    verb_json: str = Field(description="Action performed")
    object_json: str = Field(description="Activity or object")
    result_json: Optional[str] = Field(default=None, description="Outcome/result")
    context_json: Optional[str] = Field(default=None, description="Context information")
    attachments_json: Optional[str] = Field(default=None, description="Attachments")
    authority_json: Optional[str] = Field(default=None, description="Authority asserting the statement")

    # Timestamps
    timestamp: datetime = Field(index=True, description="When the activity occurred")
    stored: datetime = Field(default_factory=utc_now, index=True, description="When stored in LRS")

    # Version
    version: str = Field(default="1.0.3")

    # Voiding
    voided: bool = Field(default=False)
    voiding_statement_id: Optional[str] = Field(default=None, max_length=100)

    # Internal references (for efficient querying)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id")
    module_id: Optional[int] = Field(default=None, foreign_key="course_modules.id")

    # Raw statement
    raw_statement: Optional[str] = Field(default=None, description="Original raw JSON statement")


class XAPIState(SQLModel, table=True):
    """xAPI State - activity state storage."""

    __tablename__ = "xapi_states"

    id: Optional[int] = Field(default=None, primary_key=True)
    activity_id: str = Field(max_length=500, index=True)
    agent_json: str
    state_id: str = Field(max_length=255)
    registration: Optional[str] = Field(default=None, max_length=100)

    content_type: str = Field(default="application/json", max_length=100)
    content: Optional[str] = Field(default=None)
    etag: Optional[str] = Field(default=None, max_length=100)

    updated_at: datetime = Field(default_factory=utc_now)
    created_at: datetime = Field(default_factory=utc_now)


class XAPIActivityProfile(SQLModel, table=True):
    """xAPI Activity Profile - activity-level data."""

    __tablename__ = "xapi_activity_profiles"

    id: Optional[int] = Field(default=None, primary_key=True)
    activity_id: str = Field(max_length=500)
    profile_id: str = Field(max_length=255)

    content_type: str = Field(default="application/json", max_length=100)
    content: Optional[str] = Field(default=None)
    etag: Optional[str] = Field(default=None, max_length=100)

    updated_at: datetime = Field(default_factory=utc_now)
    created_at: datetime = Field(default_factory=utc_now)


class XAPIAgentProfile(SQLModel, table=True):
    """xAPI Agent Profile - agent-level data."""

    __tablename__ = "xapi_agent_profiles"

    id: Optional[int] = Field(default=None, primary_key=True)
    agent_json: str
    profile_id: str = Field(max_length=255)

    content_type: str = Field(default="application/json", max_length=100)
    content: Optional[str] = Field(default=None)
    etag: Optional[str] = Field(default=None, max_length=100)

    updated_at: datetime = Field(default_factory=utc_now)
    created_at: datetime = Field(default_factory=utc_now)


"""
Example xAPI Statement:

{
    "actor": {
        "objectType": "Agent",
        "name": "John Doe",
        "mbox": "mailto:john@example.com"
    },
    "verb": {
        "id": "http://adlnet.gov/expapi/verbs/completed",
        "display": {"en-US": "completed"}
    },
    "object": {
        "objectType": "Activity",
        "id": "https://example.com/courses/123",
        "definition": {
            "name": {"ru": "Введение в продажи"},
            "type": "http://adlnet.gov/expapi/activities/course"
        }
    },
    "result": {
        "score": {"scaled": 0.85, "raw": 85, "max": 100},
        "success": true,
        "completion": true,
        "duration": "PT30M"
    },
    "context": {
        "platform": "Paykar ILM",
        "language": "ru"
    }
}
"""
