"""
Course Builder Wizard endpoints.
"""

import json
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, Dict, Any

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.course_builder import WizardStep
from app.schemas.course_builder import (
    WizardState,
    DraftCreateResponse,
    DraftSaveRequest,
    DraftSaveResponse,
    PublishRequest,
    PublishResponse,
    CoursePreview,
    ModuleTemplateRead,
    BasicInfoData,
    StructureData,
    ContentData,
    CompletionData,
    TargetingData,
    AssignmentData,
    DuplicateModuleResponse,
    BulkReorderRequest,
    BulkDeleteRequest,
    ImportModulesRequest,
    ImportModulesResponse,
    ImportableCourse,
    ImportableModule,
    ValidationResult,
    CreateFromTemplateRequest,
    DraftHistoryResponse,
    HistorySnapshot,
    CourseTemplateType,
    MoveModuleRequest,
    AddModuleRequest,
    CloneDraftRequest,
    DraftStatistics,
    ModuleGroupRequest,
    ModuleGroupUpdateRequest,
    ModuleGroup,
    SetPrerequisitesRequest,
    ModuleSearchResult,
    ModulePreview,
    BulkModuleUpdateRequest,
    CopyModuleRequest,
)
from app.schemas.common import MessageResponse

router = APIRouter()


def get_builder_service(session: AsyncSession = Depends(get_session)) -> Any:
    from app.services.course_builder_service import CourseBuilderService

    return CourseBuilderService(session)


# Draft Management

@router.post("/drafts", response_model=DraftCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_draft(
    course_id: Optional[int] = Query(None, description="Course ID for editing"),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Create a new course draft.
    Optionally provide course_id to edit existing course.
    """
    # Check if course exists if editing
    if course_id:
        from app.models.course import Course
        from sqlmodel import select
        session = builder_service.session
        result = await session.execute(select(Course).where(Course.id == course_id))
        course = result.scalar_one_or_none()
        if not course:
            raise HTTPException(status_code=404, detail="Курс не найден")

    draft = await builder_service.create_draft(
        user_id=current_user.id,
        course_id=course_id
    )

    return DraftCreateResponse(
        draft_id=draft.id,
        course_id=draft.course_id,
        current_step=draft.current_step
    )


@router.get("/drafts", response_model=list[DraftCreateResponse])
async def list_drafts(
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """List all drafts for current user."""
    drafts = await builder_service.get_user_drafts(current_user.id)

    return [
        DraftCreateResponse(
            draft_id=d.id,
            course_id=d.course_id,
            current_step=d.current_step
        )
        for d in drafts
    ]


@router.delete("/drafts/{draft_id}", response_model=MessageResponse)
async def delete_draft(
    draft_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Delete a draft."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    await builder_service.delete_draft(draft_id)
    return MessageResponse(success=True, message="Черновик удалён")


# Wizard State

@router.get("/drafts/{draft_id}/state", response_model=WizardState)
async def get_wizard_state(
    draft_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get current wizard state."""
    state = await builder_service.get_wizard_state(draft_id)
    if not state:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    return state


# Step Data

@router.get("/drafts/{draft_id}/steps/{step}")
async def get_step_data(
    draft_id: int,
    step: WizardStep,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get data for a specific wizard step."""
    data = await builder_service.get_step_data(draft_id, step)
    if data is None:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    return {"step": step, "data": data}


@router.put("/drafts/{draft_id}/steps/{step}", response_model=DraftSaveResponse)
async def save_step_data(
    draft_id: int,
    step: WizardStep,
    data: Dict[str, Any],
    auto_save: bool = Query(False),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Save data for a wizard step.
    Set auto_save=true for periodic saves without advancing.
    """
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success, errors, next_step = await builder_service.save_step(
        draft_id=draft_id,
        step=step,
        data=data,
        auto_save=auto_save
    )

    return DraftSaveResponse(
        success=success,
        draft_id=draft_id,
        step=step,
        validation_errors=errors,
        next_step=next_step
    )


# Typed step endpoints for better validation

@router.put("/drafts/{draft_id}/basic-info", response_model=DraftSaveResponse)
async def save_basic_info(
    draft_id: int,
    data: BasicInfoData,
    auto_save: bool = Query(False),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Save Step 1: Basic Info."""
    success, errors, next_step = await builder_service.save_step(
        draft_id=draft_id,
        step=WizardStep.BASIC_INFO,
        data=data.model_dump(),
        auto_save=auto_save
    )

    return DraftSaveResponse(
        success=success,
        draft_id=draft_id,
        step=WizardStep.BASIC_INFO,
        validation_errors=errors,
        next_step=next_step
    )


@router.put("/drafts/{draft_id}/structure", response_model=DraftSaveResponse)
async def save_structure(
    draft_id: int,
    data: StructureData,
    auto_save: bool = Query(False),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Save Step 2: Structure (modules list)."""
    success, errors, next_step = await builder_service.save_step(
        draft_id=draft_id,
        step=WizardStep.STRUCTURE,
        data=data.model_dump(),
        auto_save=auto_save
    )

    return DraftSaveResponse(
        success=success,
        draft_id=draft_id,
        step=WizardStep.STRUCTURE,
        validation_errors=errors,
        next_step=next_step
    )


@router.put("/drafts/{draft_id}/content", response_model=DraftSaveResponse)
async def save_content(
    draft_id: int,
    data: ContentData,
    auto_save: bool = Query(False),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Save Step 3: Content configuration."""
    success, errors, next_step = await builder_service.save_step(
        draft_id=draft_id,
        step=WizardStep.CONTENT,
        data=data.model_dump(),
        auto_save=auto_save
    )

    return DraftSaveResponse(
        success=success,
        draft_id=draft_id,
        step=WizardStep.CONTENT,
        validation_errors=errors,
        next_step=next_step
    )


@router.put("/drafts/{draft_id}/completion", response_model=DraftSaveResponse)
async def save_completion(
    draft_id: int,
    data: CompletionData,
    auto_save: bool = Query(False),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Save Step 4: Completion rules."""
    success, errors, next_step = await builder_service.save_step(
        draft_id=draft_id,
        step=WizardStep.COMPLETION,
        data=data.model_dump(),
        auto_save=auto_save
    )

    return DraftSaveResponse(
        success=success,
        draft_id=draft_id,
        step=WizardStep.COMPLETION,
        validation_errors=errors,
        next_step=next_step
    )


@router.put("/drafts/{draft_id}/targeting", response_model=DraftSaveResponse)
async def save_targeting(
    draft_id: int,
    data: TargetingData,
    auto_save: bool = Query(False),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Save Step 5: Target audience."""
    success, errors, next_step = await builder_service.save_step(
        draft_id=draft_id,
        step=WizardStep.TARGETING,
        data=data.model_dump(),
        auto_save=auto_save
    )

    return DraftSaveResponse(
        success=success,
        draft_id=draft_id,
        step=WizardStep.TARGETING,
        validation_errors=errors,
        next_step=next_step
    )


@router.put("/drafts/{draft_id}/assignment", response_model=DraftSaveResponse)
async def save_assignment(
    draft_id: int,
    data: AssignmentData,
    auto_save: bool = Query(False),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Save Step 6: Assignment rules."""
    success, errors, next_step = await builder_service.save_step(
        draft_id=draft_id,
        step=WizardStep.ASSIGNMENT,
        data=data.model_dump(),
        auto_save=auto_save
    )

    return DraftSaveResponse(
        success=success,
        draft_id=draft_id,
        step=WizardStep.ASSIGNMENT,
        validation_errors=errors,
        next_step=next_step
    )


# Preview & Publish

@router.get("/drafts/{draft_id}/preview", response_model=CoursePreview)
async def get_preview(
    draft_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get course preview (Step 7)."""
    preview = await builder_service.get_preview(draft_id)
    if not preview:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    return preview


@router.post("/drafts/{draft_id}/publish", response_model=PublishResponse)
async def publish_course(
    draft_id: int,
    request: PublishRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Publish course from draft."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success, message, course_id = await builder_service.publish_course(
        draft_id=draft_id,
        user_id=current_user.id,
        send_notifications=request.send_notifications
    )

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return PublishResponse(
        success=True,
        course_id=course_id,
        message=message
    )


# Module Templates

@router.get("/templates", response_model=list[ModuleTemplateRead])
async def get_module_templates(
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get available module templates."""
    templates = await builder_service.get_module_templates()

    result = []
    for t in templates:
        config = None
        if t.default_config:
            config = json.loads(t.default_config)

        result.append(ModuleTemplateRead(
            id=t.id,
            name_ru=t.name_ru,
            name_tj=t.name_tj,
            description_ru=t.description_ru,
            activity_key=t.module_type,
            module_type=t.module_type,
            category=t.category,
            icon=t.icon,
            default_config=config
        ))

    return result


# Advanced Module Operations

@router.post("/drafts/{draft_id}/modules/{module_index}/duplicate", response_model=DuplicateModuleResponse)
async def duplicate_module(
    draft_id: int,
    module_index: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Duplicate a module in draft structure."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success, module = await builder_service.duplicate_module(draft_id, module_index)

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось дублировать модуль")

    return DuplicateModuleResponse(success=True, module=module)


@router.put("/drafts/{draft_id}/modules/reorder", response_model=MessageResponse)
async def bulk_reorder_modules(
    draft_id: int,
    request: BulkReorderRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Bulk reorder modules in draft."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success = await builder_service.bulk_reorder_modules(draft_id, request.new_order)

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось изменить порядок модулей")

    return MessageResponse(success=True, message="Порядок модулей обновлён")


@router.delete("/drafts/{draft_id}/modules/bulk", response_model=MessageResponse)
async def bulk_delete_modules(
    draft_id: int,
    request: BulkDeleteRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Bulk delete modules from draft."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success = await builder_service.delete_modules(draft_id, request.module_indices)

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось удалить модули")

    return MessageResponse(success=True, message="Модули удалены")


# Import from Other Courses

@router.get("/courses/importable", response_model=list[ImportableCourse])
async def get_importable_courses(
    search: Optional[str] = Query(None, description="Search query"),
    limit: int = Query(20, ge=1, le=100),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get list of courses available for import."""
    courses = await builder_service.get_importable_courses(
        user_id=current_user.id,
        search=search,
        limit=limit
    )

    return [ImportableCourse(**c) for c in courses]


@router.get("/courses/{course_id}/modules/importable", response_model=list[ImportableModule])
async def get_course_modules_for_import(
    course_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get list of modules from a course available for import."""
    modules = await builder_service.get_course_modules_for_import(course_id)
    return [ImportableModule(**m) for m in modules]


@router.post("/drafts/{draft_id}/import", response_model=ImportModulesResponse)
async def import_modules(
    draft_id: int,
    request: ImportModulesRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Import modules from another course into draft."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success, count = await builder_service.import_modules_from_course(
        draft_id=draft_id,
        source_course_id=request.source_course_id,
        module_ids=request.module_ids
    )

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось импортировать модули")

    return ImportModulesResponse(
        success=True,
        imported_count=count,
        message=f"Импортировано {count} модулей"
    )


# Validation

@router.get("/drafts/{draft_id}/validate", response_model=ValidationResult)
async def validate_draft(
    draft_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Validate draft before publishing."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    result = await builder_service.validate_draft(draft_id)
    return ValidationResult(**result)


# Templates

@router.post("/drafts/from-template", response_model=DraftCreateResponse)
async def create_from_template(
    request: CreateFromTemplateRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create a new draft from a course template."""
    draft = await builder_service.create_from_template(
        user_id=current_user.id,
        template_type=request.template_type.value
    )

    return DraftCreateResponse(
        draft_id=draft.id,
        course_id=draft.course_id,
        current_step=draft.current_step
    )


# History / Undo

@router.post("/drafts/{draft_id}/snapshot", response_model=MessageResponse)
async def save_snapshot(
    draft_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Save current draft state as a snapshot for undo."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success = await builder_service.save_draft_snapshot(draft_id)

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось сохранить снапшот")

    return MessageResponse(success=True, message="Снапшот сохранён")


@router.post("/drafts/{draft_id}/restore", response_model=MessageResponse)
async def restore_snapshot(
    draft_id: int,
    snapshot_index: int = Query(-1, description="Index of snapshot to restore (-1 for last)"),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Restore draft from a previous snapshot (undo)."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success = await builder_service.restore_draft_snapshot(draft_id, snapshot_index)

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось восстановить снапшот")

    return MessageResponse(success=True, message="Состояние восстановлено")


@router.get("/drafts/{draft_id}/history", response_model=DraftHistoryResponse)
async def get_draft_history(
    draft_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get draft history for undo/redo."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    history = await builder_service.get_draft_history(draft_id)

    snapshots = [
        HistorySnapshot(
            index=h["index"],
            timestamp=h["timestamp"],
            step=h["step"],
            summary=h["summary"]
        )
        for h in history
    ]

    return DraftHistoryResponse(
        current_index=draft.history_index,
        snapshots=snapshots,
        can_undo=draft.history_index > 0,
        can_redo=draft.history_index < len(snapshots) - 1 if snapshots else False
    )


# Enhanced Module Operations

@router.post("/drafts/{draft_id}/modules/{module_index}/move", response_model=MessageResponse)
async def move_module(
    draft_id: int,
    module_index: int,
    request: MoveModuleRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Move a module up or down."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success = await builder_service.move_module(draft_id, module_index, request.direction)

    if not success:
        raise HTTPException(status_code=400, detail="Невозможно переместить модуль")

    return MessageResponse(success=True, message=f"Модуль перемещён {request.direction}")


@router.post("/drafts/{draft_id}/modules/add", response_model=DuplicateModuleResponse)
async def add_module(
    draft_id: int,
    request: AddModuleRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Add a new module at a specific position."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success, module = await builder_service.add_module_at_position(
        draft_id=draft_id,
        module_data=request.model_dump(),
        position=request.position
    )

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось добавить модуль")

    return DuplicateModuleResponse(success=True, module=module)


@router.post("/drafts/{draft_id}/clone", response_model=DraftCreateResponse)
async def clone_draft(
    draft_id: int,
    request: CloneDraftRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Clone an entire draft."""
    new_draft = await builder_service.clone_draft(
        draft_id=draft_id,
        user_id=current_user.id,
        new_title_suffix=request.title_suffix
    )

    if not new_draft:
        raise HTTPException(status_code=400, detail="Не удалось клонировать черновик")

    return DraftCreateResponse(
        draft_id=new_draft.id,
        course_id=new_draft.course_id,
        current_step=new_draft.current_step
    )


@router.get("/drafts/{draft_id}/statistics", response_model=DraftStatistics)
async def get_draft_statistics(
    draft_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get comprehensive statistics about the draft."""
    stats = await builder_service.get_draft_statistics(draft_id)

    if not stats:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    return DraftStatistics(**stats)


@router.post("/drafts/{draft_id}/auto-duration", response_model=MessageResponse)
async def auto_calculate_duration(
    draft_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Auto-calculate total course duration based on content."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    total_minutes = await builder_service.auto_calculate_duration(draft_id)

    return MessageResponse(
        success=True,
        message=f"Рассчитано: {total_minutes} минут"
    )


# Module Groups

@router.post("/drafts/{draft_id}/groups", response_model=ModuleGroup)
async def create_module_group(
    draft_id: int,
    request: ModuleGroupRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Create a module group (section)."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success, group = await builder_service.create_module_group(
        draft_id=draft_id,
        group_name_ru=request.name_ru,
        group_name_tj=request.name_tj,
        module_indices=request.module_indices
    )

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось создать группу")

    return ModuleGroup(**group)


@router.patch("/drafts/{draft_id}/groups/{group_id}", response_model=MessageResponse)
async def update_module_group(
    draft_id: int,
    group_id: str,
    request: ModuleGroupUpdateRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Update a module group."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success = await builder_service.update_module_group(
        draft_id=draft_id,
        group_id=group_id,
        name_ru=request.name_ru,
        name_tj=request.name_tj,
        module_indices=request.module_indices,
        collapsed=request.collapsed
    )

    if not success:
        raise HTTPException(status_code=404, detail="Группа не найдена")

    return MessageResponse(success=True, message="Группа обновлена")


@router.delete("/drafts/{draft_id}/groups/{group_id}", response_model=MessageResponse)
async def delete_module_group(
    draft_id: int,
    group_id: str,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Delete a module group (modules remain)."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success = await builder_service.delete_module_group(draft_id, group_id)

    if not success:
        raise HTTPException(status_code=404, detail="Группа не найдена")

    return MessageResponse(success=True, message="Группа удалена")


# Module Prerequisites

@router.put("/drafts/{draft_id}/modules/{module_index}/prerequisites", response_model=MessageResponse)
async def set_module_prerequisites(
    draft_id: int,
    module_index: int,
    request: SetPrerequisitesRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Set prerequisite modules."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    success = await builder_service.set_module_prerequisites(
        draft_id=draft_id,
        module_index=module_index,
        prerequisite_indices=request.prerequisite_indices
    )

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось установить зависимости")

    return MessageResponse(success=True, message="Зависимости установлены")


# Module Search & Preview

@router.get("/drafts/{draft_id}/modules/search", response_model=list[ModuleSearchResult])
async def search_modules(
    draft_id: int,
    q: str = Query(..., min_length=1, description="Search query"),
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Search modules within a draft."""
    results = await builder_service.search_modules_in_draft(draft_id, q)
    return [ModuleSearchResult(**r) for r in results]


@router.get("/drafts/{draft_id}/modules/{module_index}/preview", response_model=ModulePreview)
async def get_module_preview(
    draft_id: int,
    module_index: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get preview data for a specific module."""
    preview = await builder_service.get_module_preview(draft_id, module_index)

    if not preview:
        raise HTTPException(status_code=404, detail="Модуль не найден")

    return ModulePreview(**preview)


# Bulk Operations

@router.put("/drafts/{draft_id}/modules/bulk-update", response_model=MessageResponse)
async def bulk_update_modules(
    draft_id: int,
    request: BulkModuleUpdateRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Bulk update multiple modules at once."""
    draft = await builder_service.get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Черновик не найден")

    if draft.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")

    updates = [u.model_dump(exclude_none=True) for u in request.updates]
    success = await builder_service.bulk_update_modules(draft_id, updates)

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось обновить модули")

    return MessageResponse(success=True, message=f"Обновлено {len(request.updates)} модулей")


@router.post("/drafts/{draft_id}/modules/{module_index}/copy-to", response_model=DuplicateModuleResponse)
async def copy_module_to_draft(
    draft_id: int,
    module_index: int,
    request: CopyModuleRequest,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Copy a module to another draft."""
    # Check source draft access
    source = await builder_service.get_draft(draft_id)
    if not source:
        raise HTTPException(status_code=404, detail="Исходный черновик не найден")

    # Check target draft access
    target = await builder_service.get_draft(request.target_draft_id)
    if not target:
        raise HTTPException(status_code=404, detail="Целевой черновик не найден")

    if target.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Нет доступа к целевому черновику")

    success, module = await builder_service.copy_module_to_draft(
        source_draft_id=draft_id,
        module_index=module_index,
        target_draft_id=request.target_draft_id
    )

    if not success:
        raise HTTPException(status_code=400, detail="Не удалось скопировать модуль")

    return DuplicateModuleResponse(success=True, module=module)


@router.get("/drafts/{draft_id}/modules/suggest-order", response_model=list[int])
async def suggest_module_order(
    draft_id: int,
    builder_service: Any = Depends(get_builder_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get suggested optimal module order."""
    order = await builder_service.suggest_module_order(draft_id)
    return order
