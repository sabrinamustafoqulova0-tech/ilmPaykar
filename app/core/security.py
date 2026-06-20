"""
Security utilities: JWT, password hashing, auth dependencies.
"""

import base64
import secrets
import string
from datetime import timedelta
from typing import Optional

from cryptography.fernet import Fernet
from app.utils.datetime_utils import utc_now

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.core.config import settings
from app.core.database import get_session


security = HTTPBearer(auto_error=False)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def _get_fernet_key() -> bytes:
    """Derive a Fernet key from the secret key."""
    key = settings.SECRET_KEY.encode()[:32].ljust(32, b'\0')
    return base64.urlsafe_b64encode(key)


def encrypt_value(value: str) -> str:
    """Encrypt a string value."""
    fernet = Fernet(_get_fernet_key())
    return fernet.encrypt(value.encode()).decode()


def decrypt_value(encrypted_value: str) -> str:
    """Decrypt an encrypted string value."""
    fernet = Fernet(_get_fernet_key())
    return fernet.decrypt(encrypted_value.encode()).decode()


def generate_otp(length: int = 6) -> str:
    """Generate a cryptographically secure OTP code."""
    return ''.join(secrets.choice(string.digits) for _ in range(length))


def hash_otp(code: str) -> str:
    """Hash OTP code using HMAC-SHA256 (fast, no bcrypt dependency)."""
    import hashlib, hmac
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, code.encode(), hashlib.sha256).hexdigest()


def verify_otp(code: str, code_hash: str) -> bool:
    """Verify OTP code against its HMAC-SHA256 hash."""
    import hmac
    return hmac.compare_digest(hash_otp(code), code_hash)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Hash a password."""
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create JWT access token."""
    to_encode = data.copy()
    if expires_delta:
        expire = utc_now() + expires_delta
    else:
        expire = utc_now() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(user_id: int) -> str:
    """Create JWT refresh token."""
    expire = utc_now() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode = {
        "sub": str(user_id),
        "exp": expire,
        "type": "refresh",
        "jti": secrets.token_urlsafe(32)
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> Optional[dict]:
    """Decode and validate JWT token."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except JWTError:
        return None


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    session: AsyncSession = Depends(get_session)
):
    """Get current user from JWT token (optional)."""
    if not credentials:
        return None

    payload = decode_token(credentials.credentials)
    if not payload or payload.get("type") != "access":
        return None

    user_id = payload.get("sub")
    if not user_id:
        return None

    from app.models.user import User
    result = await session.execute(select(User).where(User.id == int(user_id)))
    user = result.scalar_one_or_none()

    if user and user.is_active:
        return user
    return None


# Alias for get_current_user
get_current_user_optional = get_current_user


async def get_current_user_required(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session: AsyncSession = Depends(get_session)
):
    """Get current user from JWT token (required)."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется авторизация",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_token(credentials.credentials)
    if not payload or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недействительный токен",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недействительный токен",
            headers={"WWW-Authenticate": "Bearer"},
        )

    from app.models.user import User
    result = await session.execute(select(User).where(User.id == int(user_id)))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Пользователь не найден",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Аккаунт деактивирован",
        )

    return user


def require_roles(*roles):
    """
    Dependency factory for role-based access control.

    Checks user's system_role against allowed roles.

    Usage:
        require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)
        require_roles([SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN])  # also supported
    """
    # Handle case when list is passed as single argument
    if len(roles) == 1 and isinstance(roles[0], (list, tuple)):
        roles = tuple(roles[0])

    async def role_checker(
        current_user = Depends(get_current_user_required)
    ):
        # Check system_role field (not the role relationship)
        user_role = current_user.system_role

        if user_role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Недостаточно прав доступа",
            )
        return current_user
    return role_checker


def require_permission(permission: str):
    """Dependency factory for permission-based access control."""
    from app.models.role import ROLE_PERMISSIONS, SystemRoles

    async def permission_checker(
        current_user = Depends(get_current_user_required)
    ):
        # Use system_role for permission lookup
        role_code = current_user.system_role
        user_permissions = ROLE_PERMISSIONS.get(role_code, [])

        # sys_admin has all permissions
        if "*" in user_permissions or role_code == SystemRoles.SYS_ADMIN:
            return current_user

        if permission not in user_permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Недостаточно прав доступа",
            )
        return current_user
    return permission_checker


def require_permissions(permissions: list):
    """Dependency factory for multiple permission-based access control.

    User must have at least one of the specified permissions.
    """
    from app.models.role import ROLE_PERMISSIONS, SystemRoles

    async def permissions_checker(
        current_user = Depends(get_current_user_required)
    ):
        # Use system_role for permission lookup
        role_code = current_user.system_role
        user_permissions = ROLE_PERMISSIONS.get(role_code, [])

        # sys_admin has all permissions
        if "*" in user_permissions or role_code == SystemRoles.SYS_ADMIN:
            return current_user

        # Check if user has any of the required permissions
        if not any(perm in user_permissions for perm in permissions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Недостаточно прав доступа",
            )
        return current_user
    return permissions_checker


# Helper functions for role checks
def is_admin(user) -> bool:
    """Check if user is any type of admin."""
    from app.models.role import SystemRoles
    return user.system_role in [
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN,
        SystemRoles.STORE_ADMIN
    ]


def is_system_admin(user) -> bool:
    """Check if user is system administrator."""
    from app.models.role import SystemRoles
    return user.system_role == SystemRoles.SYS_ADMIN


def is_learning_admin(user) -> bool:
    """Check if user can manage learning content."""
    from app.models.role import SystemRoles
    return user.system_role in [SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN]


def is_hr_admin(user) -> bool:
    """Check if user can manage HR functions."""
    from app.models.role import SystemRoles
    return user.system_role in [SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN]


def can_view_analytics(user) -> bool:
    """Check if user can view analytics."""
    from app.models.role import SystemRoles
    return user.system_role in [
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN,
        SystemRoles.STORE_ADMIN,
        SystemRoles.DIRECTOR
    ]
