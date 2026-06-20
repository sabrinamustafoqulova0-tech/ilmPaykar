"""
GDPR endpoints - data protection compliance.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.gdpr import GDPRRequestType, ConsentType
from app.services.gdpr_service import GDPRService
from app.schemas.gdpr import (
    GDPRRequestCreate, GDPRRequestResponse, GDPRRequestDetail,
    GDPRRequestAssign, GDPRIdentityVerify,
    ConsentUpdate, ConsentResponse, ConsentBatchUpdate, UserConsentsResponse,
    DataExportResponse, DataDeletionResponse,
    RetentionPolicyCreate, RetentionPolicyResponse, RetentionRunResponse,
    ProcessingLogResponse, GDPRStatsResponse
)
from app.schemas.common import MessageResponse

router = APIRouter()


def get_service(session: AsyncSession = Depends(get_session)) -> GDPRService:
    return GDPRService(session)


# ============ User GDPR Requests ============

@router.post("/requests", response_model=GDPRRequestResponse, status_code=status.HTTP_201_CREATED)
async def create_request(
    data: GDPRRequestCreate,
    request: Request,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Create GDPR data request (export, delete, etc.)."""
    gdpr_request = await service.create_request(
        user_id=current_user.id,
        request_type=data.request_type,
        reason=data.reason,
        specific_data=data.specific_data,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent")
    )
    return GDPRRequestResponse.model_validate(gdpr_request)


@router.get("/requests/me", response_model=List[GDPRRequestResponse])
async def get_my_requests(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get my GDPR requests."""
    requests = await service.get_user_requests(current_user.id, skip=skip, limit=limit)
    return [GDPRRequestResponse.model_validate(r) for r in requests]


@router.get("/requests/{request_id}", response_model=GDPRRequestDetail)
async def get_request(
    request_id: int,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get GDPR request details."""
    gdpr_request = await service.get_request(request_id)
    if not gdpr_request:
        raise HTTPException(status_code=404, detail="Запрос не найден")

    # Users can only see their own requests
    if gdpr_request.user_id != current_user.id:
        # Check if admin
        is_admin = any(r.name in [SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN]
                       for r in (current_user.roles or []))
        if not is_admin:
            raise HTTPException(status_code=403, detail="Доступ запрещён")

    return GDPRRequestDetail.model_validate(gdpr_request)


# ============ User Consents ============

@router.get("/consents/me", response_model=UserConsentsResponse)
async def get_my_consents(
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get my consent records."""
    consents = await service.get_user_consents(current_user.id)
    return UserConsentsResponse(
        user_id=current_user.id,
        consents=[ConsentResponse.model_validate(c) for c in consents]
    )


@router.post("/consents/me", response_model=ConsentResponse)
async def update_consent(
    data: ConsentUpdate,
    request: Request,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Grant or revoke consent."""
    if data.granted:
        consent = await service.grant_consent(
            user_id=current_user.id,
            consent_type=data.consent_type,
            version=data.version,
            source="api",
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent")
        )
    else:
        consent = await service.revoke_consent(
            user_id=current_user.id,
            consent_type=data.consent_type
        )
        if not consent:
            raise HTTPException(status_code=404, detail="Согласие не найдено")

    return ConsentResponse.model_validate(consent)


@router.post("/consents/me/batch", response_model=List[ConsentResponse])
async def batch_update_consents(
    data: ConsentBatchUpdate,
    request: Request,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Update multiple consents at once."""
    results = []
    for consent_data in data.consents:
        if consent_data.granted:
            consent = await service.grant_consent(
                user_id=current_user.id,
                consent_type=consent_data.consent_type,
                version=consent_data.version,
                source="api",
                ip_address=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent")
            )
        else:
            consent = await service.revoke_consent(
                user_id=current_user.id,
                consent_type=consent_data.consent_type
            )
        if consent:
            results.append(ConsentResponse.model_validate(consent))
    return results


@router.get("/consents/check/{consent_type}", response_model=dict)
async def check_consent(
    consent_type: ConsentType,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(get_current_user_required),
):
    """Check if specific consent is granted."""
    has_consent = await service.check_consent(current_user.id, consent_type)
    return {"consent_type": consent_type.value, "granted": has_consent}


# ============ Admin: Request Management ============

@router.get("/admin/requests", response_model=List[GDPRRequestDetail])
async def list_pending_requests(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN)),
):
    """List pending GDPR requests (admin)."""
    requests = await service.get_pending_requests(skip=skip, limit=limit)
    return [GDPRRequestDetail.model_validate(r) for r in requests]


@router.post("/admin/requests/{request_id}/assign", response_model=GDPRRequestDetail)
async def assign_request(
    request_id: int,
    data: GDPRRequestAssign,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN)),
):
    """Assign request to admin for processing."""
    gdpr_request = await service.assign_request(request_id, data.assigned_to)
    if not gdpr_request:
        raise HTTPException(status_code=404, detail="Запрос не найден")
    return GDPRRequestDetail.model_validate(gdpr_request)


@router.post("/admin/requests/{request_id}/verify", response_model=GDPRRequestDetail)
async def verify_identity(
    request_id: int,
    data: GDPRIdentityVerify,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN)),
):
    """Verify user identity for GDPR request."""
    gdpr_request = await service.verify_identity(
        request_id,
        verified_by=current_user.id,
        verification_method=data.verification_method
    )
    if not gdpr_request:
        raise HTTPException(status_code=404, detail="Запрос не найден")
    return GDPRRequestDetail.model_validate(gdpr_request)


@router.post("/admin/requests/{request_id}/export", response_model=DataExportResponse)
async def execute_export(
    request_id: int,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN)),
):
    """Execute data export for GDPR request."""
    try:
        data = await service.export_user_data(request_id, performed_by=current_user.id)
        return DataExportResponse(**data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/admin/requests/{request_id}/delete", response_model=DataDeletionResponse)
async def execute_deletion(
    request_id: int,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Execute data deletion for GDPR request (sys_admin only)."""
    try:
        result = await service.delete_user_data(request_id, performed_by=current_user.id)
        return DataDeletionResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ============ Admin: Retention Policies ============

@router.get("/admin/retention", response_model=List[RetentionPolicyResponse])
async def list_retention_policies(
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """List data retention policies."""
    policies = await service.get_retention_policies()
    return [RetentionPolicyResponse.model_validate(p) for p in policies]


@router.post("/admin/retention", response_model=RetentionPolicyResponse, status_code=status.HTTP_201_CREATED)
async def create_retention_policy(
    data: RetentionPolicyCreate,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Create data retention policy."""
    policy = await service.create_retention_policy(**data.model_dump())
    return RetentionPolicyResponse.model_validate(policy)


@router.post("/admin/retention/{policy_id}/run", response_model=RetentionRunResponse)
async def run_retention_policy(
    policy_id: int,
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Run retention policy manually."""
    try:
        result = await service.run_retention_policy(policy_id)
        return RetentionRunResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ============ Admin: Processing Logs ============

@router.get("/admin/logs", response_model=List[ProcessingLogResponse])
async def get_processing_logs(
    user_id: Optional[int] = None,
    action: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Get data processing logs for audit."""
    logs = await service.get_processing_logs(
        user_id=user_id,
        action=action,
        skip=skip,
        limit=limit
    )
    return [ProcessingLogResponse.model_validate(log) for log in logs]


# ============ Statistics ============

@router.get("/admin/stats", response_model=GDPRStatsResponse)
async def get_stats(
    service: GDPRService = Depends(get_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN)),
):
    """Get GDPR compliance statistics."""
    stats = await service.get_stats()
    return GDPRStatsResponse(**stats)
