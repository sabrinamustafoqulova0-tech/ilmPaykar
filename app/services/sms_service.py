"""
SMS Service - Megafon API integration with fallback logging.
"""

import base64
import logging
import httpx
from typing import Optional, Dict, Any
from datetime import datetime
from asyncio import Lock

from app.core.config import settings

logger = logging.getLogger(__name__)

# In-memory storage for recent OTP codes (for debugging when SMS fails)
_otp_debug_store: Dict[str, Dict[str, Any]] = {}
_debug_store_lock = Lock()


async def store_otp_debug(phone: str, code: str) -> None:
    """Store OTP code in memory for debugging (when SMS fails)."""
    async with _debug_store_lock:
        _otp_debug_store[phone] = {
            "code": code,
            "created_at": datetime.utcnow(),
        }
        # Cleanup old entries (keep last 100)
        if len(_otp_debug_store) > 100:
            oldest = min(_otp_debug_store.items(), key=lambda x: x[1]["created_at"])
            del _otp_debug_store[oldest[0]]


async def get_last_otp_debug(phone: str) -> Optional[str]:
    """Get last OTP code for phone (for debugging)."""
    async with _debug_store_lock:
        entry = _otp_debug_store.get(phone)
        if entry:
            # Check if not expired (10 minutes)
            age = datetime.utcnow() - entry["created_at"]
            if age.total_seconds() < 600:
                return entry["code"]
        return None


class MegafonSMSService:
    """SMS service using Megafon API."""

    def __init__(self):
        self.api_url = settings.SMS_API_URL
        self.username = settings.SMS_USERNAME
        self.password = settings.SMS_PASSWORD
        self.alpha_name = settings.SMS_ALPHA_NAME
        self.callback_url = settings.SMS_CALLBACK_URL
        self.ttl = settings.SMS_TTL
        self.enabled = settings.SMS_ENABLED

    def _get_auth_header(self) -> str:
        """Generate Basic Auth header."""
        credentials = f"{self.username}:{self.password}"
        encoded = base64.b64encode(credentials.encode()).decode()
        return f"Basic {encoded}"

    def _normalize_phone(self, phone: str) -> str:
        """Normalize phone number to format 992XXXXXXXXX."""
        phone = phone.replace("+", "").replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        if not phone.startswith("992"):
            phone = "992" + phone.lstrip("0")
        return phone

    async def send_sms(
        self,
        phone: str,
        message: str,
        project_tag: str = "ILM"
    ) -> dict:
        """
        Send SMS via Megafon API.

        Args:
            phone: Phone number (will be normalized)
            message: Message text
            project_tag: Tag for tracking

        Returns:
            dict with status and message_id or error
        """
        phone = self._normalize_phone(phone)

        if not self.enabled:
            logger.info(f"[SMS DISABLED] Would send to {phone[:6]}***: {message[:50]}...")
            return {
                "success": True,
                "message_id": "disabled",
                "phone": phone,
                "debug": True,
                "note": "SMS disabled in settings"
            }

        payload = {
            "phone_number": phone,
            "callback_url": self.callback_url,
            "tag": f"Paykar {project_tag}",
            "channels": ["sms"],
            "channel_options": {
                "sms": {
                    "text": message,
                    "alpha_name": self.alpha_name,
                    "ttl": self.ttl
                }
            }
        }

        headers = {
            "Content-Type": "application/json",
            "Authorization": self._get_auth_header()
        }

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.api_url,
                    json=payload,
                    headers=headers
                )

                if response.status_code == 200:
                    result = response.json()
                    logger.info(f"SMS sent to {phone[:6]}***, response: {result}")
                    return {
                        "success": True,
                        "message_id": result.get("message_id"),
                        "phone": phone,
                        "response": result
                    }
                elif response.status_code == 401:
                    logger.error(f"SMS API auth failed: {response.text}")
                    return {
                        "success": False,
                        "error": "SMS authentication failed",
                        "phone": phone,
                        "auth_error": True
                    }
                else:
                    logger.error(f"SMS API error: {response.status_code} - {response.text}")
                    return {
                        "success": False,
                        "error": f"API error: {response.status_code}",
                        "phone": phone,
                        "response": response.text
                    }

        except httpx.ConnectError as e:
            error_msg = f"Connection refused: {e}"
            logger.error(f"SMS {error_msg} for {phone[:6]}***")
            return {
                "success": False,
                "error": error_msg,
                "phone": phone,
                "network_error": True
            }
        except httpx.TimeoutException:
            logger.error(f"SMS timeout for {phone[:6]}***")
            return {
                "success": False,
                "error": "Request timeout",
                "phone": phone,
                "network_error": True
            }
        except Exception as e:
            logger.error(f"SMS sending failed: {type(e).__name__}: {e}")
            return {
                "success": False,
                "error": f"{type(e).__name__}: {e}",
                "phone": phone
            }

    async def send_otp(self, phone: str, code: str) -> dict:
        """Send OTP code via SMS."""
        message = f"Ваш код подтверждения: {code}\n\nPaykar ILM"
        
        # Normalize phone for consistent storage
        normalized_phone = self._normalize_phone(phone)
        
        # Store code for debugging (in case SMS fails)
        await store_otp_debug(normalized_phone, code)
        logger.info(f"[OTP DEBUG] Code for {normalized_phone[:6]}***: {code} (stored for debugging)")
        
        result = await self.send_sms(phone, message, "OTP")
        
        # If SMS failed due to network, log the code prominently
        if not result["success"] and result.get("network_error"):
            logger.warning(f"[OTP FALLBACK] SMS failed! Code for {normalized_phone[:6]}***: {code}")
            result["debug_code"] = code
            result["note"] = "SMS failed. Check server logs for OTP code."
        
        return result

    async def send_welcome(self, phone: str, name: str) -> dict:
        """Send welcome message."""
        message = f"Добро пожаловать в Paykar ILM, {name}! Войдите через приложение для начала обучения."
        return await self.send_sms(phone, message, "Welcome")

    async def send_deadline_reminder(
        self,
        phone: str,
        course_name: str,
        deadline: datetime
    ) -> dict:
        """Send deadline reminder."""
        date_str = deadline.strftime("%d.%m.%Y")
        message = f"Напоминание: срок прохождения курса '{course_name}' истекает {date_str}. Paykar ILM"
        return await self.send_sms(phone, message, "Reminder")

# Singleton instance
sms_service = MegafonSMSService()
