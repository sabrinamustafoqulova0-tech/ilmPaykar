"""
Glossary service - terminology dictionaries.
"""

from datetime import datetime
from typing import Optional, List
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.glossary import (
    Glossary, GlossaryCategory, GlossaryEntry, GlossaryEntryComment
)
from app.schemas.advanced_features import (
    GlossaryCreate, GlossaryUpdate,
    GlossaryEntryCreate, GlossaryEntryUpdate,
    GlossaryCategoryCreate
)


class GlossaryService:
    """Service for glossary operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_glossary(
        self,
        data: GlossaryCreate,
        user_id: int
    ) -> Glossary:
        """Create a new glossary."""
        glossary = Glossary(
            course_id=data.course_id,
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            display_format=data.display_format,
            auto_linking=data.auto_linking,
            allow_student_entries=data.allow_student_entries,
            require_approval=data.require_approval,
            is_global=data.is_global,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(glossary)
        await self.db.commit()
        await self.db.refresh(glossary)
        return glossary

    async def get_glossary(self, glossary_id: int) -> Optional[Glossary]:
        """Get glossary by ID."""
        result = await self.db.execute(
            select(Glossary).where(Glossary.id == glossary_id)
        )
        return result.scalar_one_or_none()

    async def get_glossaries_by_course(
        self,
        course_id: int,
        include_global: bool = True
    ) -> List[Glossary]:
        """Get glossaries for a course."""
        conditions = [Glossary.course_id == course_id]
        if include_global:
            conditions = [or_(
                Glossary.course_id == course_id,
                Glossary.is_global == True
            )]

        result = await self.db.execute(
            select(Glossary).where(*conditions)
        )
        return list(result.scalars().all())

    async def get_global_glossaries(self) -> List[Glossary]:
        """Get all global glossaries."""
        result = await self.db.execute(
            select(Glossary).where(Glossary.is_global == True)
        )
        return list(result.scalars().all())

    async def update_glossary(
        self,
        glossary_id: int,
        data: GlossaryUpdate
    ) -> Optional[Glossary]:
        """Update glossary."""
        glossary = await self.get_glossary(glossary_id)
        if not glossary:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(glossary, key, value)
        glossary.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(glossary)
        return glossary

    async def delete_glossary(self, glossary_id: int) -> bool:
        """Delete glossary."""
        glossary = await self.get_glossary(glossary_id)
        if not glossary:
            return False

        await self.db.delete(glossary)
        await self.db.commit()
        return True

    async def create_category(
        self,
        data: GlossaryCategoryCreate
    ) -> GlossaryCategory:
        """Create a glossary category."""
        category = GlossaryCategory(
            glossary_id=data.glossary_id,
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            created_at=utc_now()
        )
        self.db.add(category)
        await self.db.commit()
        await self.db.refresh(category)
        return category

    async def get_categories(self, glossary_id: int) -> List[GlossaryCategory]:
        """Get categories for a glossary."""
        result = await self.db.execute(
            select(GlossaryCategory).where(
                GlossaryCategory.glossary_id == glossary_id
            )
        )
        return list(result.scalars().all())

    async def create_entry(
        self,
        data: GlossaryEntryCreate,
        user_id: int
    ) -> GlossaryEntry:
        """Create a glossary entry."""
        glossary = await self.get_glossary(data.glossary_id)

        entry = GlossaryEntry(
            glossary_id=data.glossary_id,
            category_id=data.category_id,
            term_ru=data.term_ru,
            term_tj=data.term_tj,
            definition_ru=data.definition_ru,
            definition_tj=data.definition_tj,
            aliases_ru=data.aliases_ru,
            aliases_tj=data.aliases_tj,
            keywords=data.keywords,
            approved=not glossary.require_approval,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(entry)
        await self.db.commit()
        await self.db.refresh(entry)
        return entry

    async def get_entry(self, entry_id: int) -> Optional[GlossaryEntry]:
        """Get entry by ID."""
        result = await self.db.execute(
            select(GlossaryEntry).where(GlossaryEntry.id == entry_id)
        )
        return result.scalar_one_or_none()

    async def get_entries(
        self,
        glossary_id: int,
        category_id: Optional[int] = None,
        letter: Optional[str] = None,
        approved_only: bool = True,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[GlossaryEntry]:
        """Get entries for a glossary with filtering."""
        query = select(GlossaryEntry).where(
            GlossaryEntry.glossary_id == glossary_id
        )

        if approved_only:
            query = query.where(GlossaryEntry.approved == True)

        if category_id:
            query = query.where(GlossaryEntry.category_id == category_id)

        if letter:
            query = query.where(
                or_(
                    GlossaryEntry.term_ru.ilike(f"{letter}%"),
                    GlossaryEntry.term_tj.ilike(f"{letter}%")
                )
            )

        if search:
            search_pattern = f"%{search}%"
            query = query.where(
                or_(
                    GlossaryEntry.term_ru.ilike(search_pattern),
                    GlossaryEntry.term_tj.ilike(search_pattern),
                    GlossaryEntry.definition_ru.ilike(search_pattern),
                    GlossaryEntry.definition_tj.ilike(search_pattern)
                )
            )

        query = query.order_by(GlossaryEntry.term_ru).offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def update_entry(
        self,
        entry_id: int,
        data: GlossaryEntryUpdate,
        user_id: int
    ) -> Optional[GlossaryEntry]:
        """Update glossary entry."""
        entry = await self.get_entry(entry_id)
        if not entry:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(entry, key, value)
        entry.updated_by = user_id
        entry.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(entry)
        return entry

    async def delete_entry(self, entry_id: int) -> bool:
        """Delete glossary entry."""
        entry = await self.get_entry(entry_id)
        if not entry:
            return False

        await self.db.delete(entry)
        await self.db.commit()
        return True

    async def approve_entry(
        self,
        entry_id: int,
        user_id: int
    ) -> Optional[GlossaryEntry]:
        """Approve a glossary entry."""
        entry = await self.get_entry(entry_id)
        if not entry:
            return None

        entry.approved = True
        entry.approved_by = user_id
        entry.approved_at = utc_now()
        entry.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(entry)
        return entry

    async def get_pending_entries(
        self,
        glossary_id: Optional[int] = None
    ) -> List[GlossaryEntry]:
        """Get entries pending approval."""
        query = select(GlossaryEntry).where(GlossaryEntry.approved == False)

        if glossary_id:
            query = query.where(GlossaryEntry.glossary_id == glossary_id)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def add_comment(
        self,
        entry_id: int,
        user_id: int,
        text: str
    ) -> GlossaryEntryComment:
        """Add comment to an entry."""
        comment = GlossaryEntryComment(
            entry_id=entry_id,
            user_id=user_id,
            text=text,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(comment)
        await self.db.commit()
        await self.db.refresh(comment)
        return comment

    async def get_comments(
        self,
        entry_id: int
    ) -> List[GlossaryEntryComment]:
        """Get comments for an entry."""
        result = await self.db.execute(
            select(GlossaryEntryComment)
            .where(GlossaryEntryComment.entry_id == entry_id)
            .order_by(GlossaryEntryComment.created_at)
        )
        return list(result.scalars().all())

    async def increment_view_count(self, entry_id: int) -> None:
        """Increment entry view count."""
        entry = await self.get_entry(entry_id)
        if entry:
            entry.view_count += 1
            await self.db.commit()

    async def get_auto_link_terms(
        self,
        course_id: int
    ) -> List[dict]:
        """Get terms for auto-linking in course content."""
        glossaries = await self.get_glossaries_by_course(course_id, include_global=True)
        glossary_ids = [g.id for g in glossaries if g.auto_linking]

        if not glossary_ids:
            return []

        result = await self.db.execute(
            select(GlossaryEntry).where(
                GlossaryEntry.glossary_id.in_(glossary_ids),
                GlossaryEntry.approved == True
            )
        )
        entries = result.scalars().all()

        terms = []
        for entry in entries:
            terms.append({
                "id": entry.id,
                "term_ru": entry.term_ru,
                "term_tj": entry.term_tj,
                "aliases_ru": entry.aliases_ru.split(",") if entry.aliases_ru else [],
                "aliases_tj": entry.aliases_tj.split(",") if entry.aliases_tj else [],
                "case_sensitive": entry.case_sensitive_linking,
                "full_match": entry.full_match_linking
            })

        return terms
