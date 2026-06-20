"""
Certificate API endpoints.
"""

import json
from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from datetime import date

from app.core.deps import get_db, get_current_user, get_current_user_required, require_role
from app.models.user import User
from app.services.certificate_service import certificate_service
from app.services.certificate_pdf_service import certificate_pdf_service
from app.schemas.certificate import (
    CertificateResponse,
    CertificateDetailResponse,
    CertificateListResponse,
    CertificateVerifyResponse,
    CertificateIssueRequest,
    CertificateBulkIssueRequest,
    CertificateBulkIssueResponse,
    CertificateRevokeRequest,
    CertificateStats,
    CertificateType,
    CertificateTemplateCreate,
    CertificateTemplateUpdate,
    CertificateTemplateResponse,
    CertificateTemplateListResponse,
    TemplateType,
    TemplatePreviewRequest,
)
from app.schemas.common import MessageResponse

router = APIRouter()


# ============ User Endpoints ============

@router.get("/me", response_model=CertificateListResponse)
async def get_my_certificates(
    certificate_type: Optional[CertificateType] = None,
    is_valid: Optional[bool] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's certificates."""
    certificates, total = await certificate_service.get_user_certificates(
        db=db,
        user_id=current_user.id,
        certificate_type=certificate_type.value if certificate_type else None,
        is_valid=is_valid,
        limit=limit,
        offset=offset,
    )

    return CertificateListResponse(
        items=[CertificateResponse.model_validate(c) for c in certificates],
        total=total,
    )


@router.get("/me/{certificate_id}", response_model=CertificateResponse)
async def get_my_certificate(
    certificate_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_required),
):
    """Get specific certificate for current user."""
    certificate = await certificate_service.get_certificate_by_id(db, certificate_id)

    if not certificate:
        raise HTTPException(status_code=404, detail="Certificate not found")

    if certificate.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    return CertificateResponse.model_validate(certificate)


@router.get("/me/{certificate_id}/download")
async def download_my_certificate(
    certificate_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_required),
):
    """Download certificate PDF for current user."""
    certificate = await certificate_service.get_certificate_by_id(db, certificate_id)

    if not certificate:
        raise HTTPException(status_code=404, detail="Certificate not found")

    if certificate.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    pdf_bytes = await certificate_service.get_certificate_pdf(db, certificate_id)

    if not pdf_bytes:
        raise HTTPException(status_code=500, detail="Failed to generate PDF")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{certificate.certificate_number}.pdf"'
        },
    )


# ============ Public Verification ============

@router.get("/verify/{certificate_number}", response_model=CertificateVerifyResponse)
async def verify_certificate(
    certificate_number: str,
    code: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Verify a certificate by its number.
    This is a public endpoint for certificate verification.
    """
    result = await certificate_service.verify_certificate(
        db=db,
        certificate_number=certificate_number,
        verification_code=code,
    )

    return CertificateVerifyResponse(**result)


# ============ Template Endpoints (must be before /{certificate_id}) ============

@router.get(
    "/templates",
    response_model=CertificateTemplateListResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def get_templates(
    template_type: Optional[TemplateType] = None,
    is_active: Optional[bool] = True,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Get all certificate templates (admin)."""
    templates, total = await certificate_service.get_templates(
        db=db,
        template_type=template_type.value if template_type else None,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )

    items = []
    for t in templates:
        item = CertificateTemplateResponse(
            id=t.id,
            name_ru=t.name_ru,
            name_tj=t.name_tj,
            description_ru=t.description_ru,
            description_tj=t.description_tj,
            template_type=t.template_type,
            background_url=t.background_url,
            orientation=t.orientation,
            width_mm=t.width_mm,
            height_mm=t.height_mm,
            settings=json.loads(t.settings_json) if t.settings_json else None,
            is_active=t.is_active,
            is_default=t.is_default,
            created_by=t.created_by,
            created_at=t.created_at,
            updated_at=t.updated_at,
        )
        items.append(item)

    return CertificateTemplateListResponse(items=items, total=total)


@router.post(
    "/templates",
    response_model=CertificateTemplateResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def create_template(
    data: CertificateTemplateCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new certificate template (admin)."""
    template = await certificate_service.create_template(
        db=db,
        data=data,
        created_by=current_user.id,
    )

    return CertificateTemplateResponse(
        id=template.id,
        name_ru=template.name_ru,
        name_tj=template.name_tj,
        description_ru=template.description_ru,
        description_tj=template.description_tj,
        template_type=template.template_type,
        background_url=template.background_url,
        orientation=template.orientation,
        width_mm=template.width_mm,
        height_mm=template.height_mm,
        settings=json.loads(template.settings_json) if template.settings_json else None,
        is_active=template.is_active,
        is_default=template.is_default,
        created_by=template.created_by,
        created_at=template.created_at,
        updated_at=template.updated_at,
    )


@router.get(
    "/templates/{template_id}",
    response_model=CertificateTemplateResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def get_template(
    template_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Get certificate template by ID (admin)."""
    template = await certificate_service.get_template_by_id(db, template_id)

    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    return CertificateTemplateResponse(
        id=template.id,
        name_ru=template.name_ru,
        name_tj=template.name_tj,
        description_ru=template.description_ru,
        description_tj=template.description_tj,
        template_type=template.template_type,
        background_url=template.background_url,
        orientation=template.orientation,
        width_mm=template.width_mm,
        height_mm=template.height_mm,
        settings=json.loads(template.settings_json) if template.settings_json else None,
        is_active=template.is_active,
        is_default=template.is_default,
        created_by=template.created_by,
        created_at=template.created_at,
        updated_at=template.updated_at,
    )


@router.patch(
    "/templates/{template_id}",
    response_model=CertificateTemplateResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def update_template(
    template_id: int,
    data: CertificateTemplateUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update certificate template (admin)."""
    template = await certificate_service.update_template(
        db=db,
        template_id=template_id,
        data=data,
        updated_by=current_user.id,
    )

    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    return CertificateTemplateResponse(
        id=template.id,
        name_ru=template.name_ru,
        name_tj=template.name_tj,
        description_ru=template.description_ru,
        description_tj=template.description_tj,
        template_type=template.template_type,
        background_url=template.background_url,
        orientation=template.orientation,
        width_mm=template.width_mm,
        height_mm=template.height_mm,
        settings=json.loads(template.settings_json) if template.settings_json else None,
        is_active=template.is_active,
        is_default=template.is_default,
        created_by=template.created_by,
        created_at=template.created_at,
        updated_at=template.updated_at,
    )


@router.post(
    "/templates/{template_id}/upload-background",
    response_model=CertificateTemplateResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def upload_template_background(
    template_id: int,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload background image for certificate template (admin)."""
    # Validate file type
    allowed_types = ["image/png", "image/jpeg", "image/jpg", "image/webp"]
    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type. Allowed: {', '.join(allowed_types)}"
        )

    # Check file size (max 10MB)
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large. Maximum size is 10MB")

    template = await certificate_service.upload_template_background(
        db=db,
        template_id=template_id,
        file_content=content,
        filename=file.filename,
        content_type=file.content_type,
        updated_by=current_user.id,
    )

    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    return CertificateTemplateResponse(
        id=template.id,
        name_ru=template.name_ru,
        name_tj=template.name_tj,
        description_ru=template.description_ru,
        description_tj=template.description_tj,
        template_type=template.template_type,
        background_url=template.background_url,
        orientation=template.orientation,
        width_mm=template.width_mm,
        height_mm=template.height_mm,
        settings=json.loads(template.settings_json) if template.settings_json else None,
        is_active=template.is_active,
        is_default=template.is_default,
        created_by=template.created_by,
        created_at=template.created_at,
        updated_at=template.updated_at,
    )


@router.delete(
    "/templates/{template_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_role(["sys_admin"]))],
)
async def delete_template(
    template_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Delete (deactivate) certificate template (admin)."""
    success = await certificate_service.delete_template(db, template_id)

    if not success:
        raise HTTPException(status_code=404, detail="Template not found")

    return MessageResponse(success=True, message="Template deactivated")


@router.post(
    "/templates/{template_id}/preview",
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def preview_template(
    template_id: int,
    request: Optional[TemplatePreviewRequest] = None,
    db: AsyncSession = Depends(get_db),
):
    """Generate preview PDF for a template (admin)."""
    template = await certificate_service.get_template_by_id(db, template_id)

    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    # Get template settings
    template_settings = None
    if template.settings_json:
        template_settings = json.loads(template.settings_json)

    # Generate preview
    user_name = request.user_name if request else "Иванов Иван Иванович"
    course_title = request.course_title if request else "Пример курса обучения"
    completion_date_val = request.completion_date if request else date.today()
    valid_until_val = request.valid_until if request else None

    pdf_bytes = certificate_pdf_service.preview_template(
        background_url=template.background_url,
        template_settings=template_settings,
        orientation=template.orientation,
        width_mm=template.width_mm,
        height_mm=template.height_mm,
        user_name=user_name,
        course_title=course_title,
        completion_date=completion_date_val,
        valid_until=valid_until_val,
    )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="template_preview.pdf"'
        },
    )


# ============ Admin Endpoints (static paths first) ============

@router.get(
    "",
    response_model=CertificateListResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def get_all_certificates(
    certificate_type: Optional[CertificateType] = None,
    is_valid: Optional[bool] = None,
    user_id: Optional[int] = None,
    search: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Get all certificates (admin)."""
    certificates, total = await certificate_service.get_all_certificates(
        db=db,
        certificate_type=certificate_type.value if certificate_type else None,
        is_valid=is_valid,
        user_id=user_id,
        search=search,
        limit=limit,
        offset=offset,
    )

    return CertificateListResponse(
        items=[CertificateResponse.model_validate(c) for c in certificates],
        total=total,
    )


@router.post(
    "/issue",
    response_model=CertificateResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def issue_certificate(
    request: CertificateIssueRequest,
    db: AsyncSession = Depends(get_db),
):
    """Issue a new certificate (admin)."""
    certificate = await certificate_service.issue_certificate(
        db=db,
        request=request,
        generate_pdf=request.generate_pdf,
    )

    return CertificateResponse.model_validate(certificate)


@router.post(
    "/issue/bulk",
    response_model=CertificateBulkIssueResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def issue_certificates_bulk(
    request: CertificateBulkIssueRequest,
    db: AsyncSession = Depends(get_db),
):
    """Issue certificates to multiple users (admin)."""
    certificate_numbers, errors = await certificate_service.issue_certificates_bulk(
        db=db,
        user_ids=request.user_ids,
        certificate_type=request.certificate_type,
        reference_type=request.reference_type.value,
        reference_id=request.reference_id,
        title_ru=request.title_ru,
        title_tj=request.title_tj,
        valid_until=request.valid_until,
        template_id=request.template_id,
        generate_pdf=request.generate_pdf,
    )

    return CertificateBulkIssueResponse(
        issued_count=len(certificate_numbers),
        failed_count=len(errors),
        certificate_numbers=certificate_numbers,
        errors=errors,
    )


@router.get(
    "/users/{user_id}",
    response_model=CertificateListResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin", "hr_admin"]))],
)
async def get_user_certificates(
    user_id: int,
    certificate_type: Optional[CertificateType] = None,
    is_valid: Optional[bool] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Get certificates for a specific user (admin)."""
    certificates, total = await certificate_service.get_user_certificates(
        db=db,
        user_id=user_id,
        certificate_type=certificate_type.value if certificate_type else None,
        is_valid=is_valid,
        limit=limit,
        offset=offset,
    )

    return CertificateListResponse(
        items=[CertificateResponse.model_validate(c) for c in certificates],
        total=total,
    )


@router.get(
    "/stats/overview",
    response_model=CertificateStats,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def get_certificate_stats(
    db: AsyncSession = Depends(get_db),
):
    """Get certificate statistics (admin)."""
    return await certificate_service.get_statistics(db)


# ============ Dynamic path routes (/{certificate_id}) MUST be last ============

@router.get(
    "/{certificate_id}",
    response_model=CertificateDetailResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def get_certificate(
    certificate_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Get certificate details (admin)."""
    certificate = await certificate_service.get_certificate_by_id(db, certificate_id)

    if not certificate:
        raise HTTPException(status_code=404, detail="Certificate not found")

    return CertificateDetailResponse.model_validate(certificate)


@router.delete(
    "/{certificate_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def delete_certificate(
    certificate_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Delete a certificate (admin)."""
    success = await certificate_service.delete_certificate(db, certificate_id)

    if not success:
        raise HTTPException(status_code=404, detail="Certificate not found")

    return MessageResponse(success=True, message="Certificate deleted")


@router.post(
    "/{certificate_id}/revoke",
    response_model=CertificateResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def revoke_certificate(
    certificate_id: int,
    request: CertificateRevokeRequest,
    db: AsyncSession = Depends(get_db),
):
    """Revoke a certificate (admin)."""
    certificate = await certificate_service.revoke_certificate(
        db=db,
        certificate_id=certificate_id,
        reason=request.reason,
    )

    if not certificate:
        raise HTTPException(status_code=404, detail="Certificate not found")

    return CertificateResponse.model_validate(certificate)


@router.post(
    "/{certificate_id}/regenerate-pdf",
    response_model=MessageResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def regenerate_certificate_pdf(
    certificate_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Regenerate PDF for a certificate (admin)."""
    pdf_url = await certificate_service.regenerate_pdf(db, certificate_id)

    if not pdf_url:
        raise HTTPException(status_code=404, detail="Certificate not found or PDF generation failed")

    return MessageResponse(
        success=True,
        message=f"PDF regenerated successfully",
    )


@router.get(
    "/{certificate_id}/download",
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def download_certificate_admin(
    certificate_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Download certificate PDF (admin)."""
    certificate = await certificate_service.get_certificate_by_id(db, certificate_id)

    if not certificate:
        raise HTTPException(status_code=404, detail="Certificate not found")

    pdf_bytes = await certificate_service.get_certificate_pdf(db, certificate_id)

    if not pdf_bytes:
        raise HTTPException(status_code=500, detail="Failed to generate PDF")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{certificate.certificate_number}.pdf"'
        },
    )


@router.post(
    "/{certificate_id}/regenerate-pdf-with-template",
    response_model=MessageResponse,
    dependencies=[Depends(require_role(["sys_admin", "ld_admin"]))],
)
async def regenerate_certificate_pdf_with_template(
    certificate_id: int,
    template_id: Optional[int] = Query(None, description="Template ID to use"),
    db: AsyncSession = Depends(get_db),
):
    """Regenerate PDF for a certificate with a specific template (admin)."""
    pdf_url = await certificate_service.regenerate_pdf(
        db=db,
        certificate_id=certificate_id,
        template_id=template_id,
    )

    if not pdf_url:
        raise HTTPException(status_code=404, detail="Certificate not found or PDF generation failed")

    return MessageResponse(
        success=True,
        message="PDF regenerated successfully with new template",
    )
