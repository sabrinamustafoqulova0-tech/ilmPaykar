"""
Glossary models - terminology dictionaries.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.course import Course


class GlossaryDisplayFormat(str, Enum):
    DICTIONARY = "dictionary"
    CONTINUOUS = "continuous"
    FULLWITHAUTHOR = "fullwithauthor"
    ENCYCLOPEDIA = "encyclopedia"
    FAQ = "faq"


class Glossary(SQLModel, table=True):
    """Glossary - collection of terms and definitions."""

    __tablename__ = "glossaries"

    id: Optional[int] = Field(default=None, primary_key=True)
    course_id: Optional[int] = Field(default=None, foreign_key="courses.id", index=True)

    # Basic info
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    intro_ru: Optional[str] = Field(default=None)
    intro_tj: Optional[str] = Field(default=None)

    # Display settings
    allow_duplicates: bool = Field(default=False)
    display_format: str = Field(default=GlossaryDisplayFormat.DICTIONARY)
    show_alphabet: bool = Field(default=True)
    show_all: bool = Field(default=True)
    entries_per_page: int = Field(default=20)

    # Auto-linking settings
    auto_linking: bool = Field(default=False)
    auto_link_case_sensitive: bool = Field(default=False)
    auto_link_full_words: bool = Field(default=True)

    # Permissions
    allow_comments: bool = Field(default=True)
    require_approval: bool = Field(default=False)
    allow_student_entries: bool = Field(default=True)
    is_global: bool = Field(default=False, description="Available across all courses")

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    categories: List["GlossaryCategory"] = Relationship(back_populates="glossary")
    entries: List["GlossaryEntry"] = Relationship(back_populates="glossary")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class GlossaryCategory(SQLModel, table=True):
    """Category within a glossary."""

    __tablename__ = "glossary_categories"

    id: Optional[int] = Field(default=None, primary_key=True)
    glossary_id: int = Field(foreign_key="glossaries.id")
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    glossary: Optional[Glossary] = Relationship(back_populates="categories")
    entries: List["GlossaryEntry"] = Relationship(back_populates="category")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class GlossaryEntry(SQLModel, table=True):
    """Glossary entry - a term and its definition."""

    __tablename__ = "glossary_entries"

    id: Optional[int] = Field(default=None, primary_key=True)
    glossary_id: int = Field(foreign_key="glossaries.id", index=True)
    category_id: Optional[int] = Field(default=None, foreign_key="glossary_categories.id")

    # Term
    term_ru: str = Field(max_length=255, index=True)
    term_tj: str = Field(max_length=255, index=True)
    definition_ru: str
    definition_tj: str

    # Aliases for auto-linking
    aliases_ru: Optional[str] = Field(default=None, max_length=500, description="Comma-separated aliases")
    aliases_tj: Optional[str] = Field(default=None, max_length=500)
    keywords: Optional[str] = Field(default=None, max_length=500)

    # Media
    attachments_json: Optional[str] = Field(default=None)

    # Linking settings
    use_dyslexic_friendly: bool = Field(default=False)
    case_sensitive_linking: bool = Field(default=False)
    full_match_linking: bool = Field(default=True)

    # Approval
    approved: bool = Field(default=True)
    approved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    approved_at: Optional[datetime] = Field(default=None)

    # Stats
    view_count: int = Field(default=0)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    updated_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    glossary: Optional[Glossary] = Relationship(back_populates="entries")
    category: Optional[GlossaryCategory] = Relationship(back_populates="entries")
    comments: List["GlossaryEntryComment"] = Relationship(back_populates="entry")

    def get_term(self, lang: str = "ru") -> str:
        if lang == "tj" and self.term_tj:
            return self.term_tj
        return self.term_ru

    def get_definition(self, lang: str = "ru") -> str:
        if lang == "tj" and self.definition_tj:
            return self.definition_tj
        return self.definition_ru


class GlossaryEntryComment(SQLModel, table=True):
    """Comment on a glossary entry."""

    __tablename__ = "glossary_entry_comments"

    id: Optional[int] = Field(default=None, primary_key=True)
    entry_id: int = Field(foreign_key="glossary_entries.id")
    user_id: int = Field(foreign_key="users.id")
    text: str
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    entry: Optional[GlossaryEntry] = Relationship(back_populates="comments")
