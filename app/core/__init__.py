"""
Core package exports.

Keep package import lightweight so importing ``app.core.config`` does not
eagerly import database/security modules and their dependencies.
"""

from importlib import import_module

_EXPORTS = {
    "settings": ("app.core.config", "settings"),
    "get_session": ("app.core.database", "get_session"),
    "init_db": ("app.core.database", "init_db"),
    "close_db": ("app.core.database", "close_db"),
    "generate_otp": ("app.core.security", "generate_otp"),
    "verify_password": ("app.core.security", "verify_password"),
    "get_password_hash": ("app.core.security", "get_password_hash"),
    "create_access_token": ("app.core.security", "create_access_token"),
    "create_refresh_token": ("app.core.security", "create_refresh_token"),
    "get_current_user": ("app.core.security", "get_current_user"),
    "get_current_user_required": ("app.core.security", "get_current_user_required"),
    "require_roles": ("app.core.security", "require_roles"),
    "require_permission": ("app.core.security", "require_permission"),
    "require_permissions": ("app.core.security", "require_permissions"),
    "is_admin": ("app.core.security", "is_admin"),
    "is_system_admin": ("app.core.security", "is_system_admin"),
    "is_learning_admin": ("app.core.security", "is_learning_admin"),
    "is_hr_admin": ("app.core.security", "is_hr_admin"),
    "can_view_analytics": ("app.core.security", "can_view_analytics"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module_name, attr_name = _EXPORTS[name]
    value = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value
