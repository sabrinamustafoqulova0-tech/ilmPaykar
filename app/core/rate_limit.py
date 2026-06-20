"""
Redis-based rate limiting for critical endpoints.
"""

import logging
from datetime import timedelta
from typing import Optional
from functools import wraps

from fastapi import HTTPException, Request, status

from app.core.redis import get_redis

logger = logging.getLogger(__name__)


class RateLimiter:
    """
    Redis-based rate limiter using sliding window algorithm.
    """

    def __init__(
        self,
        key_prefix: str,
        max_requests: int,
        window_seconds: int,
    ):
        """
        Initialize rate limiter.

        Args:
            key_prefix: Prefix for Redis keys (e.g., "otp_request")
            max_requests: Maximum requests allowed in window
            window_seconds: Time window in seconds
        """
        self.key_prefix = key_prefix
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    def _get_key(self, identifier: str) -> str:
        """Generate Redis key for identifier."""
        return f"rate_limit:{self.key_prefix}:{identifier}"

    async def is_allowed(self, identifier: str) -> tuple[bool, int, int]:
        """
        Check if request is allowed.

        Args:
            identifier: Unique identifier (IP, phone, user_id)

        Returns:
            Tuple of (is_allowed, remaining_requests, retry_after_seconds)
        """
        try:
            redis = await get_redis()
            key = self._get_key(identifier)

            # Get current count
            current = await redis.get(key)
            current_count = int(current) if current else 0

            # Get TTL
            ttl = await redis.ttl(key)
            ttl = ttl if ttl > 0 else self.window_seconds

            if current_count >= self.max_requests:
                return False, 0, ttl

            # Increment counter
            pipe = redis.pipeline()
            pipe.incr(key)
            if current_count == 0:
                pipe.expire(key, self.window_seconds)
            await pipe.execute()

            remaining = self.max_requests - current_count - 1
            return True, remaining, 0

        except Exception as e:
            logger.warning(f"Rate limit check failed (allowing request): {e}")
            # On Redis failure, allow request (fail open)
            return True, self.max_requests, 0

    async def reset(self, identifier: str) -> None:
        """Reset rate limit for identifier."""
        try:
            redis = await get_redis()
            key = self._get_key(identifier)
            await redis.delete(key)
        except Exception as e:
            logger.warning(f"Rate limit reset failed: {e}")


# Pre-configured rate limiters for different endpoints

# OTP request: 3 requests per 5 minutes per phone
otp_request_limiter = RateLimiter(
    key_prefix="otp_request",
    max_requests=3,
    window_seconds=300,  # 5 minutes
)

# OTP verification: 5 attempts per 15 minutes per IP
otp_verify_limiter = RateLimiter(
    key_prefix="otp_verify",
    max_requests=5,
    window_seconds=900,  # 15 minutes
)

# Token refresh: 10 requests per 5 minutes per user
token_refresh_limiter = RateLimiter(
    key_prefix="token_refresh",
    max_requests=10,
    window_seconds=300,
)

# AI chat: 30 requests per hour per user
ai_chat_limiter = RateLimiter(
    key_prefix="ai_chat",
    max_requests=30,
    window_seconds=3600,  # 1 hour
)

# AI generation: 10 requests per hour per user
ai_generate_limiter = RateLimiter(
    key_prefix="ai_generate",
    max_requests=10,
    window_seconds=3600,
)

# Bulk operations: 5 per minute
bulk_operation_limiter = RateLimiter(
    key_prefix="bulk_op",
    max_requests=5,
    window_seconds=60,
)


async def check_rate_limit(
    limiter: RateLimiter,
    identifier: str,
    error_message: str = "Слишком много запросов. Попробуйте позже."
) -> None:
    """
    Check rate limit and raise HTTPException if exceeded.

    Args:
        limiter: RateLimiter instance
        identifier: Unique identifier
        error_message: Error message to show

    Raises:
        HTTPException: 429 if rate limit exceeded
    """
    allowed, remaining, retry_after = await limiter.is_allowed(identifier)

    if not allowed:
        logger.warning(
            f"Rate limit exceeded for {limiter.key_prefix}:{identifier[:20]}..."
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_message,
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(limiter.max_requests),
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(retry_after),
            }
        )
