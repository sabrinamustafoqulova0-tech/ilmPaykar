"""
Common dependencies for API endpoints.

Re-exports from security and database modules for convenience.
"""

from app.core.database import get_session as get_db
from app.core.security import (
    get_current_user,
    get_current_user_required,
    require_roles as require_role,
    require_roles,
    require_permission,
    require_permissions,
    is_admin,
    is_system_admin,
    is_learning_admin,
    is_hr_admin,
)

__all__ = [
    "get_db",
    "get_current_user",
    "get_current_user_required",
    "require_role",
    "require_roles",
    "require_permission",
    "require_permissions",
    "is_admin",
    "is_system_admin",
    "is_learning_admin",
    "is_hr_admin",
]
