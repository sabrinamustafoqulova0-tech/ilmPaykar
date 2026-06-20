"""
Extended Certificate API endpoints - badges, sharing, showcase, renewal.
"""

from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.core.deps import get_db, get_current_user, require_role
from app.models.user import User
from app.services.certificate_extended_service import CertificateExtendedService
from app.services.certificate_service import certificate_service
from app.schemas.certificate_extended import (
    BadgeCreate, BadgeUpdate, BadgeResponse, BadgeListResponse,
    UserBadgeResponse, AwardBadgeRequest, RevokeBadgeRequest,
    BadgeCategory, BadgeLevel,
    ShareCreateRequest, ShareResponse, SharedCertificateView, SharePlatform,
    RenewalRequestCreate, RenewalRequestProcess, RenewalRequestResponse,
    RenewalRequestListResponse, RenewalStatus,
    ShowcaseUpdateRequest, ShowcaseResponse, ShowcaseContentResponse,
    AddToShowcaseRequest, ShowcaseCertificateItem, ShowcaseBadgeItem,
    CertificateGroupCreate, CertificateGroupResponse,
    BadgeStats, SharingStats, ExtendedCertificateStats,
)
from app.schemas.common import MessageResponse

router = APIRouter()


def get_service(db: AsyncSession = Depends(get_db)) -> CertificateExtendedService:
    return CertificateExtendedService(db)


# ============ Badges - Admin ============

@router.post(
    "/badges",
    response_model=BadgeResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def create_badge(
    data: BadgeCreate,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Create a new badge (admin)."""
    badge = await service.create_badge(
        name_ru=data.name_ru,
        name_tj=data.name_tj,
        category=data.category,
        level=data.level,
        created_by=current_user.id,
        description_ru=data.description_ru,
        description_tj=data.description_tj,
        icon_url=data.icon_url,
        color=data.color,
        criteria=data.criteria,
        points_value=data.points_value,
        max_recipients=data.max_recipients,
        is_auto_award=data.is_auto_award,
    )

    return BadgeResponse(
        id=badge.id,
        name_ru=badge.name_ru,
        name_tj=badge.name_tj,
        description_ru=badge.description_ru,
        description_tj=badge.description_tj,
        category=badge.category.value,
        level=badge.level.value,
        icon_url=badge.icon_url,
        color=badge.color,
        points_value=badge.points_value,
        max_recipients=badge.max_recipients,
        current_recipients=badge.current_recipients,
        is_active=badge.is_active,
        is_auto_award=badge.is_auto_award,
        created_at=badge.created_at,
    )


@router.get("/badges", response_model=BadgeListResponse)
async def get_badges(
    category: Optional[BadgeCategory] = None,
    level: Optional[BadgeLevel] = None,
    is_active: bool = True,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: CertificateExtendedService = Depends(get_service),
):
    """Get all badges."""
    badges, total = await service.get_badges(
        category=category,
        level=level,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )

    items = [
        BadgeResponse(
            id=b.id,
            name_ru=b.name_ru,
            name_tj=b.name_tj,
            description_ru=b.description_ru,
            description_tj=b.description_tj,
            category=b.category.value,
            level=b.level.value,
            icon_url=b.icon_url,
            color=b.color,
            points_value=b.points_value,
            max_recipients=b.max_recipients,
            current_recipients=b.current_recipients,
            is_active=b.is_active,
            is_auto_award=b.is_auto_award,
            created_at=b.created_at,
        )
        for b in badges
    ]

    return BadgeListResponse(items=items, total=total)


@router.get("/badges/{badge_id}", response_model=BadgeResponse)
async def get_badge(
    badge_id: int,
    service: CertificateExtendedService = Depends(get_service),
):
    """Get badge by ID."""
    badge = await service.get_badge(badge_id)
    if not badge:
        raise HTTPException(status_code=404, detail="Бейдж не найден")

    return BadgeResponse(
        id=badge.id,
        name_ru=badge.name_ru,
        name_tj=badge.name_tj,
        description_ru=badge.description_ru,
        description_tj=badge.description_tj,
        category=badge.category.value,
        level=badge.level.value,
        icon_url=badge.icon_url,
        color=badge.color,
        points_value=badge.points_value,
        max_recipients=badge.max_recipients,
        current_recipients=badge.current_recipients,
        is_active=badge.is_active,
        is_auto_award=badge.is_auto_award,
        created_at=badge.created_at,
    )


@router.post(
    "/badges/award",
    response_model=MessageResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def award_badge(
    data: AwardBadgeRequest,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Award a badge to a user (admin)."""
    user_badge = await service.award_badge(
        user_id=data.user_id,
        badge_id=data.badge_id,
        awarded_by=current_user.id,
        reason=data.reason,
    )

    if not user_badge:
        raise HTTPException(
            status_code=400,
            detail="Не удалось выдать бейдж. Возможно, пользователь уже имеет этот бейдж."
        )

    return MessageResponse(success=True, message="Бейдж выдан")


@router.post(
    "/badges/user/{user_badge_id}/revoke",
    response_model=MessageResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def revoke_badge(
    user_badge_id: int,
    data: RevokeBadgeRequest,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Revoke a badge from a user (admin)."""
    user_badge = await service.revoke_badge(
        user_badge_id=user_badge_id,
        revoked_by=current_user.id,
        reason=data.reason,
    )

    if not user_badge:
        raise HTTPException(status_code=404, detail="Бейдж не найден")

    return MessageResponse(success=True, message="Бейдж отозван")


# ============ Badges - User ============

@router.get("/badges/me", response_model=list[UserBadgeResponse])
async def get_my_badges(
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Get current user's badges."""
    badges = await service.get_user_badges(current_user.id)
    return [UserBadgeResponse(**b) for b in badges]


@router.get(
    "/badges/users/{user_id}",
    response_model=list[UserBadgeResponse],
    dependencies=[Depends(require_role(["sys_admin", "ld_admin", "hr_admin"]))],
)
async def get_user_badges(
    user_id: int,
    include_revoked: bool = False,
    service: CertificateExtendedService = Depends(get_service),
):
    """Get badges for a specific user (admin)."""
    badges = await service.get_user_badges(user_id, include_revoked)
    return [UserBadgeResponse(**b) for b in badges]


# ============ Certificate Sharing ============

@router.post("/share", response_model=ShareResponse)
async def create_share(
    data: ShareCreateRequest,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a shareable link for a certificate."""
    # Verify certificate belongs to user
    cert = await certificate_service.get_certificate_by_id(db, data.certificate_id)
    if not cert:
        raise HTTPException(status_code=404, detail="Сертификат не найден")

    if cert.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    share = await service.create_share(
        certificate_id=data.certificate_id,
        user_id=current_user.id,
        platform=data.platform,
        recipient_email=data.recipient_email,
        recipient_name=data.recipient_name,
        message=data.message,
        expires_days=data.expires_days,
    )

    # Build share URL
    share_url = f"/certificates/shared/{share.share_code}"

    return ShareResponse(
        id=share.id,
        certificate_id=share.certificate_id,
        platform=share.platform.value,
        share_code=share.share_code,
        share_url=share_url,
        view_count=share.view_count,
        expires_at=share.expires_at,
        is_active=share.is_active,
        created_at=share.created_at,
    )


@router.get("/share/me", response_model=list[ShareResponse])
async def get_my_shares(
    limit: int = Query(50, ge=1, le=100),
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Get all shares created by current user."""
    shares = await service.get_user_shares(current_user.id, limit)

    return [
        ShareResponse(
            id=s.id,
            certificate_id=s.certificate_id,
            platform=s.platform.value,
            share_code=s.share_code,
            share_url=f"/certificates/shared/{s.share_code}",
            view_count=s.view_count,
            expires_at=s.expires_at,
            is_active=s.is_active,
            created_at=s.created_at,
        )
        for s in shares
    ]


@router.get("/shared/{share_code}", response_model=SharedCertificateView)
async def view_shared_certificate(
    share_code: str,
    request: Request,
    service: CertificateExtendedService = Depends(get_service),
    db: AsyncSession = Depends(get_db),
):
    """View a shared certificate (public endpoint)."""
    share = await service.get_share_by_code(share_code)
    if not share:
        raise HTTPException(status_code=404, detail="Ссылка недействительна")

    # Check expiration
    from app.utils.datetime_utils import utc_now
    if share.expires_at and share.expires_at < utc_now():
        raise HTTPException(status_code=410, detail="Ссылка истекла")

    # Get certificate
    cert = await certificate_service.get_certificate_by_id(db, share.certificate_id)
    if not cert:
        raise HTTPException(status_code=404, detail="Сертификат не найден")

    # Get holder name
    from sqlmodel import select
    from app.models.user import User
    user_result = await db.execute(
        select(User.full_name).where(User.id == cert.user_id)
    )
    holder_name = user_result.scalar_one_or_none() or "Unknown"

    # Record view
    await service.record_share_view(
        share_id=share.id,
        viewer_ip=request.client.host if request.client else None,
        viewer_user_agent=request.headers.get("user-agent"),
    )

    return SharedCertificateView(
        certificate_number=cert.certificate_number,
        holder_name=holder_name,
        title_ru=cert.title_ru,
        title_tj=cert.title_tj,
        certificate_type=cert.certificate_type,
        issued_at=cert.issued_at,
        valid_until=cert.valid_until,
        is_valid=cert.is_valid,
        share_message=share.message,
    )


@router.delete("/share/{share_id}", response_model=MessageResponse)
async def deactivate_share(
    share_id: int,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Deactivate a share."""
    # Verify ownership: only owner or admin can deactivate
    from sqlmodel import select as sel
    from app.models.certificates_extended import CertificateShare
    result = await db.execute(
        sel(CertificateShare).where(CertificateShare.id == share_id)
    )
    share = result.scalar_one_or_none()
    if not share:
        raise HTTPException(status_code=404, detail="Ссылка не найдена")

    is_admin = current_user.role_code in ("sys_admin", "ld_admin") if hasattr(current_user, 'role_code') else False
    if share.user_id != current_user.id and not is_admin:
        raise HTTPException(status_code=403, detail="Нет доступа к этой ссылке")

    success = await service.deactivate_share(share_id)
    if not success:
        raise HTTPException(status_code=404, detail="Ссылка не найдена")

    return MessageResponse(success=True, message="Ссылка деактивирована")


# ============ Certificate Renewal ============

@router.post("/renewal", response_model=RenewalRequestResponse)
async def request_renewal(
    data: RenewalRequestCreate,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Request certificate renewal."""
    # Verify certificate belongs to user
    cert = await certificate_service.get_certificate_by_id(db, data.certificate_id)
    if not cert:
        raise HTTPException(status_code=404, detail="Сертификат не найден")

    if cert.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    request = await service.request_renewal(
        certificate_id=data.certificate_id,
        user_id=current_user.id,
        reason=data.reason,
    )

    return RenewalRequestResponse.model_validate(request)


@router.get("/renewal/me", response_model=list[RenewalRequestResponse])
async def get_my_renewals(
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Get current user's renewal requests."""
    requests = await service.get_user_renewal_requests(current_user.id)
    return [RenewalRequestResponse.model_validate(r) for r in requests]


@router.get(
    "/renewal/admin/pending",
    response_model=RenewalRequestListResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def get_pending_renewals(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: CertificateExtendedService = Depends(get_service),
):
    """Get pending renewal requests (admin)."""
    requests, total = await service.get_pending_renewals(limit, offset)

    return RenewalRequestListResponse(
        items=[RenewalRequestResponse.model_validate(r) for r in requests],
        total=total,
    )


@router.post(
    "/renewal/admin/{request_id}/process",
    response_model=RenewalRequestResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def process_renewal(
    request_id: int,
    data: RenewalRequestProcess,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Process a renewal request (admin)."""
    request = await service.process_renewal(
        request_id=request_id,
        status=data.status,
        processed_by=current_user.id,
        notes=data.notes,
        requires_reassessment=data.requires_reassessment,
        requires_course_retake=data.requires_course_retake,
        additional_requirements=data.additional_requirements,
    )

    if not request:
        raise HTTPException(status_code=404, detail="Запрос не найден")

    return RenewalRequestResponse.model_validate(request)


# ============ Certificate Showcase ============

@router.get("/showcase/me", response_model=ShowcaseResponse)
async def get_my_showcase(
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Get or create current user's showcase."""
    showcase = await service.get_or_create_showcase(current_user.id)
    return ShowcaseResponse.model_validate(showcase)


@router.patch("/showcase/me", response_model=ShowcaseResponse)
async def update_my_showcase(
    data: ShowcaseUpdateRequest,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Update current user's showcase settings."""
    showcase = await service.update_showcase(
        user_id=current_user.id,
        is_public=data.is_public,
        display_name=data.display_name,
        bio_ru=data.bio_ru,
        bio_tj=data.bio_tj,
        theme=data.theme,
        primary_color=data.primary_color,
    )

    return ShowcaseResponse.model_validate(showcase)


@router.post("/showcase/me/certificates", response_model=MessageResponse)
async def add_certificate_to_showcase(
    data: AddToShowcaseRequest,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Add a certificate to showcase."""
    if not data.certificate_id:
        raise HTTPException(status_code=400, detail="certificate_id обязателен")

    result = await service.add_certificate_to_showcase(
        user_id=current_user.id,
        certificate_id=data.certificate_id,
        is_featured=data.is_featured,
    )

    if not result:
        raise HTTPException(status_code=400, detail="Сертификат уже добавлен")

    return MessageResponse(success=True, message="Сертификат добавлен в витрину")


@router.delete("/showcase/me/certificates/{certificate_id}", response_model=MessageResponse)
async def remove_certificate_from_showcase(
    certificate_id: int,
    service: CertificateExtendedService = Depends(get_service),
    current_user: User = Depends(get_current_user),
):
    """Remove a certificate from showcase."""
    success = await service.remove_certificate_from_showcase(
        user_id=current_user.id,
        certificate_id=certificate_id,
    )

    if not success:
        raise HTTPException(status_code=404, detail="Сертификат не найден в витрине")

    return MessageResponse(success=True, message="Сертификат удалён из витрины")


@router.get("/showcase/{slug}", response_model=ShowcaseContentResponse)
async def view_public_showcase(
    slug: str,
    service: CertificateExtendedService = Depends(get_service),
):
    """View a public showcase (public endpoint)."""
    showcase = await service.get_showcase_by_slug(slug)
    if not showcase:
        raise HTTPException(status_code=404, detail="Витрина не найдена")

    # Record view
    await service.record_showcase_view(showcase.id)

    # Get content
    content = await service.get_showcase_content(showcase.id)

    return ShowcaseContentResponse(
        showcase=ShowcaseResponse.model_validate(showcase),
        certificates=[ShowcaseCertificateItem(**c) for c in content["certificates"]],
        badges=[ShowcaseBadgeItem(**b) for b in content["badges"]],
    )


# ============ Certificate Groups ============

@router.post(
    "/groups",
    response_model=CertificateGroupResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def create_group(
    data: CertificateGroupCreate,
    service: CertificateExtendedService = Depends(get_service),
):
    """Create a certificate group (admin)."""
    group = await service.create_group(
        name_ru=data.name_ru,
        name_tj=data.name_tj,
        description_ru=data.description_ru,
        description_tj=data.description_tj,
        icon=data.icon,
        color=data.color,
        parent_id=data.parent_id,
    )

    return CertificateGroupResponse.model_validate(group)


@router.get("/groups", response_model=list[CertificateGroupResponse])
async def get_groups(
    parent_id: Optional[int] = None,
    service: CertificateExtendedService = Depends(get_service),
):
    """Get certificate groups."""
    groups = await service.get_groups(parent_id)
    return [CertificateGroupResponse.model_validate(g) for g in groups]


# ============ Statistics ============

@router.get(
    "/stats/extended",
    response_model=ExtendedCertificateStats,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def get_extended_stats(
    service: CertificateExtendedService = Depends(get_service),
    db: AsyncSession = Depends(get_db),
):
    """Get extended certificate statistics (admin)."""
    badge_stats = await service.get_badge_stats()
    sharing_stats = await service.get_sharing_stats()

    # Expiring soon
    expiring = await service.get_expiring_certificates(30)

    # Pending renewals
    _, pending_count = await service.get_pending_renewals(limit=1)

    # Public showcases
    from sqlmodel import select, func
    from app.models.certificate_extended import CertificateShowcase
    showcase_result = await db.execute(
        select(func.count()).where(CertificateShowcase.is_public == True)
    )
    public_showcases = showcase_result.scalar() or 0

    return ExtendedCertificateStats(
        badges=BadgeStats(**badge_stats),
        sharing=SharingStats(**sharing_stats),
        expiring_soon=len(expiring),
        pending_renewals=pending_count,
        public_showcases=public_showcases,
    )


# ============ Expiring Certificates ============

@router.get(
    "/expiring",
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def get_expiring_certificates(
    days: int = Query(30, ge=1, le=365),
    service: CertificateExtendedService = Depends(get_service),
):
    """Get certificates expiring within N days (admin)."""
    certificates = await service.get_expiring_certificates(days)

    return [
        {
            "id": c.id,
            "certificate_number": c.certificate_number,
            "user_id": c.user_id,
            "title_ru": c.title_ru,
            "valid_until": c.valid_until,
            "days_until_expiry": (c.valid_until - date.today()).days if c.valid_until else None,
        }
        for c in certificates
    ]
