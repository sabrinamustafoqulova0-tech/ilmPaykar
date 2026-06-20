"""
Application configuration settings.
"""

import json
from functools import lru_cache
from typing import Any, Optional
from urllib.parse import urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # App
    APP_NAME: str = "Paykar ILM"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # API
    API_V1_PREFIX: str = "/api/v1"

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/paykar_ilm"
    DATABASE_ECHO: bool = False

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # JWT
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # SMS Megafon
    SMS_API_URL: str = "https://a2papisms.megafon.tj/60/json2/simple"
    SMS_USERNAME: str = "Paykar_GaVg"
    SMS_PASSWORD: str = "rVH5dw"
    SMS_ALPHA_NAME: str = "Paykar"
    SMS_CALLBACK_URL: str = "https://admin.paykar.tj/service/sms/callback.php"
    SMS_ENABLED: bool = True
    SMS_TTL: int = 300

    # OTP
    OTP_LENGTH: int = 6
    OTP_EXPIRE_MINUTES: int = 5
    OTP_MAX_ATTEMPTS: int = 3
    OTP_RATE_LIMIT_MINUTES: int = 1

    # Storage (S3/MinIO)
    S3_ENDPOINT: Optional[str] = None
    S3_ACCESS_KEY: Optional[str] = None
    S3_SECRET_KEY: Optional[str] = None
    S3_BUCKET: str = "paykar-ilm"
    S3_REGION: str = "us-east-1"
    SCORM_STORAGE_ROOT: str = "/tmp/ilm-storage/scorm"

    # OpenAI
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_MAX_TOKENS: int = 2000

    # Monitoring
    SENTRY_DSN: Optional[str] = None
    ENVIRONMENT: str = "development"

    # SMTP Email
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM: str = "noreply@paykar.tj"
    SMTP_FROM_NAME: str = "Paykar ILM"
    SMTP_TLS: bool = True

    # Frontend URLs (for email links)
    FRONTEND_URL: str = "https://ilm.paykar.tj"

    # Firebase (Push Notifications)
    FIREBASE_CREDENTIALS_FILE: Optional[str] = None
    FIREBASE_PROJECT_ID: Optional[str] = None

    # Telegram Bot
    TELEGRAM_BOT_TOKEN: Optional[str] = None
    TELEGRAM_WEBHOOK_URL: Optional[str] = None
    TELEGRAM_LINK_CODE_EXPIRE_MINUTES: int = 10

    # Google Calendar
    GOOGLE_CALENDAR_CREDENTIALS_FILE: Optional[str] = None
    GOOGLE_CALENDAR_SCOPES: list[str] = ["https://www.googleapis.com/auth/calendar.events"]

    # 1C/HR Integration
    HR_WEBHOOK_SECRET: Optional[str] = None
    HR_API_URL: Optional[str] = None
    HR_API_KEY: Optional[str] = None

    # CORS
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://localhost:3001"]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def normalize_cors_origins(cls, value: Any) -> list[str]:
        if value is None:
            origins: list[str] = []
        elif isinstance(value, str):
            try:
                parsed = json.loads(value)
                origins = parsed if isinstance(parsed, list) else [value]
            except json.JSONDecodeError:
                origins = [value]
        elif isinstance(value, list):
            origins = [str(origin) for origin in value]
        else:
            origins = [str(value)]

        normalized: list[str] = []
        for origin in origins:
            if origin not in normalized:
                normalized.append(origin)

            try:
                parts = urlsplit(origin)
            except Exception:
                continue

            if parts.hostname == "localhost":
                alias_host = "127.0.0.1"
            elif parts.hostname == "127.0.0.1":
                alias_host = "localhost"
            else:
                continue

            alias = urlunsplit((parts.scheme, f"{alias_host}:{parts.port}" if parts.port else alias_host, parts.path, parts.query, parts.fragment))
            if alias not in normalized:
                normalized.append(alias)

        return normalized

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
