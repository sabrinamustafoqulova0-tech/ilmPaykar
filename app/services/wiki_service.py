"""
Wiki service - collaborative document editing.
"""

from datetime import datetime
from typing import Optional, List
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
import re

from app.models.wiki import (
    Wiki, WikiPage, WikiPageVersion, WikiPageLink,
    WikiMode, WikiFormat
)
from app.schemas.advanced_features import (
    WikiCreate, WikiUpdate, WikiPageCreate, WikiPageUpdate
)


class WikiService:
    """Service for wiki operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    def _generate_slug(self, title: str) -> str:
        """Generate URL-friendly slug from title."""
        slug = title.lower()
        slug = re.sub(r'[^a-z0-9\s-]', '', slug)
        slug = re.sub(r'[\s_]+', '-', slug)
        slug = re.sub(r'-+', '-', slug)
        return slug.strip('-')

    async def create_wiki(
        self,
        data: WikiCreate,
        user_id: int
    ) -> Wiki:
        """Create a new wiki."""
        wiki = Wiki(
            course_id=data.course_id,
            title_ru=data.title_ru,
            title_tj=data.title_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            mode=data.mode,
            first_page_title_ru=data.first_page_title_ru,
            first_page_title_tj=data.first_page_title_tj,
            default_format=data.default_format,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(wiki)
        await self.db.commit()
        await self.db.refresh(wiki)

        # Create first page if title provided
        if data.first_page_title_ru:
            first_page = WikiPage(
                wiki_id=wiki.id,
                title_ru=data.first_page_title_ru,
                title_tj=data.first_page_title_tj or data.first_page_title_ru,
                slug=self._generate_slug(data.first_page_title_ru),
                format=data.default_format,
                created_by=user_id,
                created_at=utc_now(),
                updated_at=utc_now()
            )
            self.db.add(first_page)
            await self.db.commit()

        return wiki

    async def get_wiki(self, wiki_id: int) -> Optional[Wiki]:
        """Get wiki by ID."""
        result = await self.db.execute(
            select(Wiki).where(Wiki.id == wiki_id)
        )
        return result.scalar_one_or_none()

    async def get_wikis_by_course(self, course_id: int) -> List[Wiki]:
        """Get all wikis for a course."""
        result = await self.db.execute(
            select(Wiki).where(Wiki.course_id == course_id)
        )
        return list(result.scalars().all())

    async def update_wiki(
        self,
        wiki_id: int,
        data: WikiUpdate
    ) -> Optional[Wiki]:
        """Update wiki."""
        wiki = await self.get_wiki(wiki_id)
        if not wiki:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(wiki, key, value)
        wiki.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(wiki)
        return wiki

    async def delete_wiki(self, wiki_id: int) -> bool:
        """Delete wiki and all pages."""
        wiki = await self.get_wiki(wiki_id)
        if not wiki:
            return False

        await self.db.delete(wiki)
        await self.db.commit()
        return True

    async def create_page(
        self,
        data: WikiPageCreate,
        user_id: int
    ) -> WikiPage:
        """Create a new wiki page."""
        slug = self._generate_slug(data.title_ru)

        # Ensure unique slug within wiki
        base_slug = slug
        counter = 1
        while True:
            result = await self.db.execute(
                select(WikiPage).where(
                    WikiPage.wiki_id == data.wiki_id,
                    WikiPage.slug == slug
                )
            )
            if not result.scalar_one_or_none():
                break
            slug = f"{base_slug}-{counter}"
            counter += 1

        page = WikiPage(
            wiki_id=data.wiki_id,
            parent_id=data.parent_id,
            title_ru=data.title_ru,
            title_tj=data.title_tj,
            slug=slug,
            content_ru=data.content_ru,
            content_tj=data.content_tj,
            format=data.format,
            version=1,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(page)
        await self.db.commit()
        await self.db.refresh(page)

        # Create initial version
        version = WikiPageVersion(
            page_id=page.id,
            version_number=1,
            title_ru=data.title_ru,
            title_tj=data.title_tj,
            content_ru=data.content_ru,
            content_tj=data.content_tj,
            change_summary="Initial version",
            edited_by=user_id,
            created_at=utc_now()
        )
        self.db.add(version)
        await self.db.commit()

        return page

    async def get_page(self, page_id: int) -> Optional[WikiPage]:
        """Get page by ID."""
        result = await self.db.execute(
            select(WikiPage).where(WikiPage.id == page_id)
        )
        return result.scalar_one_or_none()

    async def get_page_by_slug(
        self,
        wiki_id: int,
        slug: str
    ) -> Optional[WikiPage]:
        """Get page by slug."""
        result = await self.db.execute(
            select(WikiPage).where(
                WikiPage.wiki_id == wiki_id,
                WikiPage.slug == slug
            )
        )
        return result.scalar_one_or_none()

    async def get_pages(
        self,
        wiki_id: int,
        parent_id: Optional[int] = None
    ) -> List[WikiPage]:
        """Get pages for a wiki."""
        query = select(WikiPage).where(WikiPage.wiki_id == wiki_id)

        if parent_id is not None:
            query = query.where(WikiPage.parent_id == parent_id)
        else:
            query = query.where(WikiPage.parent_id.is_(None))

        query = query.order_by(WikiPage.sort_order)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def update_page(
        self,
        page_id: int,
        data: WikiPageUpdate,
        user_id: int
    ) -> Optional[WikiPage]:
        """Update wiki page and create version."""
        page = await self.get_page(page_id)
        if not page:
            return None

        # Check lock
        if page.is_locked and page.locked_by != user_id:
            return None

        # Create version before updating
        version = WikiPageVersion(
            page_id=page.id,
            version_number=page.version + 1,
            title_ru=data.title_ru or page.title_ru,
            title_tj=data.title_tj or page.title_tj,
            content_ru=data.content_ru or page.content_ru,
            content_tj=data.content_tj or page.content_tj,
            change_summary=data.change_summary,
            edited_by=user_id,
            created_at=utc_now()
        )
        self.db.add(version)

        # Update page
        update_data = data.model_dump(exclude_unset=True, exclude={'change_summary'})
        for key, value in update_data.items():
            setattr(page, key, value)
        page.version += 1
        page.last_edited_by = user_id
        page.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(page)
        return page

    async def delete_page(self, page_id: int) -> bool:
        """Delete wiki page."""
        page = await self.get_page(page_id)
        if not page:
            return False

        await self.db.delete(page)
        await self.db.commit()
        return True

    async def lock_page(
        self,
        page_id: int,
        user_id: int,
        duration_minutes: int = 30
    ) -> bool:
        """Lock a page for editing."""
        page = await self.get_page(page_id)
        if not page:
            return False

        # Check if already locked by someone else
        if page.is_locked and page.locked_by != user_id:
            if page.locked_until and page.locked_until > utc_now():
                return False

        from datetime import timedelta
        page.is_locked = True
        page.locked_by = user_id
        page.locked_until = utc_now() + timedelta(minutes=duration_minutes)

        await self.db.commit()
        return True

    async def unlock_page(self, page_id: int, user_id: int) -> bool:
        """Unlock a page."""
        page = await self.get_page(page_id)
        if not page:
            return False

        if page.locked_by != user_id:
            return False

        page.is_locked = False
        page.locked_by = None
        page.locked_until = None

        await self.db.commit()
        return True

    async def get_page_versions(
        self,
        page_id: int,
        limit: int = 50
    ) -> List[WikiPageVersion]:
        """Get version history for a page."""
        result = await self.db.execute(
            select(WikiPageVersion)
            .where(WikiPageVersion.page_id == page_id)
            .order_by(WikiPageVersion.version_number.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def revert_to_version(
        self,
        page_id: int,
        version_number: int,
        user_id: int
    ) -> Optional[WikiPage]:
        """Revert page to a specific version."""
        result = await self.db.execute(
            select(WikiPageVersion).where(
                WikiPageVersion.page_id == page_id,
                WikiPageVersion.version_number == version_number
            )
        )
        version = result.scalar_one_or_none()

        if not version:
            return None

        update_data = WikiPageUpdate(
            title_ru=version.title_ru,
            title_tj=version.title_tj,
            content_ru=version.content_ru,
            content_tj=version.content_tj,
            change_summary=f"Reverted to version {version_number}"
        )

        return await self.update_page(page_id, update_data, user_id)

    async def increment_view_count(self, page_id: int) -> None:
        """Increment page view count."""
        page = await self.get_page(page_id)
        if page:
            page.view_count += 1
            await self.db.commit()
