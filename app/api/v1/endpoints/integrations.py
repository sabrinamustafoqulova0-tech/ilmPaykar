"""
Integrations API endpoints (Telegram, Calendar, HR).
"""

from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field
import hmac
import hashlib

from app.core.database import get_session
from app.core.config import settings
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.integrations import TelegramUser, CalendarIntegration
from app.services.telegram_service import TelegramService
from app.schemas.common import MessageResponse

router = APIRouter()


def get_telegram_service(session: AsyncSession = Depends(get_session)) -> TelegramService:
    return TelegramService(session)


# ============ Schemas ============

class TelegramLinkCodeResponse(BaseModel):
    code: str
    expires_in_minutes: int


class TelegramUserResponse(BaseModel):
    id: int
    telegram_id: int
    telegram_username: Optional[str]
    telegram_first_name: Optional[str]
    notifications_enabled: bool
    daily_digest_enabled: bool
    language: str
    linked_at: datetime


class TelegramSettingsUpdate(BaseModel):
    notifications_enabled: Optional[bool] = None
    daily_digest_enabled: Optional[bool] = None
    language: Optional[str] = Field(default=None, max_length=5)


class CalendarStatusResponse(BaseModel):
    is_connected: bool
    calendar_id: Optional[str]
    sync_enabled: bool
    sync_events: bool
    sync_deadlines: bool
    last_sync_at: Optional[datetime]


class CalendarSettingsUpdate(BaseModel):
    sync_enabled: Optional[bool] = None
    sync_events: Optional[bool] = None
    sync_deadlines: Optional[bool] = None
    reminder_minutes: Optional[int] = Field(default=None, ge=0, le=1440)


class HRWebhookPayload(BaseModel):
    event_type: str  # user_created, user_updated, user_terminated, department_updated
    timestamp: datetime
    data: dict


# ============ Telegram Endpoints ============

@router.get("/telegram/status", response_model=Optional[TelegramUserResponse])
async def get_telegram_status(
    current_user: User = Depends(get_current_user_required),
    service: TelegramService = Depends(get_telegram_service)
):
    """Get current user's Telegram integration status."""
    telegram_user = await service.get_telegram_user_by_user_id(current_user.id)

    if not telegram_user:
        return None

    return TelegramUserResponse(
        id=telegram_user.id,
        telegram_id=telegram_user.telegram_id,
        telegram_username=telegram_user.telegram_username,
        telegram_first_name=telegram_user.telegram_first_name,
        notifications_enabled=telegram_user.notifications_enabled,
        daily_digest_enabled=telegram_user.daily_digest_enabled,
        language=telegram_user.language,
        linked_at=telegram_user.linked_at
    )


@router.post("/telegram/link-code", response_model=TelegramLinkCodeResponse)
async def generate_telegram_link_code(
    current_user: User = Depends(get_current_user_required),
    service: TelegramService = Depends(get_telegram_service)
):
    """Generate a code for linking Telegram account."""
    # Check if already linked
    existing = await service.get_telegram_user_by_user_id(current_user.id)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Telegram already linked"
        )

    code = await service.generate_link_code(current_user.id)

    return TelegramLinkCodeResponse(
        code=code,
        expires_in_minutes=settings.TELEGRAM_LINK_CODE_EXPIRE_MINUTES
    )


@router.patch("/telegram/settings", response_model=TelegramUserResponse)
async def update_telegram_settings(
    data: TelegramSettingsUpdate,
    current_user: User = Depends(get_current_user_required),
    service: TelegramService = Depends(get_telegram_service)
):
    """Update Telegram notification settings."""
    telegram_user = await service.update_telegram_settings(
        user_id=current_user.id,
        notifications_enabled=data.notifications_enabled,
        daily_digest_enabled=data.daily_digest_enabled,
        language=data.language
    )

    if not telegram_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Telegram not linked"
        )

    return TelegramUserResponse(
        id=telegram_user.id,
        telegram_id=telegram_user.telegram_id,
        telegram_username=telegram_user.telegram_username,
        telegram_first_name=telegram_user.telegram_first_name,
        notifications_enabled=telegram_user.notifications_enabled,
        daily_digest_enabled=telegram_user.daily_digest_enabled,
        language=telegram_user.language,
        linked_at=telegram_user.linked_at
    )


@router.delete("/telegram/unlink", response_model=MessageResponse)
async def unlink_telegram(
    current_user: User = Depends(get_current_user_required),
    service: TelegramService = Depends(get_telegram_service)
):
    """Unlink Telegram account."""
    success = await service.unlink_telegram(current_user.id)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Telegram not linked"
        )

    return MessageResponse(message="Telegram unlinked successfully")


@router.post("/telegram/test-notification", response_model=MessageResponse)
async def send_test_notification(
    current_user: User = Depends(get_current_user_required),
    service: TelegramService = Depends(get_telegram_service)
):
    """Send a test notification to linked Telegram."""
    telegram_user = await service.get_telegram_user_by_user_id(current_user.id)

    if not telegram_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Telegram not linked"
        )

    lang = telegram_user.language
    if lang == "tj":
        message = "🔔 Ин як паёми санҷишӣ аз Paykar ILM аст!"
    else:
        message = "🔔 Это тестовое уведомление от Paykar ILM!"

    await service.queue_notification(
        telegram_user_id=telegram_user.id,
        message_type="test",
        message_text=message
    )

    return MessageResponse(message="Test notification queued")


# ============ Admin Telegram Endpoints ============

@router.get(
    "/admin/telegram/users",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN]))]
)
async def list_telegram_users(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    session: AsyncSession = Depends(get_session)
):
    """List all linked Telegram users (admin)."""
    from sqlalchemy import select, func

    # Count total
    count_result = await session.execute(select(func.count(TelegramUser.id)))
    total = count_result.scalar()

    # Get users
    result = await session.execute(
        select(TelegramUser)
        .order_by(TelegramUser.linked_at.desc())
        .offset(skip)
        .limit(limit)
    )
    users = result.scalars().all()

    return {
        "items": [
            {
                "id": u.id,
                "user_id": u.user_id,
                "telegram_id": u.telegram_id,
                "telegram_username": u.telegram_username,
                "notifications_enabled": u.notifications_enabled,
                "linked_at": u.linked_at,
                "last_interaction_at": u.last_interaction_at
            }
            for u in users
        ],
        "total": total,
        "skip": skip,
        "limit": limit
    }


@router.post(
    "/admin/telegram/broadcast",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN]))]
)
async def broadcast_telegram_message(
    message: str = Query(..., max_length=4000),
    service: TelegramService = Depends(get_telegram_service)
):
    """Send broadcast message to all Telegram users (admin)."""
    users = await service.get_users_for_daily_digest()

    queued = 0
    for user in users:
        await service.queue_notification(
            telegram_user_id=user.id,
            message_type="broadcast",
            message_text=message
        )
        queued += 1

    return {"queued": queued}


# ============ Calendar Endpoints ============

@router.get("/calendar/status", response_model=CalendarStatusResponse)
async def get_calendar_status(
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session)
):
    """Get calendar integration status."""
    from sqlalchemy import select

    result = await session.execute(
        select(CalendarIntegration).where(CalendarIntegration.user_id == current_user.id)
    )
    calendar = result.scalar_one_or_none()

    if not calendar:
        return CalendarStatusResponse(
            is_connected=False,
            calendar_id=None,
            sync_enabled=False,
            sync_events=True,
            sync_deadlines=True,
            last_sync_at=None
        )

    return CalendarStatusResponse(
        is_connected=calendar.is_connected,
        calendar_id=calendar.calendar_id,
        sync_enabled=calendar.sync_enabled,
        sync_events=calendar.sync_events,
        sync_deadlines=calendar.sync_deadlines,
        last_sync_at=calendar.last_sync_at
    )


@router.get("/calendar/auth-url")
async def get_calendar_auth_url(
    current_user: User = Depends(get_current_user_required)
):
    """Get Google Calendar OAuth URL."""
    if not settings.GOOGLE_CALENDAR_CREDENTIALS_FILE:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Calendar integration not configured"
        )

    # Generate OAuth URL (implementation depends on OAuth flow)
    # For now, return placeholder
    return {
        "auth_url": f"{settings.FRONTEND_URL}/api/v1/integrations/calendar/oauth/start",
        "message": "Redirect user to auth_url to start OAuth flow"
    }


@router.patch("/calendar/settings", response_model=CalendarStatusResponse)
async def update_calendar_settings(
    data: CalendarSettingsUpdate,
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session)
):
    """Update calendar sync settings."""
    from sqlalchemy import select

    result = await session.execute(
        select(CalendarIntegration).where(CalendarIntegration.user_id == current_user.id)
    )
    calendar = result.scalar_one_or_none()

    if not calendar:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Calendar not connected"
        )

    if data.sync_enabled is not None:
        calendar.sync_enabled = data.sync_enabled
    if data.sync_events is not None:
        calendar.sync_events = data.sync_events
    if data.sync_deadlines is not None:
        calendar.sync_deadlines = data.sync_deadlines
    if data.reminder_minutes is not None:
        calendar.reminder_minutes = data.reminder_minutes

    calendar.updated_at = utc_now()
    await session.commit()

    return CalendarStatusResponse(
        is_connected=calendar.is_connected,
        calendar_id=calendar.calendar_id,
        sync_enabled=calendar.sync_enabled,
        sync_events=calendar.sync_events,
        sync_deadlines=calendar.sync_deadlines,
        last_sync_at=calendar.last_sync_at
    )


@router.delete("/calendar/disconnect", response_model=MessageResponse)
async def disconnect_calendar(
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session)
):
    """Disconnect Google Calendar integration."""
    from sqlalchemy import select

    result = await session.execute(
        select(CalendarIntegration).where(CalendarIntegration.user_id == current_user.id)
    )
    calendar = result.scalar_one_or_none()

    if calendar:
        await session.delete(calendar)
        await session.commit()

    return MessageResponse(message="Calendar disconnected")


# ============ HR/1C Webhook ============

@router.post("/hr/webhook")
async def hr_webhook(
    request: Request,
    payload: HRWebhookPayload,
    session: AsyncSession = Depends(get_session)
):
    """Receive webhook from HR/1C system."""
    # Verify webhook signature
    signature = request.headers.get("X-HR-Signature")
    if settings.HR_WEBHOOK_SECRET:
        body = await request.body()
        expected_signature = hmac.new(
            settings.HR_WEBHOOK_SECRET.encode(),
            body,
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(signature or "", expected_signature):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid signature"
            )

    # Log the sync
    from app.models.integrations import HRSyncLog

    sync_log = HRSyncLog(
        sync_type=payload.event_type,
        source="webhook",
        status="started"
    )
    session.add(sync_log)
    await session.commit()

    try:
        # Process based on event type
        if payload.event_type == "user_created":
            await _handle_user_created(session, payload.data)
        elif payload.event_type == "user_updated":
            await _handle_user_updated(session, payload.data)
        elif payload.event_type == "user_terminated":
            await _handle_user_terminated(session, payload.data)
        elif payload.event_type == "department_updated":
            await _handle_department_updated(session, payload.data)

        sync_log.status = "completed"
        sync_log.completed_at = utc_now()
        sync_log.records_received = 1
        sync_log.records_created = 1 if payload.event_type == "user_created" else 0
        sync_log.records_updated = 1 if payload.event_type != "user_created" else 0

    except Exception as e:
        sync_log.status = "failed"
        sync_log.error_details = str(e)
        sync_log.completed_at = utc_now()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process webhook: {str(e)}"
        )

    await session.commit()

    return {"status": "processed", "event_type": payload.event_type}


async def _handle_user_created(session: AsyncSession, data: dict):
    """Handle user_created event from HR system."""
    from app.models.integrations import HRUserMapping
    from app.models.user import User
    from sqlalchemy import select

    hr_employee_id = data.get("employee_id")
    if not hr_employee_id:
        return

    # Check if mapping exists
    result = await session.execute(
        select(HRUserMapping).where(HRUserMapping.hr_employee_id == hr_employee_id)
    )
    if result.scalar_one_or_none():
        return  # Already mapped

    # Create user
    phone = data.get("phone")
    if not phone:
        return

    # Check if user exists
    result = await session.execute(
        select(User).where(User.phone == phone)
    )
    existing_user = result.scalar_one_or_none()

    if existing_user:
        # Create mapping
        mapping = HRUserMapping(
            user_id=existing_user.id,
            hr_employee_id=hr_employee_id,
            hr_department_id=data.get("department_id"),
            hr_position_id=data.get("position_id")
        )
        session.add(mapping)
    else:
        # Create new user
        new_user = User(
            phone=phone,
            first_name=data.get("first_name", ""),
            last_name=data.get("last_name", ""),
            middle_name=data.get("middle_name"),
            position=data.get("position_name"),
            store_id=data.get("store_id")
        )
        session.add(new_user)
        await session.flush()

        # Create mapping
        mapping = HRUserMapping(
            user_id=new_user.id,
            hr_employee_id=hr_employee_id,
            hr_department_id=data.get("department_id"),
            hr_position_id=data.get("position_id")
        )
        session.add(mapping)


async def _handle_user_updated(session: AsyncSession, data: dict):
    """Handle user_updated event from HR system."""
    from app.models.integrations import HRUserMapping
    from app.models.user import User
    from sqlalchemy import select

    hr_employee_id = data.get("employee_id")
    if not hr_employee_id:
        return

    result = await session.execute(
        select(HRUserMapping).where(HRUserMapping.hr_employee_id == hr_employee_id)
    )
    mapping = result.scalar_one_or_none()

    if not mapping:
        return

    # Update user
    result = await session.execute(
        select(User).where(User.id == mapping.user_id)
    )
    user = result.scalar_one_or_none()

    if user:
        if "first_name" in data:
            user.first_name = data["first_name"]
        if "last_name" in data:
            user.last_name = data["last_name"]
        if "position_name" in data:
            user.position = data["position_name"]
        if "store_id" in data:
            user.store_id = data["store_id"]

        user.updated_at = utc_now()

    # Update mapping
    if "department_id" in data:
        mapping.hr_department_id = data["department_id"]
    if "position_id" in data:
        mapping.hr_position_id = data["position_id"]
    mapping.last_synced_at = utc_now()


async def _handle_user_terminated(session: AsyncSession, data: dict):
    """Handle user_terminated event from HR system."""
    from app.models.integrations import HRUserMapping
    from app.models.user import User, UserStatus
    from sqlalchemy import select

    hr_employee_id = data.get("employee_id")
    if not hr_employee_id:
        return

    result = await session.execute(
        select(HRUserMapping).where(HRUserMapping.hr_employee_id == hr_employee_id)
    )
    mapping = result.scalar_one_or_none()

    if not mapping:
        return

    # Deactivate user
    result = await session.execute(
        select(User).where(User.id == mapping.user_id)
    )
    user = result.scalar_one_or_none()

    if user:
        user.status = UserStatus.INACTIVE
        user.updated_at = utc_now()

    mapping.sync_status = "inactive"
    mapping.last_synced_at = utc_now()


async def _handle_department_updated(session: AsyncSession, data: dict):
    """Handle department_updated event from HR system."""
    from app.models.integrations import HRDepartmentMapping
    from sqlalchemy import select

    hr_department_id = data.get("department_id")
    if not hr_department_id:
        return

    result = await session.execute(
        select(HRDepartmentMapping).where(
            HRDepartmentMapping.hr_department_id == hr_department_id
        )
    )
    mapping = result.scalar_one_or_none()

    if mapping:
        mapping.hr_department_name = data.get("name", mapping.hr_department_name)
        mapping.hr_parent_id = data.get("parent_id", mapping.hr_parent_id)
        mapping.updated_at = utc_now()
    else:
        mapping = HRDepartmentMapping(
            hr_department_id=hr_department_id,
            hr_department_name=data.get("name", "Unknown"),
            hr_parent_id=data.get("parent_id")
        )
        session.add(mapping)


# ============ HR Admin Endpoints ============

@router.get(
    "/admin/hr/sync-logs",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN]))]
)
async def list_hr_sync_logs(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    status: Optional[str] = None,
    session: AsyncSession = Depends(get_session)
):
    """List HR sync logs (admin)."""
    from sqlalchemy import select, func, and_
    from app.models.integrations import HRSyncLog

    # Build query
    conditions = []
    if status:
        conditions.append(HRSyncLog.status == status)

    # Count
    count_query = select(func.count(HRSyncLog.id))
    if conditions:
        count_query = count_query.where(and_(*conditions))
    count_result = await session.execute(count_query)
    total = count_result.scalar()

    # Get logs
    query = select(HRSyncLog).order_by(HRSyncLog.started_at.desc())
    if conditions:
        query = query.where(and_(*conditions))
    query = query.offset(skip).limit(limit)

    result = await session.execute(query)
    logs = result.scalars().all()

    return {
        "items": [
            {
                "id": log.id,
                "sync_type": log.sync_type,
                "source": log.source,
                "status": log.status,
                "records_received": log.records_received,
                "records_created": log.records_created,
                "records_updated": log.records_updated,
                "records_failed": log.records_failed,
                "started_at": log.started_at,
                "completed_at": log.completed_at,
                "error_details": log.error_details
            }
            for log in logs
        ],
        "total": total,
        "skip": skip,
        "limit": limit
    }


@router.post(
    "/admin/hr/sync",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN]))]
)
async def trigger_hr_sync(
    sync_type: str = Query("full", regex="^(users|departments|positions|full)$"),
    session: AsyncSession = Depends(get_session)
):
    """Trigger manual HR sync (admin)."""
    from app.models.integrations import HRSyncLog

    sync_log = HRSyncLog(
        sync_type=sync_type,
        source="manual",
        status="started"
    )
    session.add(sync_log)
    await session.commit()

    # In production, this would call the HR API
    # For now, just return the log ID
    return {
        "message": f"HR sync '{sync_type}' triggered",
        "sync_log_id": sync_log.id
    }
