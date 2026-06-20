"""
Course schemas for API.
"""

import json
from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Optional, List, Any
from datetime import datetime
from enum import Enum

from app.activities import get_legacy_module_type_for_activity, normalize_activity_key


class CourseStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class CourseType(str, Enum):
    STANDARD = "standard"
    SCORM = "scorm"
    VIDEO = "video"


class ModuleType(str, Enum):
    VIDEO = "video"
    SCORM = "scorm"
    H5P = "h5p"
    QUIZ = "quiz"
    SURVEY = "survey"
    ASSIGNMENT = "assignment"
    TEXT = "text"
    FILE = "file"


# Course Schemas
class CourseBase(BaseModel):
    """Base course fields."""
    title_ru: str = Field(..., max_length=500)
    title_tj: str = Field(..., max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    short_description_ru: Optional[str] = Field(None, max_length=500)
    short_description_tj: Optional[str] = Field(None, max_length=500)
    course_type: CourseType = CourseType.STANDARD
    estimated_minutes: int = 0
    cover_url: Optional[str] = None
    category_id: Optional[int] = None
    is_public: bool = False
    completion_threshold: int = 100
    completion_points: int = Field(default=100, ge=0)
    certificate_enabled: bool = False


class CourseCreate(CourseBase):
    """Create course request."""
    tags: Optional[List[str]] = None
    target_roles: Optional[List[int]] = None
    target_stores: Optional[List[int]] = None


class CourseUpdate(BaseModel):
    """Update course request."""
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    short_description_ru: Optional[str] = None
    short_description_tj: Optional[str] = None
    cover_url: Optional[str] = None
    estimated_minutes: Optional[int] = None
    category_id: Optional[int] = None
    is_public: Optional[bool] = None
    completion_threshold: Optional[int] = None
    completion_points: Optional[int] = Field(default=None, ge=0)
    certificate_enabled: Optional[bool] = None
    tags: Optional[List[str]] = None
    target_roles: Optional[List[int]] = None
    target_stores: Optional[List[int]] = None


class CourseRead(CourseBase):
    """Course response."""
    id: int
    status: CourseStatus
    version: int
    created_by: int
    published_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    modules_count: int = 0
    target_roles: Optional[List[int]] = None
    target_stores: Optional[List[int]] = None

    @field_validator("target_roles", "target_stores", mode="before")
    @classmethod
    def parse_json_list(cls, v: Any) -> Optional[List[int]]:
        if v is None:
            return None
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                return parsed if isinstance(parsed, list) else None
            except (json.JSONDecodeError, TypeError):
                return None
        return None

    class Config:
        from_attributes = True


class CourseListItem(BaseModel):
    """Course list item."""
    id: int
    title_ru: str
    title_tj: str
    short_description_ru: Optional[str] = None
    cover_url: Optional[str] = None
    course_type: CourseType
    status: CourseStatus
    estimated_minutes: int
    modules_count: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


class CourseDetail(CourseRead):
    """Course with modules."""
    modules: List["ModuleRead"] = []
    creator_name: Optional[str] = None
    category_name: Optional[str] = None


# Module Schemas
class ModuleBase(BaseModel):
    """Base module fields."""
    title_ru: str = Field(..., max_length=500)
    title_tj: str = Field(..., max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    activity_key: Optional[str] = Field(default=None, max_length=64)
    module_type: Optional[ModuleType] = None
    estimated_minutes: int = 0
    is_required: bool = True
    completion_type: str = "auto"
    pass_score: Optional[int] = None
    min_watch_percent: Optional[int] = None

    @model_validator(mode="after")
    def normalize_activity_fields(self) -> "ModuleBase":
        activity_key = normalize_activity_key(self.activity_key, self.module_type)
        if activity_key is None:
            raise ValueError("Either activity_key or module_type must reference a supported activity")

        self.activity_key = activity_key
        if self.module_type is None:
            self.module_type = get_legacy_module_type_for_activity(activity_key)

        return self


class ModuleCreate(ModuleBase):
    """Create module request."""
    content_id: Optional[int] = None
    config_json: Optional[dict] = None
    text_content_ru: Optional[str] = Field(None, description="Rich text content RU (for TEXT modules)")
    text_content_tj: Optional[str] = Field(None, description="Rich text content TJ (for TEXT modules)")


class ModuleUpdate(BaseModel):
    """Update module request."""
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    activity_key: Optional[str] = Field(default=None, max_length=64)
    module_type: Optional[ModuleType] = None
    estimated_minutes: Optional[int] = None
    is_required: Optional[bool] = None
    completion_type: Optional[str] = None
    pass_score: Optional[int] = None
    min_watch_percent: Optional[int] = None
    content_id: Optional[int] = None
    config_json: Optional[dict] = None
    sort_order: Optional[int] = None
    text_content_ru: Optional[str] = Field(None, description="Rich text content RU (for TEXT modules)")
    text_content_tj: Optional[str] = Field(None, description="Rich text content TJ (for TEXT modules)")

    @model_validator(mode="after")
    def normalize_activity_fields(self) -> "ModuleUpdate":
        if self.activity_key is None and self.module_type is None:
            return self

        activity_key = normalize_activity_key(self.activity_key, self.module_type)
        if activity_key is None:
            raise ValueError("Unsupported activity_key or module_type")

        self.activity_key = activity_key
        if self.module_type is None:
            self.module_type = get_legacy_module_type_for_activity(activity_key)

        return self


class ModuleRead(ModuleBase):
    """Module response."""
    id: int
    course_id: int
    sort_order: int
    content_id: Optional[int] = None
    config_json: Optional[Any] = None
    text_content_ru: Optional[str] = None
    text_content_tj: Optional[str] = None
    is_active: bool
    created_at: datetime

    @field_validator("config_json", mode="before")
    @classmethod
    def parse_config_json(cls, v: Any) -> Any:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except (json.JSONDecodeError, TypeError):
                return None
        return v

    @model_validator(mode="after")
    def ensure_activity_fields(self) -> "ModuleRead":
        activity_key = normalize_activity_key(self.activity_key, self.module_type)
        if activity_key is not None:
            self.activity_key = activity_key
            if self.module_type is None:
                self.module_type = get_legacy_module_type_for_activity(activity_key)
        return self

    class Config:
        from_attributes = True


class ModuleReorder(BaseModel):
    """Reorder modules request."""
    module_ids: List[int] = Field(..., description="Module IDs in desired order")


# Category Schemas
class CategoryRead(BaseModel):
    """Category response."""
    id: int
    code: str
    name_ru: str
    name_tj: str
    parent_id: Optional[int] = None
    sort_order: int
    is_active: bool

    class Config:
        from_attributes = True


class CategoryCreate(BaseModel):
    """Create category request."""
    code: str = Field(..., max_length=50)
    name_ru: str = Field(..., max_length=255)
    name_tj: str = Field(..., max_length=255)
    parent_id: Optional[int] = None
    sort_order: int = 0


# Clone Schemas
class CourseCloneRequest(BaseModel):
    """Clone course request."""
    new_title_ru: Optional[str] = Field(None, max_length=500, description="New title RU (defaults to 'Original (Копия)')")
    new_title_tj: Optional[str] = Field(None, max_length=500, description="New title TJ (defaults to 'Original (Нусха)')")


class CourseCloneResponse(BaseModel):
    """Clone course response."""
    success: bool
    message: str
    original_course_id: int
    new_course_id: int
    modules_cloned: int


# Version Schemas
class CourseVersionRead(BaseModel):
    """Course version response."""
    id: int
    course_id: int
    version: int
    title_ru: str
    title_tj: str
    change_summary: Optional[str] = None
    changed_by: int
    changed_at: datetime
    modules_count: int = 0

    class Config:
        from_attributes = True


class CourseVersionDetail(CourseVersionRead):
    """Detailed course version with all fields."""
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    short_description_ru: Optional[str] = None
    short_description_tj: Optional[str] = None
    cover_url: Optional[str] = None
    course_type: CourseType
    estimated_minutes: int
    completion_threshold: int
    completion_points: int
    certificate_enabled: bool
    is_public: bool
    modules_snapshot: Optional[List[dict]] = None


class CourseVersionsResponse(BaseModel):
    """Response for list of course versions."""
    course_id: int
    current_version: int
    versions: List[CourseVersionRead]


class RollbackResponse(BaseModel):
    """Response after rolling back to a version."""
    success: bool
    message: str
    course_id: int
    rolled_back_to_version: int
    new_version: int


# Faceted Search Schemas
class FacetValue(BaseModel):
    """Single facet value with count."""
    value: str
    label_ru: str
    label_tj: Optional[str] = None
    count: int


class SearchFacets(BaseModel):
    """Available facets for filtering."""
    categories: List[FacetValue] = []
    course_types: List[FacetValue] = []
    statuses: List[FacetValue] = []
    tags: List[FacetValue] = []
    duration_ranges: List[FacetValue] = []
    stores: List[FacetValue] = []


class FacetedSearchRequest(BaseModel):
    """Faceted search request."""
    query: Optional[str] = None
    category_ids: Optional[List[int]] = None
    course_types: Optional[List[str]] = None
    statuses: Optional[List[str]] = None
    tags: Optional[List[str]] = None
    duration_min: Optional[int] = None
    duration_max: Optional[int] = None
    store_ids: Optional[List[int]] = None
    sort_by: str = "relevance"  # relevance, title, created_at, popularity
    sort_order: str = "desc"
    page: int = 1
    page_size: int = 20


class FacetedSearchResponse(BaseModel):
    """Faceted search response."""
    items: List[CourseListItem]
    total: int
    page: int
    page_size: int
    pages: int
    facets: SearchFacets
    query: Optional[str] = None
    applied_filters: dict = {}
