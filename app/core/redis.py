"""
Redis client configuration and utilities.
"""

import logging
from typing import Optional

import redis.asyncio as redis
from redis.asyncio import Redis

from app.core.config import settings

logger = logging.getLogger(__name__)

# Global Redis client
_redis_client: Optional[Redis] = None


async def get_redis() -> Redis:
    """Get Redis client instance."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
    return _redis_client


async def close_redis():
    """Close Redis connection."""
    global _redis_client
    if _redis_client:
        await _redis_client.close()
        _redis_client = None
        logger.info("Redis connection closed")


async def check_redis_health() -> tuple[bool, Optional[float], Optional[str]]:
    """
    Check Redis health.

    Returns:
        Tuple of (is_healthy, latency_ms, error_message)
    """
    import time

    try:
        client = await get_redis()
        start = time.perf_counter()
        await client.ping()
        latency = (time.perf_counter() - start) * 1000
        return True, round(latency, 2), None
    except Exception as e:
        logger.error(f"Redis health check failed: {e}")
        return False, None, str(e)
