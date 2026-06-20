"""
API Schemas (Pydantic models).
"""

from app.schemas.auth import (
    RequestOTPRequest,
    VerifyOTPRequest,
    RefreshTokenRequest,
    TokenResponse,
    AuthResponse,
    UserInfo,
    MessageResponse as AuthMessageResponse,
)
from app.schemas.user import (
    UserBase,
    UserRead,
    UserReadWithRelations,
    UserUpdate,
    UserProfileRead,
    UserProfileUpdate,
    MeResponse,
)
from app.schemas.store import (
    StoreBase,
    StoreCreate,
    StoreUpdate,
    StoreRead,
    StoreListItem,
)
from app.schemas.role import (
    RoleBase,
    RoleCreate,
    RoleUpdate,
    RoleRead,
    RoleListItem,
)
from app.schemas.common import (
    PaginatedResponse,
    MessageResponse,
    ErrorResponse,
    HealthResponse,
)
from app.schemas.import_schema import (
    ValidationResult,
    ImportHistoryRead,
    ImportHistoryDetail,
    ImportResponse,
    ImportErrorDetail,
)

__all__ = [
    # Auth
    "RequestOTPRequest",
    "VerifyOTPRequest",
    "RefreshTokenRequest",
    "TokenResponse",
    "AuthResponse",
    "UserInfo",
    # User
    "UserBase",
    "UserRead",
    "UserReadWithRelations",
    "UserUpdate",
    "UserProfileRead",
    "UserProfileUpdate",
    "MeResponse",
    # Store
    "StoreBase",
    "StoreCreate",
    "StoreUpdate",
    "StoreRead",
    "StoreListItem",
    # Role
    "RoleBase",
    "RoleCreate",
    "RoleUpdate",
    "RoleRead",
    "RoleListItem",
    # Common
    "PaginatedResponse",
    "MessageResponse",
    "ErrorResponse",
    "HealthResponse",
    # Import
    "ValidationResult",
    "ImportHistoryRead",
    "ImportHistoryDetail",
    "ImportResponse",
    "ImportErrorDetail",
]
