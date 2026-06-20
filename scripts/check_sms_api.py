#!/usr/bin/env python3
"""
Script to check Megafon SMS API availability.
"""
import asyncio
import sys
sys.path.insert(0, "/home/ilm/backend")

import httpx
from app.core.config import settings


async def check_api():
    """Check if Megafon SMS API is reachable."""
    print(f"Checking Megafon SMS API: {settings.SMS_API_URL}")
    print(f"SMS_ENABLED: {settings.SMS_ENABLED}")
    print(f"SMS_USERNAME: {settings.SMS_USERNAME}")
    print()
    
    # Check if SMS is enabled
    if not settings.SMS_ENABLED:
        print("⚠️  SMS is DISABLED in settings (SMS_ENABLED=false)")
        print("   OTP codes will be logged but not sent via SMS.")
        return
    
    # Try to connect to API
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.head(settings.SMS_API_URL)
            print(f"✅ API is reachable (HTTP {response.status_code})")
            return
    except httpx.ConnectError as e:
        print(f"❌ Connection refused: {e}")
    except httpx.TimeoutException:
        print(f"❌ Connection timeout")
    except Exception as e:
        print(f"❌ Error: {type(e).__name__}: {e}")
    
    print()
    print("Troubleshooting tips:")
    print("1. Check if the server has internet access:")
    print("   curl -I https://a2papisms.megafon.tj/60/json2/simple")
    print()
    print("2. To disable SMS and use debug mode, add to .env:")
    print("   SMS_ENABLED=false")
    print()
    print("3. When SMS is disabled, OTP codes will be shown in:")
    print("   - Server logs")
    print("   - API response (DEBUG mode)")


if __name__ == "__main__":
    asyncio.run(check_api())
