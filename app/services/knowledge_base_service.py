"""
Knowledge Base service.
"""

import json
import re
from datetime import datetime
from typing import Optional, List, Dict, Any
from app.utils.datetime_utils import utc_now
from sqlmodel import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge_base import (
    KBCategory, KBArticle, KBArticleVersion, KBAttachment,
    KBFeedback, KBSearch, KBBookmark, FAQItem,
    ArticleStatus, ArticleType
)
from app.schemas.knowledge_base import (
    CategoryCreate, CategoryUpdate, CategoryRead, CategoryTree,
    ArticleCreate, ArticleUpdate, ArticleRead, ArticleDetail,
    AttachmentCreate, FeedbackCreate, BookmarkCreate,
    FAQCreate, FAQUpdate, FAQRead,
    SearchRequest, SearchResult, KBStats, ArticleStats
)


class KnowledgeBaseService:
    """Knowledge Base service."""

    def __init__(self, db: AsyncSession):
        self.db = db

    def _generate_article_slug(self, title: str) -> str:
        translit_map = {
            "а": "a", "б": "b", "в": "v", "г": "g", "ғ": "gh", "д": "d", "е": "e",
            "ё": "yo", "ж": "zh", "з": "z", "и": "i", "й": "y", "ӣ": "i", "к": "k",
            "қ": "q", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
            "с": "s", "т": "t", "у": "u", "ӯ": "u", "ф": "f", "х": "kh", "ҳ": "h",
            "ц": "ts", "ч": "ch", "ҷ": "j", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y",
            "ь": "", "э": "e", "ю": "yu", "я": "ya",
        }

        transliterated = "".join(translit_map.get(char, char) for char in title.lower())
        slug = re.sub(r"[^a-z0-9\s-]", "", transliterated)
        slug = re.sub(r"[\s_]+", "-", slug)
        slug = re.sub(r"-+", "-", slug)
        slug = slug.strip("-")
        return slug or f"article-{int(utc_now().timestamp())}"

    async def _ensure_unique_article_slug(self, title: str, requested_slug: Optional[str] = None) -> str:
        base_slug = self._generate_article_slug(requested_slug or title)
        slug = base_slug
        counter = 2

        while True:
            result = await self.db.execute(
                select(KBArticle).where(KBArticle.slug == slug)
            )
            if result.scalar_one_or_none() is None:
                return slug
            slug = f"{base_slug}-{counter}"
            counter += 1

    # ============ Categories ============

    async def create_category(
        self,
        data: CategoryCreate,
        created_by: int
    ) -> KBCategory:
        """Create category."""
        category = KBCategory(
            parent_id=data.parent_id,
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            slug=data.slug,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            icon=data.icon,
            color=data.color,
            sort_order=data.sort_order,
            is_public=data.is_public,
            target_roles_json=json.dumps(data.target_roles) if data.target_roles else None,
            created_by=created_by
        )
        self.db.add(category)
        await self.db.commit()
        await self.db.refresh(category)
        return category

    async def get_categories(
        self,
        parent_id: Optional[int] = None,
        include_inactive: bool = False,
        language: str = "ru"
    ) -> List[Dict[str, Any]]:
        """Get categories."""
        query = select(KBCategory)

        if parent_id is not None:
            query = query.where(KBCategory.parent_id == parent_id)
        else:
            query = query.where(KBCategory.parent_id == None)

        if not include_inactive:
            query = query.where(KBCategory.is_active == True)

        query = query.order_by(KBCategory.sort_order, KBCategory.name_ru)

        result = await self.db.execute(query)
        categories = result.scalars().all()

        return [
            {
                **cat.__dict__,
                "name": cat.get_name(language),
                "description": cat.description_tj if language == "tj" and cat.description_tj else cat.description_ru
            }
            for cat in categories
        ]

    async def get_category_tree(
        self,
        language: str = "ru"
    ) -> List[Dict[str, Any]]:
        """Get full category tree."""
        # Get all categories
        result = await self.db.execute(
            select(KBCategory)
            .where(KBCategory.is_active == True)
            .order_by(KBCategory.sort_order)
        )
        all_categories = result.scalars().all()

        # Get real published article counts per category
        count_result = await self.db.execute(
            select(KBArticle.category_id, func.count(KBArticle.id))
            .where(KBArticle.status == "published")
            .group_by(KBArticle.category_id)
        )
        counts = dict(count_result.all())

        # Build tree
        categories_by_parent = {}
        for cat in all_categories:
            parent_id = cat.parent_id or 0
            if parent_id not in categories_by_parent:
                categories_by_parent[parent_id] = []
            categories_by_parent[parent_id].append(cat)

        def build_tree(parent_id: int = 0) -> List[Dict]:
            children = categories_by_parent.get(parent_id, [])
            return [
                {
                    "id": cat.id,
                    "name": cat.get_name(language),
                    "slug": cat.slug,
                    "icon": cat.icon,
                    "color": cat.color,
                    "article_count": counts.get(cat.id, 0),
                    "children": build_tree(cat.id)
                }
                for cat in children
            ]

        return build_tree(0)

    async def update_category(
        self,
        category_id: int,
        data: CategoryUpdate
    ) -> KBCategory:
        """Update category."""
        result = await self.db.execute(
            select(KBCategory).where(KBCategory.id == category_id)
        )
        category = result.scalar_one_or_none()
        if not category:
            raise ValueError("Category not found")

        update_data = data.model_dump(exclude_unset=True)
        if "target_roles" in update_data:
            update_data["target_roles_json"] = json.dumps(update_data.pop("target_roles"))

        for key, value in update_data.items():
            setattr(category, key, value)

        category.updated_at = utc_now()
        self.db.add(category)
        await self.db.commit()
        await self.db.refresh(category)
        return category

    async def delete_category(self, category_id: int):
        """Delete category (archive)."""
        result = await self.db.execute(
            select(KBCategory).where(KBCategory.id == category_id)
        )
        category = result.scalar_one_or_none()
        if category:
            category.is_active = False
            category.updated_at = utc_now()
            self.db.add(category)
            await self.db.commit()

    # ============ Articles ============

    async def create_article(
        self,
        data: ArticleCreate,
        created_by: int
    ) -> KBArticle:
        """Create article."""
        slug = await self._ensure_unique_article_slug(
            title=data.title_ru,
            requested_slug=data.slug,
        )

        article = KBArticle(
            category_id=data.category_id,
            title_ru=data.title_ru,
            title_tj=data.title_tj,
            slug=slug,
            content_ru=data.content_ru,
            content_tj=data.content_tj,
            excerpt_ru=data.excerpt_ru,
            excerpt_tj=data.excerpt_tj,
            article_type=data.article_type,
            tags_json=json.dumps(data.tags) if data.tags else None,
            cover_image_url=data.cover_image_url,
            is_public=data.is_public,
            target_roles_json=json.dumps(data.target_roles) if data.target_roles else None,
            related_course_id=data.related_course_id,
            related_article_ids_json=json.dumps(data.related_article_ids) if data.related_article_ids else None,
            created_by=created_by
        )
        self.db.add(article)
        await self.db.flush()

        # Update category count
        await self._update_category_count(data.category_id)

        await self.db.commit()
        await self.db.refresh(article)
        return article

    async def get_articles(
        self,
        category_id: Optional[int] = None,
        article_type: Optional[ArticleType] = None,
        status: Optional[ArticleStatus] = None,
        search: Optional[str] = None,
        tags: Optional[List[str]] = None,
        featured_only: bool = False,
        skip: int = 0,
        limit: int = 20,
        language: str = "ru",
        include_all_statuses: bool = False
    ) -> List[Dict[str, Any]]:
        """Get articles."""
        query = select(KBArticle)

        if category_id:
            query = query.where(KBArticle.category_id == category_id)
        if article_type:
            query = query.where(KBArticle.article_type == article_type)
        if status:
            query = query.where(KBArticle.status == status)
        elif not include_all_statuses:
            query = query.where(KBArticle.status == "published")
        if featured_only:
            query = query.where(KBArticle.is_featured == True)
        if search:
            search_pattern = f"%{search}%"
            query = query.where(
                or_(
                    KBArticle.title_ru.ilike(search_pattern),
                    KBArticle.title_tj.ilike(search_pattern),
                    KBArticle.content_ru.ilike(search_pattern)
                )
            )

        query = query.order_by(
            KBArticle.is_pinned.desc(),
            KBArticle.sort_order,
            KBArticle.published_at.desc()
        ).offset(skip).limit(limit)

        result = await self.db.execute(query)
        articles = result.scalars().all()

        # Get category names
        category_ids = list({a.category_id for a in articles if a.category_id is not None})
        categories = {}
        if category_ids:
            cat_result = await self.db.execute(
                select(KBCategory).where(KBCategory.id.in_(category_ids))
            )
            for cat in cat_result.scalars().all():
                categories[cat.id] = cat.get_name(language)

        return [
            {
                "id": art.id,
                "category_id": art.category_id,
                "category_name": categories.get(art.category_id),
                "title": art.get_title(language),
                "slug": art.slug,
                "excerpt": art.excerpt_tj if language == "tj" and art.excerpt_tj else art.excerpt_ru,
                "article_type": art.article_type,
                "status": art.status,
                "cover_image_url": art.cover_image_url,
                "tags": json.loads(art.tags_json) if art.tags_json else None,
                "is_featured": art.is_featured,
                "is_pinned": art.is_pinned,
                "view_count": art.view_count,
                "helpful_count": art.helpful_count,
                "not_helpful_count": art.not_helpful_count,
                "version": art.version,
                "author_name": None,
                "created_at": art.created_at,
                "published_at": art.published_at,
            }
            for art in articles
        ]

    async def get_article_detail(
        self,
        article_id: Optional[int] = None,
        slug: Optional[str] = None,
        user_id: Optional[int] = None,
        language: str = "ru"
    ) -> Dict[str, Any]:
        """Get article with full details."""
        query = select(KBArticle)
        if article_id:
            query = query.where(KBArticle.id == article_id)
        elif slug:
            query = query.where(KBArticle.slug == slug)
        else:
            raise ValueError("article_id or slug required")

        result = await self.db.execute(query)
        article = result.scalar_one_or_none()
        if not article:
            raise ValueError("Article not found")

        # Increment view count
        article.view_count += 1
        self.db.add(article)

        # Get category
        category = None
        if article.category_id is not None:
            cat_result = await self.db.execute(
                select(KBCategory).where(KBCategory.id == article.category_id)
            )
            category = cat_result.scalar_one_or_none()

        # Get attachments
        attach_result = await self.db.execute(
            select(KBAttachment)
            .where(KBAttachment.article_id == article.id)
            .order_by(KBAttachment.sort_order)
        )
        attachments = attach_result.scalars().all()

        # Get user feedback
        user_feedback = None
        is_bookmarked = False
        if user_id:
            feedback_result = await self.db.execute(
                select(KBFeedback).where(
                    KBFeedback.article_id == article.id,
                    KBFeedback.user_id == user_id
                )
            )
            feedback = feedback_result.scalar_one_or_none()
            if feedback:
                user_feedback = feedback.is_helpful

            bookmark_result = await self.db.execute(
                select(KBBookmark).where(
                    KBBookmark.article_id == article.id,
                    KBBookmark.user_id == user_id
                )
            )
            is_bookmarked = bookmark_result.scalar_one_or_none() is not None

        # Get related articles
        related_articles = []
        if article.related_article_ids_json:
            related_ids = json.loads(article.related_article_ids_json)
            if related_ids:
                rel_result = await self.db.execute(
                    select(KBArticle)
                    .where(KBArticle.id.in_(related_ids), KBArticle.status == "published")
                )
                for rel in rel_result.scalars().all():
                    related_articles.append({
                        "id": rel.id,
                        "title": rel.get_title(language),
                        "slug": rel.slug
                    })

        await self.db.commit()

        return {
            **article.__dict__,
            "title": article.get_title(language),
            "content": article.get_content(language),
            "excerpt": article.excerpt_tj if language == "tj" and article.excerpt_tj else article.excerpt_ru,
            "category_name": category.get_name(language) if category else None,
            "tags": json.loads(article.tags_json) if article.tags_json else None,
            "attachments": attachments,
            "related_articles": related_articles,
            "user_feedback": user_feedback,
            "is_bookmarked": is_bookmarked
        }

    async def update_article(
        self,
        article_id: int,
        data: ArticleUpdate,
        updated_by: int
    ) -> KBArticle:
        """Update article with version tracking."""
        result = await self.db.execute(
            select(KBArticle).where(KBArticle.id == article_id)
        )
        article = result.scalar_one_or_none()
        if not article:
            raise ValueError("Article not found")

        # Save version if content changed
        if data.content_ru or data.content_tj or data.title_ru or data.title_tj:
            version = KBArticleVersion(
                article_id=article.id,
                version=article.version,
                title_ru=article.title_ru,
                title_tj=article.title_tj,
                content_ru=article.content_ru,
                content_tj=article.content_tj,
                change_summary=data.change_summary,
                changed_by=updated_by
            )
            self.db.add(version)
            article.version += 1

        old_category_id = article.category_id

        update_data = data.model_dump(exclude_unset=True, exclude={"change_summary"})
        if "tags" in update_data:
            update_data["tags_json"] = json.dumps(update_data.pop("tags"))
        if "target_roles" in update_data:
            update_data["target_roles_json"] = json.dumps(update_data.pop("target_roles"))
        if "related_article_ids" in update_data:
            update_data["related_article_ids_json"] = json.dumps(update_data.pop("related_article_ids"))

        for key, value in update_data.items():
            setattr(article, key, value)

        article.updated_by = updated_by
        article.updated_at = utc_now()
        self.db.add(article)

        # Update category counts if changed
        if "category_id" in update_data and update_data["category_id"] != old_category_id:
            await self._update_category_count(old_category_id)
            await self._update_category_count(update_data["category_id"])

        await self.db.commit()
        await self.db.refresh(article)
        return article

    async def publish_article(self, article_id: int, published_by: int) -> KBArticle:
        """Publish article."""
        result = await self.db.execute(
            select(KBArticle).where(KBArticle.id == article_id)
        )
        article = result.scalar_one_or_none()
        if not article:
            raise ValueError("Article not found")

        article.status = "published"
        article.published_at = utc_now()
        article.updated_by = published_by
        article.updated_at = utc_now()
        self.db.add(article)

        await self._update_category_count(article.category_id)
        await self.db.commit()
        return article

    async def archive_article(self, article_id: int, updated_by: int) -> KBArticle:
        """Archive article."""
        result = await self.db.execute(
            select(KBArticle).where(KBArticle.id == article_id)
        )
        article = result.scalar_one_or_none()
        if not article:
            raise ValueError("Article not found")

        article.status = "archived"
        article.updated_by = updated_by
        article.updated_at = utc_now()
        self.db.add(article)

        await self._update_category_count(article.category_id)
        await self.db.commit()
        return article

    async def delete_article(self, article_id: int):
        """Delete article permanently."""
        result = await self.db.execute(
            select(KBArticle).where(KBArticle.id == article_id)
        )
        article = result.scalar_one_or_none()
        if not article:
            raise ValueError("Article not found")

        category_id = article.category_id

        # Delete related data
        await self.db.execute(
            select(KBArticleVersion).where(KBArticleVersion.article_id == article_id)
        )
        from sqlalchemy import delete as sa_delete
        await self.db.execute(sa_delete(KBArticleVersion).where(KBArticleVersion.article_id == article_id))
        await self.db.execute(sa_delete(KBAttachment).where(KBAttachment.article_id == article_id))
        await self.db.execute(sa_delete(KBFeedback).where(KBFeedback.article_id == article_id))
        await self.db.execute(sa_delete(KBBookmark).where(KBBookmark.article_id == article_id))

        await self.db.delete(article)
        await self._update_category_count(category_id)
        await self.db.commit()

    async def get_article_versions(self, article_id: int) -> List[KBArticleVersion]:
        """Get article version history."""
        result = await self.db.execute(
            select(KBArticleVersion)
            .where(KBArticleVersion.article_id == article_id)
            .order_by(KBArticleVersion.version.desc())
        )
        return result.scalars().all()

    async def _update_category_count(self, category_id: Optional[int]):
        """Update category article count."""
        if category_id is None:
            return

        result = await self.db.execute(
            select(func.count(KBArticle.id))
            .where(
                KBArticle.category_id == category_id,
                KBArticle.status == "published"
            )
        )
        count = result.scalar() or 0

        cat_result = await self.db.execute(
            select(KBCategory).where(KBCategory.id == category_id)
        )
        category = cat_result.scalar_one_or_none()
        if category:
            category.article_count = count
            self.db.add(category)

    async def recalculate_all_category_counts(self):
        """Recalculate article_count for all categories."""
        result = await self.db.execute(
            select(KBCategory).where(KBCategory.is_active == True)
        )
        categories = result.scalars().all()
        for cat in categories:
            await self._update_category_count(cat.id)
        await self.db.commit()
        return len(categories)

    # ============ Attachments ============

    async def add_attachment(
        self,
        article_id: int,
        data: AttachmentCreate,
        uploaded_by: int
    ) -> KBAttachment:
        """Add attachment to article."""
        attachment = KBAttachment(
            article_id=article_id,
            file_name=data.file_name,
            file_url=data.file_url,
            file_type=data.file_type,
            file_size=data.file_size,
            title=data.title,
            description=data.description,
            sort_order=data.sort_order,
            uploaded_by=uploaded_by
        )
        self.db.add(attachment)
        await self.db.commit()
        await self.db.refresh(attachment)
        return attachment

    async def delete_attachment(self, attachment_id: int):
        """Delete attachment."""
        result = await self.db.execute(
            select(KBAttachment).where(KBAttachment.id == attachment_id)
        )
        attachment = result.scalar_one_or_none()
        if attachment:
            await self.db.delete(attachment)
            await self.db.commit()

    # ============ Feedback ============

    async def submit_feedback(
        self,
        article_id: int,
        user_id: int,
        data: FeedbackCreate
    ) -> KBFeedback:
        """Submit article feedback."""
        # Check existing
        result = await self.db.execute(
            select(KBFeedback).where(
                KBFeedback.article_id == article_id,
                KBFeedback.user_id == user_id
            )
        )
        feedback = result.scalar_one_or_none()

        # Get article for stats update
        art_result = await self.db.execute(
            select(KBArticle).where(KBArticle.id == article_id)
        )
        article = art_result.scalar_one_or_none()
        if not article:
            raise ValueError("Article not found")

        if feedback:
            # Update existing - adjust counts
            if feedback.is_helpful != data.is_helpful:
                if feedback.is_helpful:
                    article.helpful_count -= 1
                    article.not_helpful_count += 1
                else:
                    article.helpful_count += 1
                    article.not_helpful_count -= 1
            feedback.is_helpful = data.is_helpful
            feedback.comment = data.comment
        else:
            # New feedback
            feedback = KBFeedback(
                article_id=article_id,
                user_id=user_id,
                is_helpful=data.is_helpful,
                comment=data.comment
            )
            if data.is_helpful:
                article.helpful_count += 1
            else:
                article.not_helpful_count += 1

        self.db.add(feedback)
        self.db.add(article)
        await self.db.commit()
        await self.db.refresh(feedback)
        return feedback

    # ============ Bookmarks ============

    async def add_bookmark(
        self,
        article_id: int,
        user_id: int,
        data: BookmarkCreate
    ) -> KBBookmark:
        """Bookmark article."""
        # Check existing
        result = await self.db.execute(
            select(KBBookmark).where(
                KBBookmark.article_id == article_id,
                KBBookmark.user_id == user_id
            )
        )
        if result.scalar_one_or_none():
            raise ValueError("Already bookmarked")

        bookmark = KBBookmark(
            article_id=article_id,
            user_id=user_id,
            note=data.note
        )
        self.db.add(bookmark)
        await self.db.commit()
        await self.db.refresh(bookmark)
        return bookmark

    async def get_bookmarks(
        self,
        user_id: int,
        skip: int = 0,
        limit: int = 20,
        language: str = "ru"
    ) -> List[Dict[str, Any]]:
        """Get user bookmarks."""
        result = await self.db.execute(
            select(KBBookmark, KBArticle)
            .join(KBArticle)
            .where(KBBookmark.user_id == user_id)
            .order_by(KBBookmark.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        bookmarks = result.all()

        return [
            {
                "id": bm.id,
                "article_id": bm.article_id,
                "article_title": art.get_title(language),
                "article_slug": art.slug,
                "note": bm.note,
                "created_at": bm.created_at
            }
            for bm, art in bookmarks
        ]

    async def delete_bookmark(self, article_id: int, user_id: int):
        """Remove bookmark."""
        result = await self.db.execute(
            select(KBBookmark).where(
                KBBookmark.article_id == article_id,
                KBBookmark.user_id == user_id
            )
        )
        bookmark = result.scalar_one_or_none()
        if bookmark:
            await self.db.delete(bookmark)
            await self.db.commit()

    # ============ FAQ ============

    async def create_faq(self, data: FAQCreate, created_by: int) -> FAQItem:
        """Create FAQ."""
        faq = FAQItem(
            category_id=data.category_id,
            question_ru=data.question_ru,
            question_tj=data.question_tj,
            answer_ru=data.answer_ru,
            answer_tj=data.answer_tj,
            sort_order=data.sort_order,
            is_featured=data.is_featured,
            target_roles_json=json.dumps(data.target_roles) if data.target_roles else None,
            created_by=created_by
        )
        self.db.add(faq)
        await self.db.commit()
        await self.db.refresh(faq)
        return faq

    async def get_faqs(
        self,
        category_id: Optional[int] = None,
        featured_only: bool = False,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 50,
        language: str = "ru"
    ) -> List[Dict[str, Any]]:
        """Get FAQs."""
        query = select(FAQItem).where(FAQItem.is_active == True)

        if category_id:
            query = query.where(FAQItem.category_id == category_id)
        if featured_only:
            query = query.where(FAQItem.is_featured == True)
        if search:
            search_pattern = f"%{search}%"
            query = query.where(
                or_(
                    FAQItem.question_ru.ilike(search_pattern),
                    FAQItem.question_tj.ilike(search_pattern),
                    FAQItem.answer_ru.ilike(search_pattern)
                )
            )

        query = query.order_by(FAQItem.sort_order, FAQItem.created_at.desc()).offset(skip).limit(limit)

        result = await self.db.execute(query)
        faqs = result.scalars().all()

        # Get category names
        category_ids = [f.category_id for f in faqs if f.category_id]
        categories = {}
        if category_ids:
            cat_result = await self.db.execute(
                select(KBCategory).where(KBCategory.id.in_(category_ids))
            )
            for cat in cat_result.scalars().all():
                categories[cat.id] = cat.get_name(language)

        return [
            {
                **faq.__dict__,
                "question": faq.get_question(language),
                "answer": faq.get_answer(language),
                "category_name": categories.get(faq.category_id) if faq.category_id else None
            }
            for faq in faqs
        ]

    async def update_faq(self, faq_id: int, data: FAQUpdate) -> FAQItem:
        """Update FAQ."""
        result = await self.db.execute(
            select(FAQItem).where(FAQItem.id == faq_id)
        )
        faq = result.scalar_one_or_none()
        if not faq:
            raise ValueError("FAQ not found")

        update_data = data.model_dump(exclude_unset=True)
        if "target_roles" in update_data:
            update_data["target_roles_json"] = json.dumps(update_data.pop("target_roles"))

        for key, value in update_data.items():
            setattr(faq, key, value)

        faq.updated_at = utc_now()
        self.db.add(faq)
        await self.db.commit()
        await self.db.refresh(faq)
        return faq

    async def delete_faq(self, faq_id: int):
        """Delete FAQ (deactivate)."""
        result = await self.db.execute(
            select(FAQItem).where(FAQItem.id == faq_id)
        )
        faq = result.scalar_one_or_none()
        if faq:
            faq.is_active = False
            faq.updated_at = utc_now()
            self.db.add(faq)
            await self.db.commit()

    # ============ Search ============

    async def search(
        self,
        request: SearchRequest,
        user_id: Optional[int] = None,
        language: str = "ru"
    ) -> SearchResult:
        """Search articles and FAQs."""
        search_pattern = f"%{request.query}%"

        # Search articles
        article_query = select(KBArticle).where(
            KBArticle.status == "published",
            or_(
                KBArticle.title_ru.ilike(search_pattern),
                KBArticle.title_tj.ilike(search_pattern),
                KBArticle.content_ru.ilike(search_pattern),
                KBArticle.content_tj.ilike(search_pattern)
            )
        )
        if request.category_id:
            article_query = article_query.where(KBArticle.category_id == request.category_id)
        if request.article_type:
            article_query = article_query.where(KBArticle.article_type == request.article_type)

        article_query = article_query.limit(20)
        article_result = await self.db.execute(article_query)
        articles = article_result.scalars().all()

        # Search FAQs
        faq_query = select(FAQItem).where(
            FAQItem.is_active == True,
            or_(
                FAQItem.question_ru.ilike(search_pattern),
                FAQItem.question_tj.ilike(search_pattern),
                FAQItem.answer_ru.ilike(search_pattern)
            )
        ).limit(10)
        faq_result = await self.db.execute(faq_query)
        faqs = faq_result.scalars().all()

        # Get category names for search results
        category_ids = list(set(a.category_id for a in articles if a.category_id))
        categories = {}
        if category_ids:
            cat_result = await self.db.execute(
                select(KBCategory).where(KBCategory.id.in_(category_ids))
            )
            for cat in cat_result.scalars().all():
                categories[cat.id] = cat.get_name(language)

        # Log search
        search_log = KBSearch(
            user_id=user_id,
            query=request.query,
            results_count=len(articles) + len(faqs)
        )
        self.db.add(search_log)
        await self.db.commit()

        return SearchResult(
            articles=[
                ArticleRead(
                    id=a.id,
                    category_id=a.category_id,
                    category_name=categories.get(a.category_id),
                    title=a.get_title(language),
                    slug=a.slug,
                    excerpt=a.excerpt_tj if language == "tj" and a.excerpt_tj else a.excerpt_ru,
                    article_type=a.article_type,
                    status=a.status,
                    cover_image_url=a.cover_image_url,
                    is_featured=a.is_featured,
                    is_pinned=a.is_pinned,
                    view_count=a.view_count,
                    helpful_count=a.helpful_count,
                    not_helpful_count=a.not_helpful_count,
                    version=a.version,
                    created_at=a.created_at,
                    published_at=a.published_at
                )
                for a in articles
            ],
            faqs=[
                FAQRead(
                    id=f.id,
                    category_id=f.category_id,
                    question=f.get_question(language),
                    answer=f.get_answer(language),
                    sort_order=f.sort_order,
                    is_featured=f.is_featured,
                    view_count=f.view_count,
                    helpful_count=f.helpful_count,
                    created_at=f.created_at
                )
                for f in faqs
            ],
            total_count=len(articles) + len(faqs),
            query=request.query
        )

    # ============ Stats ============

    async def get_stats(self) -> KBStats:
        """Get knowledge base statistics."""
        # Categories
        cat_result = await self.db.execute(
            select(func.count(KBCategory.id)).where(KBCategory.is_active == True)
        )
        total_categories = cat_result.scalar() or 0

        # Articles
        art_result = await self.db.execute(
            select(func.count(KBArticle.id))
        )
        total_articles = art_result.scalar() or 0

        pub_result = await self.db.execute(
            select(func.count(KBArticle.id)).where(KBArticle.status == "published")
        )
        published_articles = pub_result.scalar() or 0

        # FAQs
        faq_result = await self.db.execute(
            select(func.count(FAQItem.id)).where(FAQItem.is_active == True)
        )
        total_faqs = faq_result.scalar() or 0

        # Views
        views_result = await self.db.execute(
            select(func.sum(KBArticle.view_count))
        )
        total_views = views_result.scalar() or 0

        # Searches
        search_result = await self.db.execute(
            select(func.count(KBSearch.id))
        )
        total_searches = search_result.scalar() or 0

        # Top articles
        top_result = await self.db.execute(
            select(KBArticle)
            .where(KBArticle.status == "published")
            .order_by(KBArticle.view_count.desc())
            .limit(5)
        )
        top_articles = top_result.scalars().all()

        # Feedback summary
        helpful_result = await self.db.execute(
            select(func.sum(KBArticle.helpful_count), func.sum(KBArticle.not_helpful_count))
        )
        helpful_row = helpful_result.first()
        helpful = helpful_row[0] or 0
        not_helpful = helpful_row[1] or 0

        return KBStats(
            total_categories=total_categories,
            total_articles=total_articles,
            published_articles=published_articles,
            total_faqs=total_faqs,
            total_views=total_views,
            total_searches=total_searches,
            top_articles=[
                ArticleRead(
                    id=a.id,
                    category_id=a.category_id,
                    title=a.title_ru,
                    slug=a.slug,
                    article_type=a.article_type,
                    status=a.status,
                    is_featured=a.is_featured,
                    is_pinned=a.is_pinned,
                    view_count=a.view_count,
                    helpful_count=a.helpful_count,
                    not_helpful_count=a.not_helpful_count,
                    version=a.version,
                    created_at=a.created_at,
                    published_at=a.published_at
                )
                for a in top_articles
            ],
            recent_searches=[],
            feedback_summary={
                "helpful": helpful,
                "not_helpful": not_helpful,
                "helpful_percent": round(helpful / (helpful + not_helpful) * 100, 1) if (helpful + not_helpful) > 0 else 0
            }
        )
