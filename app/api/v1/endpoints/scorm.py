"""
SCORM endpoints - package management and runtime API.

Provides:
- SCORM package upload, validation, import
- Package management (list, get, update, delete)
- Runtime API for SCORM player communication
- Progress and analytics
- Package export/download
"""

import logging
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from typing import Optional, List
from datetime import datetime, timedelta

from app.utils.datetime_utils import utc_now
from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.course import CourseModule
from app.models.user import User
from app.models.role import SystemRoles
from app.services.scorm_service import SCORMService
from app.schemas.scorm import (
    SCORMVersion,
    SCORMPackageUpload, SCORMPackageRead, SCORMPackageDetail, SCORMPackageUpdate,
    SCORMValidationResult, SCORMLaunchData,
    SCORMCommitData, SCORMCommitResponse,
    SCORMFinishData, SCORMFinishResponse,
    SCORMExportResponse,
    SCORMLearnerProgress, SCORMModuleStats, SCORMManifestParsed
)
from app.schemas.common import PaginatedResponse, MessageResponse

logger = logging.getLogger(__name__)

router = APIRouter()


def get_scorm_service(session: AsyncSession = Depends(get_session)) -> SCORMService:
    return SCORMService(session)


# ============ Package Management ============

@router.get("/packages", response_model=PaginatedResponse[SCORMPackageRead])
async def list_scorm_packages(
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
):
    """
    List all SCORM packages.

    Supports pagination and filtering by search term or status.
    """
    items, total = await scorm_service.list_packages(
        search=search,
        status=status_filter,
        limit=page_size,
        offset=(page - 1) * page_size
    )

    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=[SCORMPackageRead.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.post("/packages/validate", response_model=SCORMValidationResult)
async def validate_scorm_package(
    file: UploadFile = File(...),
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Validate a SCORM package without importing it.

    Returns detailed validation results including:
    - Whether the package is valid
    - Detected SCORM version
    - Errors and warnings
    - Structure information (SCO count, files, etc.)
    """
    content = await file.read()

    if len(content) > 500 * 1024 * 1024:  # 500MB limit
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл слишком большой (макс. 500 MB)"
        )

    result = await scorm_service.validate_package(content, file.filename)
    return result


@router.post("/packages/upload", response_model=SCORMPackageDetail, status_code=status.HTTP_201_CREATED)
async def upload_scorm_package(
    file: UploadFile = File(...),
    title_ru: str = Query(..., max_length=500),
    title_tj: str = Query(..., max_length=500),
    description_ru: Optional[str] = Query(None),
    description_tj: Optional[str] = Query(None),
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Upload and import a SCORM package.

    The package is validated, uploaded to storage, and the manifest is parsed.
    Returns the created package with parsed manifest data.
    """
    content = await file.read()

    if len(content) > 500 * 1024 * 1024:  # 500MB limit
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл слишком большой (макс. 500 MB)"
        )

    try:
        item = await scorm_service.import_package(
            file_content=content,
            filename=file.filename,
            title_ru=title_ru,
            title_tj=title_tj,
            description_ru=description_ru,
            description_tj=description_tj,
            created_by=current_user.id
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

    # Get manifest
    manifest = await scorm_service.get_package_manifest(item.id)

    import json
    tags = json.loads(item.tags) if item.tags else None

    return SCORMPackageDetail(
        **SCORMPackageRead.model_validate(item).model_dump(),
        manifest=manifest,
        modules_using=0,
        total_learners=0,
        storage_key=item.storage_key,
        tags=tags
    )


@router.get("/packages/{package_id}", response_model=SCORMPackageDetail)
async def get_scorm_package(
    package_id: int,
    session: AsyncSession = Depends(get_session),
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Get SCORM package details including parsed manifest.
    """
    item = await scorm_service.get_package(package_id)
    if not item:
        raise HTTPException(status_code=404, detail="SCORM пакет не найден")

    manifest = await scorm_service.get_package_manifest(package_id)

    import json
    from sqlalchemy import func, select, distinct
    from app.models.course import CourseModule

    tags = json.loads(item.tags) if item.tags else None

    # Count modules using this SCORM package
    modules_count_result = await session.execute(
        select(func.count()).select_from(CourseModule)
        .where(CourseModule.content_id == item.id)
    )
    modules_using = modules_count_result.scalar() or 0

    # Count unique learners who have progress on modules using this package
    total_learners = 0
    if modules_using > 0:
        try:
            from app.models.course import CourseProgress
            module_ids_subq = select(CourseModule.id).where(CourseModule.content_id == item.id)
            # Try to count distinct users with module progress
            learners_result = await session.execute(
                select(func.count(distinct(CourseProgress.user_id)))
                .where(CourseProgress.course_id.in_(
                    select(CourseModule.course_id).where(CourseModule.content_id == item.id)
                ))
            )
            total_learners = learners_result.scalar() or 0
        except Exception as e:
            logger.error(f"Failed to count SCORM learners for package {id}: {e}")
            total_learners = 0

    return SCORMPackageDetail(
        **SCORMPackageRead.model_validate(item).model_dump(),
        manifest=manifest,
        modules_using=modules_using,
        total_learners=total_learners,
        storage_key=item.storage_key,
        tags=tags
    )


@router.get("/packages/{package_id}/manifest", response_model=SCORMManifestParsed)
async def get_scorm_manifest(
    package_id: int,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Get parsed SCORM manifest.

    Returns the fully parsed manifest structure including:
    - Organizations (content structure)
    - Resources
    - Entry point
    - Metadata
    """
    manifest = await scorm_service.get_package_manifest(package_id)
    if not manifest:
        raise HTTPException(status_code=404, detail="SCORM пакет или манифест не найден")

    return manifest


@router.patch("/packages/{package_id}", response_model=SCORMPackageRead)
async def update_scorm_package(
    package_id: int,
    data: SCORMPackageUpdate,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Update SCORM package metadata (title, description, tags).
    """
    item = await scorm_service.update_package(
        content_id=package_id,
        **data.model_dump(exclude_unset=True)
    )

    if not item:
        raise HTTPException(status_code=404, detail="SCORM пакет не найден")

    return SCORMPackageRead.model_validate(item)


@router.delete("/packages/{package_id}", response_model=MessageResponse)
async def delete_scorm_package(
    package_id: int,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Delete a SCORM package.

    Fails if the package is used by any course modules.
    """
    try:
        success = await scorm_service.delete_package(package_id)
        if not success:
            raise HTTPException(status_code=404, detail="SCORM пакет не найден")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return MessageResponse(success=True, message="SCORM пакет удалён")


@router.post("/packages/{package_id}/reparse", response_model=SCORMPackageRead)
async def reparse_scorm_package(
    package_id: int,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Re-parse a SCORM package manifest.

    Useful after manifest parser updates or if initial parsing failed.
    """
    try:
        item = await scorm_service.reparse_package(package_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return SCORMPackageRead.model_validate(item)


@router.get("/packages/{package_id}/export", response_model=SCORMExportResponse)
async def export_scorm_package(
    package_id: int,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Get download URL for a SCORM package.

    Returns a presigned URL valid for 1 hour.
    """
    try:
        url, filename, size = await scorm_service.export_package(package_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    return SCORMExportResponse(
        download_url=url,
        filename=filename,
        file_size=size,
        expires_at=utc_now() + timedelta(hours=1)
    )


# ============ Runtime API ============

@router.post("/launch/{module_id}")
async def launch_scorm_module(
    module_id: int,
    request: Request,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(get_current_user_required),
):
    """
    Initialize SCORM/H5P session and get launch data.

    Returns:
    - Launch URL for the SCORM/H5P content
    - Entry point (first page)
    - API endpoint for runtime calls
    - Session ID
    - Initial CMI data (learner info, previous progress)
    """
    # Build API base URL
    api_base = str(request.base_url).rstrip('/')

    try:
        launch_data = await scorm_service.initialize_session(
            module_id=module_id,
            user_id=current_user.id,
            api_base_url=api_base
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return launch_data.model_dump(mode='json', by_alias=True)


@router.post("/runtime/commit")
async def scorm_commit(
    data: SCORMCommitData,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(get_current_user_required),
):
    """
    SCORM LMSCommit - save runtime data.

    Called by the SCORM player to persist learner progress.
    Accepts CMI data model values (lesson_status, score, suspend_data, etc.)
    """
    success, error_code, error_message = await scorm_service.commit_data(
        session_id=data.session_id,
        cmi_data=data.cmi_data
    )

    return SCORMCommitResponse(
        success=success,
        error_code=error_code,
        error_message=error_message
    ).model_dump(mode='json', by_alias=True)


@router.post("/runtime/finish")
async def scorm_finish(
    data: SCORMFinishData,
    scorm_service: SCORMService = Depends(get_scorm_service),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """
    SCORM LMSFinish - end session.

    Called when the learner exits the SCORM content.
    Calculates total time and persists final state.
    """
    success, completed, passed, score, total_time = await scorm_service.finish_session(
        session_id=data.session_id,
        exit_reason=data.exit_reason
    )

    if not success:
        raise HTTPException(status_code=400, detail="Сессия не найдена или истекла")

    module_result = await session.execute(
        select(CourseModule.pass_score).where(CourseModule.id == data.module_id)
    )
    module_pass_score = module_result.scalar_one_or_none()
    numeric_score = float(score) if score is not None else None

    if module_pass_score is not None:
        passed = numeric_score is not None and numeric_score >= module_pass_score
    elif completed and passed is None:
        passed = True

    return SCORMFinishResponse(
        success=success,
        completed=completed,
        passed=passed,
        score=score,
        total_time=total_time
    ).model_dump(mode='json', by_alias=True)


# ============ Analytics ============

@router.get("/modules/{module_id}/progress", response_model=SCORMLearnerProgress)
async def get_my_scorm_progress(
    module_id: int,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(get_current_user_required),
):
    """
    Get current user's progress on a SCORM module.
    """
    progress = await scorm_service.get_learner_progress(
        module_id=module_id,
        user_id=current_user.id
    )

    if not progress:
        raise HTTPException(status_code=404, detail="Прогресс не найден")

    return progress


@router.get("/modules/{module_id}/progress/{user_id}", response_model=SCORMLearnerProgress)
async def get_user_scorm_progress(
    module_id: int,
    user_id: int,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Get specific user's progress on a SCORM module (admin only).
    """
    progress = await scorm_service.get_learner_progress(
        module_id=module_id,
        user_id=user_id
    )

    if not progress:
        raise HTTPException(status_code=404, detail="Прогресс не найден")

    return progress


@router.get("/modules/{module_id}/stats", response_model=SCORMModuleStats)
async def get_scorm_module_stats(
    module_id: int,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Get aggregated statistics for a SCORM module.

    Returns:
    - Total learners
    - Completion/pass/fail counts
    - Score statistics (average, min, max)
    - Time statistics
    - Completion and pass rates
    """
    stats = await scorm_service.get_module_stats(module_id)

    if not stats:
        raise HTTPException(status_code=404, detail="Модуль не найден")

    return stats


@router.get("/modules/{module_id}/learners", response_model=List[SCORMLearnerProgress])
async def get_scorm_module_learners(
    module_id: int,
    scorm_service: SCORMService = Depends(get_scorm_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: Optional[str] = Query(None, alias="status"),
):
    """
    Get all learners' progress on a SCORM module.
    """
    # This would need to be implemented in the service
    # For now, return empty list
    return []
