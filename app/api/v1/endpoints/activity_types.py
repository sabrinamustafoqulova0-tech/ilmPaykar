"""
Activity type metadata endpoints.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.activities import (
    ActivityKind,
    BuilderCompletionField,
    BuilderContentMode,
    BuilderInlineHandler,
    BuilderValidationLevel,
    list_activity_definitions,
)
from app.core.security import get_current_user_required
from app.models.user import User

router = APIRouter()


class ActivityTypeRead(BaseModel):
    key: str
    label_ru: str
    label_tj: str
    kind: ActivityKind
    icon_key: str
    legacy_module_type: Optional[str] = None
    supports_content_bank: bool
    supports_inline_content: bool
    completion_modes: List[str]
    builder_content_mode: BuilderContentMode
    builder_missing_content_level: BuilderValidationLevel
    builder_completion_fields: List[BuilderCompletionField]
    builder_inline_payload_key: Optional[str] = None
    builder_link_config_key: Optional[str] = None
    builder_inline_handler: Optional[BuilderInlineHandler] = None


@router.get("", response_model=List[ActivityTypeRead])
async def list_activity_types(
    current_user: User = Depends(get_current_user_required),
):
    """Return builtin activity metadata for builder/runtime UI."""
    return [
        ActivityTypeRead(
            key=definition.key,
            label_ru=definition.label_ru,
            label_tj=definition.label_tj,
            kind=definition.kind,
            icon_key=definition.icon_key,
            legacy_module_type=(
                definition.legacy_module_type.value
                if definition.legacy_module_type is not None
                else None
            ),
            supports_content_bank=definition.supports_content_bank,
            supports_inline_content=definition.supports_inline_content,
            completion_modes=list(definition.completion_modes),
            builder_content_mode=definition.builder_content_mode,
            builder_missing_content_level=definition.builder_missing_content_level,
            builder_completion_fields=list(definition.builder_completion_fields),
            builder_inline_payload_key=definition.builder_inline_payload_key,
            builder_link_config_key=definition.builder_link_config_key,
            builder_inline_handler=definition.builder_inline_handler,
        )
        for definition in list_activity_definitions()
    ]
