"""
Content bank endpoints.
"""

import logging
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Any, Optional

from app.core.config import settings
from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.course import ContentType
from app.schemas.content import (
    ContentBankCreate,
    ContentBankUpdate,
    ContentBankRead,
    ContentBankListItem,
    ContentBankDetail,
    UploadUrlResponse,
    ContentProcessingStatus,
)
from app.schemas.common import PaginatedResponse, MessageResponse

logger = logging.getLogger(__name__)

router = APIRouter()


def get_content_service(session: AsyncSession = Depends(get_session)) -> Any:
    from app.services.content_service import ContentService

    return ContentService(session)


@router.get("", response_model=PaginatedResponse[ContentBankListItem])
async def list_content(
    content_service: Any = Depends(get_content_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    content_type: Optional[ContentType] = None,
    status_filter: Optional[str] = None,
    search: Optional[str] = None,
):
    """List content bank items."""
    items, total = await content_service.list_content(
        content_type=content_type,
        status=status_filter,
        search=search,
        limit=page_size,
        offset=(page - 1) * page_size
    )

    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=[ContentBankListItem.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.post("", response_model=UploadUrlResponse, status_code=status.HTTP_201_CREATED)
async def create_content_and_get_upload_url(
    data: ContentBankCreate,
    filename: str = Query(..., description="Original filename"),
    content_service: Any = Depends(get_content_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Create content item and get presigned upload URL.

    1. Create content record
    2. Generate presigned URL for direct upload to S3
    3. Client uploads file to S3
    4. Client calls /content/{id}/process to finalize
    """
    # Auto-detect content type if not SCORM/H5P
    detected_type = content_service.detect_content_type(filename)
    if data.content_type in [ContentType.SCORM_12, ContentType.H5P]:
        detected_type = data.content_type

    item = await content_service.create_content_item(
        title_ru=data.title_ru,
        title_tj=data.title_tj,
        content_type=detected_type,
        original_filename=filename,
        created_by=current_user.id,
        description_ru=data.description_ru,
        description_tj=data.description_tj,
        tags=data.tags
    )

    # Get upload URL
    upload_url, storage_key = await content_service.get_upload_url(
        content_id=item.id,
        filename=filename
    )

    return UploadUrlResponse(
        upload_url=upload_url,
        content_id=item.id,
        storage_key=storage_key,
        expires_in=3600
    )


@router.post("/upload", response_model=ContentBankRead, status_code=status.HTTP_201_CREATED)
async def upload_content_directly(
    file: UploadFile = File(...),
    title_ru: str = Query(...),
    title_tj: str = Query(""),
    content_type: Optional[ContentType] = None,
    content_service: Any = Depends(get_content_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Upload content file directly (for smaller files).
    For large files, use POST /content-bank to get presigned URL.
    """
    # Check file size (max 500MB for direct upload including SCORM packages)
    content = await file.read()
    if len(content) > 500 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл слишком большой. Используйте presigned URL для больших файлов."
        )

    # Detect content type
    detected_type = content_type or content_service.detect_content_type(
        file.filename,
        file.content_type
    )

    # Create item
    item = await content_service.create_content_item(
        title_ru=title_ru,
        title_tj=title_tj,
        content_type=detected_type,
        original_filename=file.filename,
        created_by=current_user.id,
        file_size=len(content),
        mime_type=file.content_type
    )

    # Upload to storage
    from app.services.storage_service import storage_service
    folder = f"content/{detected_type.value if hasattr(detected_type, 'value') else detected_type}"
    storage_key = await storage_service.upload_file(
        file_content=content,
        folder=folder,
        filename=file.filename,
        content_type=file.content_type
    )

    # Save storage key and process the file
    await content_service.update_content_item(item.id, storage_key=storage_key)
    item = await content_service.process_uploaded_file(item.id, content)

    return ContentBankRead.model_validate(item)


@router.get("/{content_id}", response_model=ContentBankDetail)
async def get_content(
    content_id: int,
    content_service: Any = Depends(get_content_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get content item details."""
    item = await content_service.get_content_item(content_id)

    if not item:
        raise HTTPException(status_code=404, detail="Контент не найден")

    import json
    tags = json.loads(item.tags) if item.tags else None
    video_qualities = json.loads(item.video_qualities) if item.video_qualities else None

    return ContentBankDetail(
        **ContentBankRead.model_validate(item).model_dump(),
        storage_key=item.storage_key,
        entry_point=item.entry_point,
        video_qualities=video_qualities,
        tags=tags
    )


@router.post("/{content_id}/process", response_model=ContentProcessingStatus)
async def process_content(
    content_id: int,
    content_service: Any = Depends(get_content_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """
    Process uploaded content (extract metadata, parse SCORM/H5P).
    Call this after uploading file via presigned URL.
    """
    item = await content_service.get_content_item(content_id)

    if not item:
        raise HTTPException(status_code=404, detail="Контент не найден")

    item = await content_service.process_uploaded_file(content_id)

    return ContentProcessingStatus(
        content_id=item.id,
        status=item.status,
        progress=100 if item.status == "ready" else 0,
        error_message=item.error_message
    )


@router.post("/regenerate-h5p", response_model=MessageResponse)
async def regenerate_h5p_wrappers(
    content_service: Any = Depends(get_content_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
    )),
):
    """
    Regenerate HTML wrappers for all H5P content items.
    Use after updating the H5P renderer to apply changes to existing content.
    """
    success, failed, errors = await content_service.regenerate_h5p_wrappers()

    detail_parts = [f"Обновлено: {success}"]
    if failed:
        detail_parts.append(f"ошибок: {failed}")
    if errors:
        detail_parts.append(f"детали: {'; '.join(errors[:5])}")

    return MessageResponse(
        success=failed == 0,
        message=", ".join(detail_parts)
    )


@router.patch("/{content_id}", response_model=ContentBankRead)
async def update_content(
    content_id: int,
    data: ContentBankUpdate,
    content_service: Any = Depends(get_content_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Update content metadata."""
    item = await content_service.update_content_item(
        content_id=content_id,
        **data.model_dump(exclude_unset=True)
    )

    if not item:
        raise HTTPException(status_code=404, detail="Контент не найден")

    return ContentBankRead.model_validate(item)


@router.delete("/{content_id}", response_model=MessageResponse)
async def delete_content(
    content_id: int,
    content_service: Any = Depends(get_content_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Delete content item."""
    success = await content_service.delete_content_item(content_id)

    if not success:
        raise HTTPException(status_code=404, detail="Контент не найден")

    return MessageResponse(success=True, message="Контент удалён")


@router.get("/{content_id}/url")
async def get_content_url(
    content_id: int,
    content_service: Any = Depends(get_content_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get access URL for content (for playback/download)."""
    url = await content_service.get_content_url(content_id)

    if not url:
        raise HTTPException(status_code=404, detail="Контент не найден")

    return {"url": url}


# ── Local file serving (fallback when S3/MinIO is unavailable) ──────────────

files_router = APIRouter()

LOCAL_STORAGE_DIR = Path("/tmp/ilm-storage")


@files_router.get("/{file_path:path}")
async def serve_local_file(file_path: str):
    """Serve files from local fallback storage."""
    full_path = (LOCAL_STORAGE_DIR / file_path).resolve()

    # Security: ensure path is under storage dir
    if not str(full_path).startswith(str(LOCAL_STORAGE_DIR.resolve())):
        raise HTTPException(status_code=403, detail="Access denied")

    if not full_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    import mimetypes
    media_type, _ = mimetypes.guess_type(str(full_path))

    return FileResponse(
        path=str(full_path),
        media_type=media_type or "application/octet-stream",
        filename=full_path.name,
    )


# ── SCORM static file serving ──────────────────────────────────────────────

scorm_files_router = APIRouter()
h5p_core_router = APIRouter()
h5p_assets_router = APIRouter()

SCORM_STORAGE_DIR = Path(settings.SCORM_STORAGE_ROOT)
LEGACY_SCORM_STORAGE_DIR = Path("/storage/scorm")


def _resolve_scorm_base_dir(content_id: int) -> Path:
    candidates = [SCORM_STORAGE_DIR / str(content_id)]
    legacy = LEGACY_SCORM_STORAGE_DIR / str(content_id)
    if legacy != candidates[0]:
        candidates.append(legacy)

    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()

    return candidates[0].resolve()


def _serve_static_file(base_dir: Path, relative_path: str) -> FileResponse:
    full_path = (base_dir / relative_path).resolve()

    if not str(full_path).startswith(str(base_dir.resolve())):
        raise HTTPException(status_code=403, detail="Access denied")

    if not full_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    ext = full_path.suffix.lower()
    blocked = {'.php', '.py', '.rb', '.pl', '.cgi', '.sh', '.bat', '.cmd',
               '.exe', '.dll', '.so', '.jsp', '.asp', '.aspx', '.cfm'}
    if ext in blocked:
        raise HTTPException(status_code=403, detail="File type not allowed")

    import mimetypes
    media_type, _ = mimetypes.guess_type(str(full_path))

    return FileResponse(
        path=str(full_path),
        media_type=media_type or "application/octet-stream",
    )


@scorm_files_router.get("/{content_id}/{file_path:path}")
async def serve_scorm_file(content_id: int, file_path: str):
    """Serve extracted SCORM package files (HTML, JS, CSS, images, etc.)."""
    base_dir = _resolve_scorm_base_dir(content_id)
    full_path = (base_dir / file_path).resolve()

    if not str(full_path).startswith(str(base_dir.resolve())):
        raise HTTPException(status_code=403, detail="Access denied")

    if not full_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    ext = full_path.suffix.lower()
    blocked = {'.php', '.py', '.rb', '.pl', '.cgi', '.sh', '.bat', '.cmd',
               '.exe', '.dll', '.so', '.jsp', '.asp', '.aspx', '.cfm'}
    if ext in blocked:
        raise HTTPException(status_code=403, detail="File type not allowed")

    import mimetypes
    import re as _re
    media_type, _ = mimetypes.guess_type(str(full_path))

    # For HTML files, detect charset from meta tag so Cyrillic etc. renders correctly
    if ext in ('.html', '.htm') and full_path.stat().st_size < 1_000_000:
        try:
            raw = full_path.read_bytes()[:4096]
            # Look for <meta charset="..."> or <meta content="...; charset=...">
            m = _re.search(rb'charset[=]\s*["\']?([A-Za-z0-9_-]+)', raw, _re.IGNORECASE)
            if m:
                charset = m.group(1).decode('ascii')
                media_type = f"text/html; charset={charset}"
        except Exception as e:
            logger.debug(f"Failed to extract charset from {full_path}: {e}")

    return FileResponse(
        path=str(full_path),
        media_type=media_type or "application/octet-stream",
    )


@h5p_core_router.get("/{file_path:path}")
async def serve_h5p_core_file(file_path: str):
    """Serve official local H5P core assets."""
    from app.services.content_service import ContentService

    return _serve_static_file(ContentService.H5P_CORE_VENDOR_ROOT, file_path)


@h5p_assets_router.get("/{content_id}/libraries/{library}/{file_path:path}")
async def serve_h5p_library_file(content_id: int, library: str, file_path: str):
    """Serve H5P library assets from the package itself or from the global vendor registry."""
    from app.services.content_service import ContentService

    base_dir = _resolve_scorm_base_dir(content_id)
    package_library_dir = (base_dir / library).resolve()
    if package_library_dir.exists() and str(package_library_dir).startswith(str(base_dir.resolve())):
        return _serve_static_file(package_library_dir, file_path)

    vendor_library_dir = (ContentService.H5P_LIBRARY_VENDOR_ROOT / library).resolve()
    return _serve_static_file(vendor_library_dir, file_path)
