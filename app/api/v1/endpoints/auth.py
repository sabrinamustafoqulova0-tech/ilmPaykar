"""
Authentication endpoints - SMS OTP based.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import select
from typing import Any

from app.core.config import settings
from app.core.database import get_session
from app.core.security import get_current_user_required
from app.core.rate_limit import (
    otp_request_limiter,
    otp_verify_limiter,
    token_refresh_limiter,
    check_rate_limit,
)
from app.schemas.auth import (
    RequestOTPRequest,
    VerifyOTPRequest,
    RefreshTokenRequest,
    TokenResponse,
    AuthResponse,
    MessageResponse,
)
from app.schemas.user import MeResponse
from app.models.user import User
from app.models.store import Store
from app.models.role import Role

router = APIRouter()


def get_auth_service(session: AsyncSession = Depends(get_session)) -> Any:
    from app.services.auth_service import AuthService

    return AuthService(session)


def get_client_ip(request: Request) -> str:
    """Get client IP address."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/request-otp", response_model=MessageResponse)
async def request_otp(
    data: RequestOTPRequest,
    request: Request,
    auth_service: Any = Depends(get_auth_service)
):
    """
    Request OTP code for phone number.
    Code will be sent via SMS.

    Rate limited: 3 requests per 5 minutes per phone number.
    """
    ip = get_client_ip(request)

    # Rate limit by phone number to prevent SMS spam
    await check_rate_limit(
        otp_request_limiter,
        data.phone,
        "Слишком много запросов OTP. Подождите 5 минут."
    )

    try:
        success, message = await auth_service.request_otp(data.phone, ip)
    except Exception as e:
        import logging, traceback
        logging.getLogger(__name__).error(f"OTP request failed: {e}\n{traceback.format_exc()}")
        detail = f"OTP error: {type(e).__name__}: {e}" if settings.DEBUG else "Ошибка сервера при отправке кода. Попробуйте позже."
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=detail
        )

    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message
        )

    return MessageResponse(success=True, message=message)


@router.post("/verify-otp", response_model=AuthResponse)
async def verify_otp(
    data: VerifyOTPRequest,
    request: Request,
    auth_service: Any = Depends(get_auth_service)
):
    """
    Verify OTP code and get access tokens.

    Rate limited: 5 attempts per 15 minutes per IP.
    """
    ip = get_client_ip(request)

    # Rate limit by IP to prevent brute force
    await check_rate_limit(
        otp_verify_limiter,
        ip,
        "Слишком много попыток. Подождите 15 минут."
    )

    success, message, tokens = await auth_service.verify_otp(data.phone, data.code, ip)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=message
        )

    return AuthResponse(**tokens)


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    data: RefreshTokenRequest,
    request: Request,
    auth_service: Any = Depends(get_auth_service)
):
    """
    Refresh access token using refresh token.

    Rate limited: 10 requests per 5 minutes per IP.
    """
    ip = get_client_ip(request)

    # Rate limit by IP
    await check_rate_limit(
        token_refresh_limiter,
        ip,
        "Слишком много запросов обновления токена."
    )

    success, message, tokens = await auth_service.refresh_tokens(data.refresh_token, ip)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=message
        )

    return TokenResponse(**tokens)


@router.post("/logout", response_model=MessageResponse)
async def logout(
    current_user: User = Depends(get_current_user_required)
):
    """
    Logout current user.
    Note: JWT tokens are stateless, client should discard tokens.
    """
    return MessageResponse(success=True, message="Выход выполнен успешно")


@router.get("/me", response_model=MeResponse)
async def get_me(
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session)
):
    """
    Get current user info with relations.
    Uses eager loading to avoid N+1 queries.
    """
    # Reload user with relations to avoid N+1
    query = select(User).options(
        selectinload(User.store),
        selectinload(User.role)
    ).where(User.id == current_user.id)

    result = await session.execute(query)
    user = result.scalar_one()

    # Get avatar URL from user profile if available
    avatar_url = getattr(user, 'avatar_url', None) or getattr(user, 'photo_url', None)

    return MeResponse(
        id=user.id,
        phone=user.phone,
        full_name=user.full_name,
        employee_code=user.employee_code,
        position=user.position,
        system_role=user.system_role,
        language_pref=user.language_pref,
        store_id=user.store_id,
        store_name=user.store.name_ru if user.store else None,
        role_id=user.role_id,
        role_name=user.role.name_ru if user.role else None,
        avatar_url=avatar_url,
        is_active=user.status == "active" if hasattr(user, 'status') else True
    )


@router.post("/debug/get-otp", include_in_schema=False)
async def debug_get_otp(
    data: RequestOTPRequest,
    auth_service: Any = Depends(get_auth_service)
):
    """
    DEBUG ONLY: Get last OTP code for a phone number.
    Only works when DEBUG=True and for existing users.
    """
    if not settings.DEBUG:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found"
        )
    
    # Normalize phone
    phone = auth_service._normalize_phone(data.phone)
    
    # Check user exists
    user = await auth_service.get_user_by_phone(phone)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    # Get last OTP code
    from app.services.sms_service import get_last_otp_debug

    code = await get_last_otp_debug(phone)
    if not code:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No recent OTP found for this number"
        )
    
    return {
        "phone": data.phone,
        "code": code,
        "note": "DEBUG ONLY - Remove in production"
    }
