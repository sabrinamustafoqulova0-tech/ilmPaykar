"""
DateTime utilities - replacement for deprecated datetime.utcnow().
"""

from datetime import datetime, timezone, timedelta
from typing import Optional


def utc_now() -> datetime:
    """
    Get current UTC time as naive datetime.

    Replacement for deprecated datetime.utcnow().
    Returns naive datetime for SQLModel/database compatibility.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_now_aware() -> datetime:
    """
    Get current UTC time as timezone-aware datetime.

    Use when you need timezone information.
    """
    return datetime.now(timezone.utc)


def utc_today() -> datetime:
    """Get today's date at midnight UTC."""
    now = utc_now()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def days_from_now(days: int) -> datetime:
    """Get datetime N days from now."""
    return utc_now() + timedelta(days=days)


def is_expired(dt: Optional[datetime]) -> bool:
    """Check if datetime is in the past."""
    if dt is None:
        return False
    if dt.tzinfo is not None:
        dt = dt.replace(tzinfo=None)
    return dt < utc_now()


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Ensure datetime is timezone-aware (UTC)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_iso(dt: Optional[datetime]) -> Optional[str]:
    """Format datetime as ISO 8601 string."""
    if dt is None:
        return None
    return ensure_utc(dt).isoformat()


# Aliases for convenience
now = utc_now
today = utc_today
