"""
Role model - represents employee roles.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship

if TYPE_CHECKING:
    from app.models.user import User


class Role(SQLModel, table=True):
    """Role entity for RBAC."""

    __tablename__ = "roles"

    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(max_length=50, unique=True, index=True)
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)

    # System role type
    role_type: str = Field(
        default="employee",
        max_length=50,
        description="employee, sys_admin, ld_admin, hr_admin, store_admin, director"
    )

    # Permissions as JSON
    permissions: Optional[str] = Field(default=None, description="JSON array of permissions")

    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    users: list["User"] = Relationship(back_populates="role")

    def get_name(self, lang: str = "ru") -> str:
        """Get localized name."""
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


# System roles constants
class SystemRoles:
    SYS_ADMIN = "sys_admin"
    LD_ADMIN = "ld_admin"
    HR_ADMIN = "hr_admin"
    STORE_ADMIN = "store_admin"
    DIRECTOR = "director"
    LEARNER = "learner"
    CASHIER = "cashier"
    SELLER = "seller"
    SENIOR_SELLER = "senior_seller"


# Permissions constants
class Permissions:
    # System
    SYSTEM_ADMIN = "*"  # Full system access

    # Users
    USERS_VIEW = "users:view"
    USERS_MANAGE = "users:manage"
    USERS_IMPORT = "users:import"

    # Courses
    COURSES_VIEW = "courses:view"
    COURSES_CREATE = "courses:create"
    COURSES_EDIT = "courses:edit"
    COURSES_PUBLISH = "courses:publish"
    COURSES_DELETE = "courses:delete"
    MANAGE_COURSES = "courses:manage"

    # Reports
    VIEW_REPORTS = "reports:view"

    # Users management
    MANAGE_USERS = "users:manage"

    # Learning Paths
    PATHS_VIEW = "paths:view"
    PATHS_MANAGE = "paths:manage"

    # Enrollments
    ENROLLMENTS_VIEW = "enrollments:view"
    ENROLLMENTS_ASSIGN = "enrollments:assign"

    # Analytics
    ANALYTICS_VIEW = "analytics:view"
    ANALYTICS_EXPORT = "analytics:export"

    # News
    NEWS_VIEW = "news:view"
    NEWS_MANAGE = "news:manage"

    # Chat
    CHAT_MODERATE = "chat:moderate"

    # Gifts
    GIFTS_MANAGE = "gifts:manage"
    POINTS_ADJUST = "points:adjust"


# Default role permissions
ROLE_PERMISSIONS = {
    # Administrators
    SystemRoles.SYS_ADMIN: ["*"],  # Full access
    SystemRoles.LD_ADMIN: [
        Permissions.COURSES_VIEW, Permissions.COURSES_CREATE,
        Permissions.COURSES_EDIT, Permissions.COURSES_PUBLISH,
        Permissions.PATHS_VIEW, Permissions.PATHS_MANAGE,
        Permissions.ANALYTICS_VIEW, Permissions.ANALYTICS_EXPORT,
        Permissions.NEWS_MANAGE,
    ],
    SystemRoles.HR_ADMIN: [
        Permissions.USERS_VIEW, Permissions.USERS_MANAGE, Permissions.USERS_IMPORT,
        Permissions.PATHS_VIEW, Permissions.ENROLLMENTS_VIEW, Permissions.ENROLLMENTS_ASSIGN,
        Permissions.ANALYTICS_VIEW, Permissions.ANALYTICS_EXPORT,
    ],
    SystemRoles.STORE_ADMIN: [
        Permissions.USERS_VIEW,
        Permissions.ENROLLMENTS_VIEW, Permissions.ENROLLMENTS_ASSIGN,
        Permissions.ANALYTICS_VIEW,
    ],
    SystemRoles.DIRECTOR: [
        Permissions.ANALYTICS_VIEW, Permissions.ANALYTICS_EXPORT,
    ],

    # Regular employees (learners)
    SystemRoles.LEARNER: [
        Permissions.COURSES_VIEW,
        Permissions.NEWS_VIEW,
    ],
    # Job-specific roles (same permissions as learner)
    SystemRoles.CASHIER: [
        Permissions.COURSES_VIEW,
        Permissions.NEWS_VIEW,
    ],
    SystemRoles.SELLER: [
        Permissions.COURSES_VIEW,
        Permissions.NEWS_VIEW,
    ],
    SystemRoles.SENIOR_SELLER: [
        Permissions.COURSES_VIEW,
        Permissions.NEWS_VIEW,
    ],
}


def get_user_permissions(system_role: str) -> list:
    """Get permissions list for a system role."""
    return ROLE_PERMISSIONS.get(system_role, ROLE_PERMISSIONS.get(SystemRoles.LEARNER, []))
