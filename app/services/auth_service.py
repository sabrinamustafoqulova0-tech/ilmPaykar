"""
Authentication Service - SMS OTP based auth.
"""

import logging
from datetime import timedelta
from typing import Optional, Tuple

from app.utils.datetime_utils import utc_now

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.core.config import settings
from app.core.security import (
    generate_otp,
    hash_otp,
    verify_otp,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.models.user import User
from app.models.audit_log import OTPAttempt, AuditLog, AuditActionType
from app.services.sms_service import sms_service, get_last_otp_debug

logger = logging.getLogger(__name__)


class AuthService:
    """Authentication service with SMS OTP."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_user_by_phone(self, phone: str) -> Optional[User]:
        """Get user by phone number."""
        # Normalize phone
        phone = self._normalize_phone(phone)
        result = await self.session.execute(
            select(User).where(User.phone == phone)
        )
        return result.scalar_one_or_none()

    async def get_user_by_id(self, user_id: int) -> Optional[User]:
        """Get user by ID."""
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        return result.scalar_one_or_none()

    def _normalize_phone(self, phone: str) -> str:
        """Normalize phone number."""
        phone = phone.replace("+", "").replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        if not phone.startswith("992"):
            phone = "992" + phone.lstrip("0")
        return phone

    async def request_otp(
        self,
        phone: str,
        ip_address: Optional[str] = None
    ) -> Tuple[bool, str]:
        """
        Request OTP code for phone number.

        Returns:
            Tuple of (success, message)
        """
        phone = self._normalize_phone(phone)

        # Check if user exists (no open registration)
        user = await self.get_user_by_phone(phone)
        if not user:
            await self._log_audit(
                action_type=AuditActionType.OTP_FAILED,
                entity_type="auth",
                payload={"phone": phone[:6] + "***", "reason": "user_not_found"},
                ip=ip_address,
                success=False
            )
            return False, "Пользователь не найден. Обратитесь к администратору."

        if not user.is_active:
            return False, "Аккаунт деактивирован."

        # Check rate limiting
        rate_limited = await self._check_rate_limit(phone)
        if rate_limited:
            return False, f"Подождите {settings.OTP_RATE_LIMIT_MINUTES} минуту перед повторной отправкой."

        # Generate OTP
        code = generate_otp(settings.OTP_LENGTH)
        code_hash = hash_otp(code)

        # Store OTP
        otp_attempt = OTPAttempt(
            phone=phone,
            code_hash=code_hash,
            ip_address=ip_address,
            expires_at=utc_now() + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)
        )
        self.session.add(otp_attempt)
        await self.session.commit()

        # Send SMS
        result = await sms_service.send_otp(phone, code)

        if result["success"]:
            await self._log_audit(
                action_type=AuditActionType.OTP_REQUESTED,
                entity_type="auth",
                entity_id=str(user.id),
                payload={"phone": phone[:6] + "***"},
                user_id=user.id,
                ip=ip_address
            )
            if result.get("debug"):
                # SMS disabled, return code in message for testing
                return True, f"[DEBUG] Код: {code} (SMS отключен)"
            return True, "Код отправлен на ваш номер."
        else:
            # Log the error details
            error_msg = result.get("error", "Unknown error")
            logger.error(f"SMS sending failed for {phone[:6]}***: {error_msg}")
            
            # Check if it's a network error
            if result.get("network_error"):
                logger.warning(f"SMS network error - code {code} logged for {phone[:6]}***")
                # Still return success but with warning - code is in logs
                return True, "Код подготовлен (SMS-сервис временно недоступен, код в логах сервера)"
            
            return False, f"Ошибка отправки SMS: {error_msg}"

    async def verify_otp(
        self,
        phone: str,
        code: str,
        ip_address: Optional[str] = None
    ) -> Tuple[bool, str, Optional[dict]]:
        """
        Verify OTP code and return tokens.

        Returns:
            Tuple of (success, message, tokens_dict or None)
        """
        phone = self._normalize_phone(phone)

        # Get latest OTP for phone
        result = await self.session.execute(
            select(OTPAttempt)
            .where(
                OTPAttempt.phone == phone,
                OTPAttempt.is_used == False,
                OTPAttempt.is_expired == False,
                OTPAttempt.expires_at > utc_now()
            )
            .order_by(OTPAttempt.created_at.desc())
            .limit(1)
        )
        otp_attempt = result.scalar_one_or_none()

        if not otp_attempt:
            return False, "Код истёк или не найден. Запросите новый.", None

        # Check attempts
        if otp_attempt.attempts >= settings.OTP_MAX_ATTEMPTS:
            otp_attempt.is_expired = True
            self.session.add(otp_attempt)
            await self.session.commit()
            return False, "Превышено количество попыток. Запросите новый код.", None

        # Verify code
        if not verify_otp(code, otp_attempt.code_hash):
            otp_attempt.attempts += 1
            self.session.add(otp_attempt)
            await self.session.commit()

            attempts_left = settings.OTP_MAX_ATTEMPTS - otp_attempt.attempts
            await self._log_audit(
                action_type=AuditActionType.OTP_FAILED,
                entity_type="auth",
                payload={"phone": phone[:6] + "***", "attempts_left": attempts_left},
                ip=ip_address,
                success=False
            )
            return False, f"Неверный код. Осталось попыток: {attempts_left}", None

        # Mark OTP as used
        otp_attempt.is_used = True
        otp_attempt.used_at = utc_now()
        self.session.add(otp_attempt)

        # Get user
        user = await self.get_user_by_phone(phone)
        if not user or not user.is_active:
            return False, "Пользователь не найден или деактивирован.", None

        # Update last login
        user.last_login = utc_now()
        self.session.add(user)
        await self.session.commit()

        # Generate tokens
        access_token = create_access_token(
            data={
                "sub": str(user.id),
                "role": user.system_role,
                "phone": phone
            }
        )
        refresh_token = create_refresh_token(user.id)

        await self._log_audit(
            action_type=AuditActionType.LOGIN,
            entity_type="auth",
            entity_id=str(user.id),
            user_id=user.id,
            ip=ip_address
        )

        return True, "Успешная авторизация.", {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "user": {
                "id": user.id,
                "phone": user.phone,
                "full_name": user.full_name,
                "role": user.system_role,
                "language": user.language_pref
            }
        }

    async def refresh_tokens(
        self,
        refresh_token: str,
        ip_address: Optional[str] = None
    ) -> Tuple[bool, str, Optional[dict]]:
        """
        Refresh access token using refresh token.

        Returns:
            Tuple of (success, message, tokens_dict or None)
        """
        payload = decode_token(refresh_token)
        if not payload or payload.get("type") != "refresh":
            return False, "Недействительный refresh token.", None

        user_id = payload.get("sub")
        if not user_id:
            return False, "Недействительный refresh token.", None

        user = await self.get_user_by_id(int(user_id))
        if not user or not user.is_active:
            return False, "Пользователь не найден или деактивирован.", None

        # Generate new tokens
        access_token = create_access_token(
            data={
                "sub": str(user.id),
                "role": user.system_role,
                "phone": user.phone
            }
        )
        new_refresh_token = create_refresh_token(user.id)

        return True, "Токены обновлены.", {
            "access_token": access_token,
            "refresh_token": new_refresh_token,
            "token_type": "bearer"
        }

    async def _check_rate_limit(self, phone: str) -> bool:
        """Check if phone is rate limited."""
        cutoff = utc_now() - timedelta(minutes=settings.OTP_RATE_LIMIT_MINUTES)
        result = await self.session.execute(
            select(OTPAttempt)
            .where(
                OTPAttempt.phone == phone,
                OTPAttempt.created_at > cutoff
            )
            .limit(1)
        )
        recent_attempt = result.scalar_one_or_none()
        return recent_attempt is not None

    async def _log_audit(
        self,
        action_type: AuditActionType,
        entity_type: str,
        entity_id: Optional[str] = None,
        payload: Optional[dict] = None,
        user_id: Optional[int] = None,
        ip: Optional[str] = None,
        success: bool = True,
        error: Optional[str] = None
    ):
        """Log audit entry."""
        import json
        audit = AuditLog(
            actor_user_id=user_id,
            actor_ip=ip,
            action_type=action_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=json.dumps(payload) if payload else None,
            success=success,
            error_message=error
        )
        self.session.add(audit)
        await self.session.commit()
