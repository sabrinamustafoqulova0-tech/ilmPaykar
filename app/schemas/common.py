"""
Common schemas used across the API.
"""

from pydantic import BaseModel
from typing import Generic, TypeVar, Optional, List

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Paginated list response."""
    items: List[T]
    total: int
    # Support both page-based and offset-based pagination
    page: Optional[int] = None
    page_size: Optional[int] = None
    pages: Optional[int] = None
    limit: Optional[int] = None
    offset: Optional[int] = None


class MessageResponse(BaseModel):
    """Simple message response."""
    success: bool
    message: str


class ErrorResponse(BaseModel):
    """Error response."""
    detail: str
    code: Optional[str] = None


class ServiceHealth(BaseModel):
    """Individual service health status."""
    status: str  # "healthy", "unhealthy", "degraded"
    latency_ms: Optional[float] = None
    error: Optional[str] = None


class HealthResponse(BaseModel):
    """Health check response."""
    status: str  # "healthy", "unhealthy", "degraded"
    version: str
    database: ServiceHealth
    redis: ServiceHealth
    timestamp: str
