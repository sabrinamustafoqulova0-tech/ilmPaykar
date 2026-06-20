"""
Certificate models.
"""

from datetime import date, datetime
from typing import Optional

from sqlmodel import Field, SQLModel

from app.utils.datetime_utils import utc_now


class CertificateTemplate(SQLModel, table=True):
    """Certificate templates with custom designs."""

    __tablename__ = "certificate_templates"

    id: Optional[int] = Field(default=None, primary_key=True)

    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)

    template_type: str = Field(default="custom", max_length=50)

    background_url: Optional[str] = Field(default=None, max_length=500)
    background_storage_key: Optional[str] = Field(default=None, max_length=500)

    settings_json: Optional[str] = Field(default=None)

    orientation: str = Field(default="landscape", max_length=20)
    width_mm: int = Field(default=297)
    height_mm: int = Field(default=210)

    is_active: bool = Field(default=True)
    is_default: bool = Field(default=False)

    created_by: int = Field(foreign_key="users.id")
    updated_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Certificate(SQLModel, table=True):
    """Issued certificates."""

    __tablename__ = "certificates"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    certificate_number: str = Field(max_length=100, unique=True)
    certificate_type: str = Field(max_length=50)

    reference_type: str = Field(max_length=50)
    reference_id: int

    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)

    issued_at: datetime = Field(default_factory=utc_now)
    valid_until: Optional[date] = None
    is_valid: bool = Field(default=True)

    pdf_url: Optional[str] = Field(default=None, max_length=500)

    template_id: Optional[int] = Field(default=None, foreign_key="certificate_templates.id")

    verification_code: Optional[str] = Field(default=None, max_length=100)

    created_at: datetime = Field(default_factory=utc_now)
