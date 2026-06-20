"""
Content bank schemas for API.
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


class ContentType(str, Enum):
    SCORM_12 = "scorm_12"
    H5P = "h5p"
    VIDEO = "video"
    AUDIO = "audio"
    PDF = "pdf"
    IMAGE = "image"
    DOCUMENT = "document"
    OTHER = "other"


class ContentStatus(str, Enum):
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"


class ContentBankCreate(BaseModel):
    """Create content item (metadata only, file uploaded separately)."""
    title_ru: str = Field(..., max_length=500)
    title_tj: str = Field(..., max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    content_type: ContentType
    tags: Optional[List[str]] = None


class ContentBankUpdate(BaseModel):
    """Update content item."""
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    tags: Optional[List[str]] = None


class ContentBankRead(BaseModel):
    """Content item response."""
    id: int
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    content_type: ContentType
    original_filename: str
    file_size: int
    mime_type: Optional[str] = None
    status: str
    created_by: int
    created_at: datetime

    # Type-specific fields
    duration_seconds: Optional[int] = None
    thumbnail_url: Optional[str] = None
    package_version: Optional[str] = None

    class Config:
        from_attributes = True


class ContentBankListItem(BaseModel):
    """Content list item."""
    id: int
    title_ru: str
    title_tj: str
    content_type: ContentType
    original_filename: str
    file_size: int
    status: str
    thumbnail_url: Optional[str] = None
    duration_seconds: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ContentBankDetail(ContentBankRead):
    """Content with full details."""
    storage_key: str
    entry_point: Optional[str] = None
    video_qualities: Optional[List[str]] = None
    tags: Optional[List[str]] = None


class UploadUrlResponse(BaseModel):
    """Presigned upload URL response."""
    upload_url: str
    content_id: int
    storage_key: str
    expires_in: int = 3600


class ContentProcessingStatus(BaseModel):
    """Content processing status."""
    content_id: int
    status: str
    progress: int = 0
    error_message: Optional[str] = None


class SCORMManifest(BaseModel):
    """Parsed SCORM manifest data."""
    title: Optional[str] = None
    version: str = "1.2"
    entry_point: str
    organizations: List[dict] = []
    resources: List[dict] = []
