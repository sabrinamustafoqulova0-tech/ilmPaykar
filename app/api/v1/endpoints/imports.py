"""
Import endpoints - Excel import for employees.
"""

import json
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func
from typing import Optional
import io

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.import_history import ImportHistory, ImportStatus
from app.services.import_service import ImportService
from app.schemas.import_schema import (
    ValidationResult,
    ImportHistoryRead,
    ImportHistoryDetail,
    ImportResponse,
    ImportErrorDetail,
)
from app.schemas.common import PaginatedResponse

router = APIRouter()


def get_import_service(session: AsyncSession = Depends(get_session)) -> ImportService:
    return ImportService(session)


@router.post("/employees/validate", response_model=ValidationResult)
async def validate_employee_import(
    file: UploadFile = File(...),
    import_service: ImportService = Depends(get_import_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """
    Validate Excel file before import.
    Returns validation result with errors and statistics.
    """
    # Check file type
    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Поддерживаются только файлы Excel (.xlsx, .xls)"
        )

    # Check file size (max 50MB)
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл слишком большой (максимум 50MB)"
        )

    is_valid, errors, stats = await import_service.validate_excel(content, file.filename)

    # Split errors and warnings
    error_list = [ImportErrorDetail(**e.model_dump()) for e in errors if e.severity == "error"]
    warning_list = [ImportErrorDetail(**e.model_dump()) for e in errors if e.severity == "warning"]

    return ValidationResult(
        is_valid=is_valid,
        total_rows=stats["total_rows"],
        valid_rows=stats["valid_rows"],
        duplicate_phones=stats["duplicate_phones"],
        duplicate_codes=stats["duplicate_codes"],
        missing_required=stats["missing_required"],
        errors=error_list,
        warnings=warning_list
    )


@router.post("/employees", response_model=ImportResponse)
async def import_employees(
    file: UploadFile = File(...),
    skip_duplicates: bool = Query(True, description="Пропускать дубликаты"),
    import_service: ImportService = Depends(get_import_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """
    Import employees from Excel file.
    """
    # Check file type
    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Поддерживаются только файлы Excel (.xlsx, .xls)"
        )

    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл слишком большой (максимум 50MB)"
        )

    import_record = await import_service.import_employees(
        file_content=content,
        file_name=file.filename,
        user_id=current_user.id,
        skip_duplicates=skip_duplicates
    )

    # Parse errors
    errors = []
    if import_record.errors_json:
        errors = [ImportErrorDetail(**e) for e in json.loads(import_record.errors_json)]

    success = import_record.status in [ImportStatus.COMPLETED, ImportStatus.PARTIAL]
    message = {
        ImportStatus.COMPLETED: "Импорт успешно завершён",
        ImportStatus.PARTIAL: "Импорт завершён с ошибками",
        ImportStatus.FAILED: "Импорт не удался",
    }.get(import_record.status, "Неизвестный статус")

    return ImportResponse(
        success=success,
        message=message,
        import_id=import_record.id,
        total_rows=import_record.total_rows,
        success_count=import_record.success_count,
        error_count=import_record.error_count,
        skip_count=import_record.skip_count,
        errors=errors[:50]  # Limit errors in response
    )


@router.get("/template")
async def download_template(
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN
    )),
    session: AsyncSession = Depends(get_session),
):
    """
    Download Excel template for employee import.
    """
    import_service = ImportService(session)
    template_bytes = import_service.generate_template()

    return StreamingResponse(
        io.BytesIO(template_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename=employee_import_template.xlsx"
        }
    )


@router.get("/history", response_model=PaginatedResponse[ImportHistoryRead])
async def list_import_history(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN
    )),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: Optional[ImportStatus] = None,
):
    """
    List import history with pagination.
    """
    query = select(ImportHistory).order_by(ImportHistory.created_at.desc())

    if status_filter:
        query = query.where(ImportHistory.status == status_filter)

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total = (await session.execute(count_query)).scalar() or 0

    # Get page
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(query)
    items = [ImportHistoryRead.model_validate(r) for r in result.scalars().all()]

    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.get("/history/{import_id}", response_model=ImportHistoryDetail)
async def get_import_detail(
    import_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """
    Get import details with errors.
    """
    result = await session.execute(
        select(ImportHistory).where(ImportHistory.id == import_id)
    )
    import_record = result.scalar_one_or_none()

    if not import_record:
        raise HTTPException(status_code=404, detail="Запись импорта не найдена")

    errors = []
    warnings = []

    if import_record.errors_json:
        errors = [ImportErrorDetail(**e) for e in json.loads(import_record.errors_json)]

    if import_record.warnings_json:
        warnings = [ImportErrorDetail(**e) for e in json.loads(import_record.warnings_json)]

    return ImportHistoryDetail(
        **ImportHistoryRead.model_validate(import_record).model_dump(),
        errors=errors,
        warnings=warnings
    )
