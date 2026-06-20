"""
Export Center endpoints - templates, jobs, schedules.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
import json

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.export import ExportType, ExportFormat, JobStatus
from app.services.export_service import ExportService
from app.schemas.export import (
    ExportTemplateCreate, ExportTemplateUpdate, ExportTemplateRead,
    ExportJobCreate, ExportJobRead,
    ExportScheduleCreate, ExportScheduleUpdate, ExportScheduleRead,
    ExportRecipientCreate, ExportRecipientRead,
    QuickExportRequest, ExportTypeInfo, ExportStats, ExportColumnRead
)
from app.schemas.common import MessageResponse

router = APIRouter()


def get_export_service(session: AsyncSession = Depends(get_session)) -> ExportService:
    return ExportService(session)


# ============ Export Types ============

@router.get("/types", response_model=list[dict])
async def list_export_types(
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get available export types."""
    return export_service.get_export_types()


@router.get("/types/{export_type}/columns", response_model=list[ExportColumnRead])
async def get_export_columns(
    export_type: ExportType,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get available columns for export type."""
    columns = await export_service.get_columns_for_type(export_type)
    return [ExportColumnRead(**c) for c in columns]


# ============ Templates ============

@router.get("/templates", response_model=list[ExportTemplateRead])
async def list_templates(
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
    export_type: Optional[ExportType] = None,
    include_public: bool = True,
):
    """Get export templates."""
    templates = await export_service.get_templates(
        user_id=current_user.id,
        export_type=export_type,
        include_public=include_public
    )

    result = []
    for t in templates:
        result.append(ExportTemplateRead(
            id=t.id,
            name=t.name,
            description=t.description,
            export_type=t.export_type,
            default_format=t.default_format,
            filters=json.loads(t.filters_json) if t.filters_json else None,
            columns=json.loads(t.columns_json) if t.columns_json else None,
            sort_by=t.sort_by,
            sort_desc=t.sort_desc,
            is_public=t.is_public,
            is_active=t.is_active,
            created_by=t.created_by,
            created_at=t.created_at,
            updated_at=t.updated_at
        ))

    return result


@router.post("/templates", response_model=ExportTemplateRead, status_code=status.HTTP_201_CREATED)
async def create_template(
    data: ExportTemplateCreate,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Create export template."""
    template = await export_service.create_template(
        user_id=current_user.id,
        name=data.name,
        export_type=data.export_type,
        default_format=data.default_format,
        description=data.description,
        filters=data.filters,
        columns=data.columns,
        sort_by=data.sort_by,
        sort_desc=data.sort_desc,
        is_public=data.is_public
    )

    return ExportTemplateRead(
        id=template.id,
        name=template.name,
        description=template.description,
        export_type=template.export_type,
        default_format=template.default_format,
        filters=json.loads(template.filters_json) if template.filters_json else None,
        columns=json.loads(template.columns_json) if template.columns_json else None,
        sort_by=template.sort_by,
        sort_desc=template.sort_desc,
        is_public=template.is_public,
        is_active=template.is_active,
        created_by=template.created_by,
        created_at=template.created_at,
        updated_at=template.updated_at
    )


@router.get("/templates/{template_id}", response_model=ExportTemplateRead)
async def get_template(
    template_id: int,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get template details."""
    template = await export_service.get_template(template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Шаблон не найден")

    # Check access
    if not template.is_public and template.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа к шаблону")

    return ExportTemplateRead(
        id=template.id,
        name=template.name,
        description=template.description,
        export_type=template.export_type,
        default_format=template.default_format,
        filters=json.loads(template.filters_json) if template.filters_json else None,
        columns=json.loads(template.columns_json) if template.columns_json else None,
        sort_by=template.sort_by,
        sort_desc=template.sort_desc,
        is_public=template.is_public,
        is_active=template.is_active,
        created_by=template.created_by,
        created_at=template.created_at,
        updated_at=template.updated_at
    )


@router.patch("/templates/{template_id}", response_model=ExportTemplateRead)
async def update_template(
    template_id: int,
    data: ExportTemplateUpdate,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Update template."""
    template = await export_service.update_template(
        template_id=template_id,
        user_id=current_user.id,
        **data.model_dump(exclude_unset=True)
    )

    if not template:
        raise HTTPException(status_code=404, detail="Шаблон не найден или нет доступа")

    return ExportTemplateRead(
        id=template.id,
        name=template.name,
        description=template.description,
        export_type=template.export_type,
        default_format=template.default_format,
        filters=json.loads(template.filters_json) if template.filters_json else None,
        columns=json.loads(template.columns_json) if template.columns_json else None,
        sort_by=template.sort_by,
        sort_desc=template.sort_desc,
        is_public=template.is_public,
        is_active=template.is_active,
        created_by=template.created_by,
        created_at=template.created_at,
        updated_at=template.updated_at
    )


@router.delete("/templates/{template_id}", response_model=MessageResponse)
async def delete_template(
    template_id: int,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Delete template."""
    success = await export_service.delete_template(template_id, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Шаблон не найден или нет доступа")

    return MessageResponse(success=True, message="Шаблон удалён")


# ============ Jobs ============

@router.get("/jobs", response_model=list[ExportJobRead])
async def list_jobs(
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
    status_filter: Optional[JobStatus] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get export jobs history."""
    jobs = await export_service.get_user_jobs(
        user_id=current_user.id,
        status=status_filter,
        limit=limit,
        offset=offset
    )

    return [ExportJobRead.model_validate(j) for j in jobs]


@router.post("/jobs", response_model=ExportJobRead, status_code=status.HTTP_201_CREATED)
async def create_job(
    data: ExportJobCreate,
    background_tasks: BackgroundTasks,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Create and start export job."""
    job = await export_service.create_job(
        user_id=current_user.id,
        export_type=data.export_type,
        export_format=data.export_format,
        template_id=data.template_id,
        filters=data.filters,
        columns=data.columns
    )

    # Start processing in background
    background_tasks.add_task(export_service.process_job, job.id)

    return ExportJobRead.model_validate(job)


@router.post("/quick", response_model=ExportJobRead, status_code=status.HTTP_201_CREATED)
async def quick_export(
    data: QuickExportRequest,
    background_tasks: BackgroundTasks,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Quick export without saving template."""
    filters = data.filters or {}
    if data.date_from:
        filters['date_from'] = data.date_from.isoformat()
    if data.date_to:
        filters['date_to'] = data.date_to.isoformat()

    job = await export_service.create_job(
        user_id=current_user.id,
        export_type=data.export_type,
        export_format=data.export_format,
        filters=filters,
        columns=data.columns
    )

    # Start processing in background
    background_tasks.add_task(export_service.process_job, job.id)

    return ExportJobRead.model_validate(job)


@router.get("/jobs/{job_id}", response_model=ExportJobRead)
async def get_job(
    job_id: int,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get job status and details."""
    job = await export_service.get_job(job_id)
    if not job or job.created_by != current_user.id:
        raise HTTPException(status_code=404, detail="Задание не найдено")

    return ExportJobRead.model_validate(job)


@router.post("/jobs/{job_id}/cancel", response_model=MessageResponse)
async def cancel_job(
    job_id: int,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Cancel pending job."""
    success = await export_service.cancel_job(job_id, current_user.id)
    if not success:
        raise HTTPException(status_code=400, detail="Невозможно отменить задание")

    return MessageResponse(success=True, message="Задание отменено")


@router.get("/jobs/{job_id}/download")
async def download_job(
    job_id: int,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get download URL for completed job."""
    job = await export_service.get_job(job_id)
    if not job or job.created_by != current_user.id:
        raise HTTPException(status_code=404, detail="Задание не найдено")

    if job.status != JobStatus.COMPLETED or not job.file_url:
        raise HTTPException(status_code=400, detail="Файл не готов")

    # Check expiration
    if job.expires_at and job.expires_at < utc_now():
        raise HTTPException(status_code=410, detail="Файл истёк")

    return {
        "file_url": job.file_url,
        "file_name": job.file_name,
        "file_size": job.file_size,
        "expires_at": job.expires_at
    }


# ============ Schedules ============

@router.get("/schedules", response_model=list[ExportScheduleRead])
async def list_schedules(
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
    active_only: bool = True,
):
    """Get export schedules."""
    schedules = await export_service.get_user_schedules(
        user_id=current_user.id,
        active_only=active_only
    )

    return [ExportScheduleRead(**s) for s in schedules]


@router.post("/schedules", response_model=ExportScheduleRead, status_code=status.HTTP_201_CREATED)
async def create_schedule(
    data: ExportScheduleCreate,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Create export schedule."""
    # Verify template exists and is accessible
    template = await export_service.get_template(data.template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Шаблон не найден")
    if not template.is_public and template.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа к шаблону")

    recipients = [r.model_dump() for r in data.recipients] if data.recipients else []

    schedule = await export_service.create_schedule(
        user_id=current_user.id,
        name=data.name,
        template_id=data.template_id,
        frequency=data.frequency,
        export_format=data.export_format,
        day_of_week=data.day_of_week,
        day_of_month=data.day_of_month,
        hour=data.hour,
        minute=data.minute,
        timezone=data.timezone,
        send_email=data.send_email,
        email_subject=data.email_subject,
        recipients=recipients
    )

    schedule_data = await export_service.get_schedule(schedule.id)
    return ExportScheduleRead(**schedule_data)


@router.get("/schedules/{schedule_id}", response_model=ExportScheduleRead)
async def get_schedule(
    schedule_id: int,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get schedule details."""
    schedule_data = await export_service.get_schedule(schedule_id)
    if not schedule_data or schedule_data['created_by'] != current_user.id:
        raise HTTPException(status_code=404, detail="Расписание не найдено")

    return ExportScheduleRead(**schedule_data)


@router.patch("/schedules/{schedule_id}", response_model=ExportScheduleRead)
async def update_schedule(
    schedule_id: int,
    data: ExportScheduleUpdate,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Update schedule."""
    schedule = await export_service.update_schedule(
        schedule_id=schedule_id,
        user_id=current_user.id,
        **data.model_dump(exclude_unset=True)
    )

    if not schedule:
        raise HTTPException(status_code=404, detail="Расписание не найдено")

    schedule_data = await export_service.get_schedule(schedule.id)
    return ExportScheduleRead(**schedule_data)


@router.delete("/schedules/{schedule_id}", response_model=MessageResponse)
async def delete_schedule(
    schedule_id: int,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Delete schedule."""
    success = await export_service.delete_schedule(schedule_id, current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Расписание не найдено")

    return MessageResponse(success=True, message="Расписание удалено")


@router.post("/schedules/{schedule_id}/recipients", response_model=ExportRecipientRead)
async def add_recipient(
    schedule_id: int,
    data: ExportRecipientCreate,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Add recipient to schedule."""
    recipient = await export_service.add_recipient(
        schedule_id=schedule_id,
        user_id=current_user.id,
        email=data.email,
        name=data.name,
        recipient_user_id=data.user_id
    )

    if not recipient:
        raise HTTPException(status_code=404, detail="Расписание не найдено")

    return ExportRecipientRead.model_validate(recipient)


@router.delete("/schedules/{schedule_id}/recipients/{recipient_id}", response_model=MessageResponse)
async def remove_recipient(
    schedule_id: int,
    recipient_id: int,
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Remove recipient from schedule."""
    success = await export_service.remove_recipient(
        schedule_id=schedule_id,
        recipient_id=recipient_id,
        user_id=current_user.id
    )

    if not success:
        raise HTTPException(status_code=404, detail="Получатель не найден")

    return MessageResponse(success=True, message="Получатель удалён")


# ============ Stats ============

@router.get("/stats", response_model=ExportStats)
async def get_stats(
    export_service: ExportService = Depends(get_export_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """Get export statistics."""
    stats = await export_service.get_stats(current_user.id)
    return ExportStats(**stats)


# Import datetime for download endpoint
from datetime import datetime
