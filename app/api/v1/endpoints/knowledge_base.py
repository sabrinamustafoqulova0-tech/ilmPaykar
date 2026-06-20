"""
Knowledge Base / Wiki API endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List

from app.core.database import get_db
from app.core.security import get_current_user, get_current_user_optional, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.knowledge_base import ArticleStatus, ArticleType
from app.services.knowledge_base_service import KnowledgeBaseService
from app.schemas.knowledge_base import (
    CategoryCreate, CategoryUpdate, CategoryRead,
    ArticleCreate, ArticleUpdate, ArticleRead, ArticleDetail, ArticleVersionRead,
    AttachmentCreate, AttachmentRead,
    FeedbackCreate, BookmarkCreate, BookmarkRead,
    FAQCreate, FAQUpdate, FAQRead,
    SearchRequest, SearchResult, KBStats
)

router = APIRouter()


# ============ Categories ============

@router.get("/categories", response_model=List[CategoryRead])
async def get_categories(
    parent_id: Optional[int] = None,
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional)
):
    """Get categories."""
    service = KnowledgeBaseService(db)
    return await service.get_categories(parent_id, language=language)


@router.get("/categories/tree")
async def get_category_tree(
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional)
):
    """Get full category tree."""
    service = KnowledgeBaseService(db)
    return await service.get_category_tree(language)


@router.post("/categories", response_model=CategoryRead)
async def create_category(
    data: CategoryCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Create category (admin)."""
    service = KnowledgeBaseService(db)
    category = await service.create_category(data, current_user.id)
    return {
        **category.__dict__,
        "name": category.name_ru,
        "description": category.description_ru
    }


@router.patch("/categories/{category_id}", response_model=CategoryRead)
async def update_category(
    category_id: int,
    data: CategoryUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Update category (admin)."""
    service = KnowledgeBaseService(db)
    try:
        category = await service.update_category(category_id, data)
        return {
            **category.__dict__,
            "name": category.name_ru,
            "description": category.description_ru
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete("/categories/{category_id}")
async def delete_category(
    category_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Delete category (admin)."""
    service = KnowledgeBaseService(db)
    await service.delete_category(category_id)
    return {"message": "Category deleted"}


# ============ Articles ============

@router.get("/articles", response_model=List[ArticleRead])
async def get_articles(
    category_id: Optional[int] = None,
    article_type: Optional[ArticleType] = None,
    search: Optional[str] = None,
    featured_only: bool = False,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional)
):
    """Get published articles."""
    service = KnowledgeBaseService(db)
    return await service.get_articles(
        category_id=category_id,
        article_type=article_type,
        search=search,
        featured_only=featured_only,
        skip=skip,
        limit=limit,
        language=language
    )


@router.get("/articles/admin", response_model=List[ArticleRead])
async def get_articles_admin(
    category_id: Optional[int] = None,
    status: Optional[ArticleStatus] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get all articles including drafts (admin)."""
    service = KnowledgeBaseService(db)
    return await service.get_articles(
        category_id=category_id,
        status=status,
        skip=skip,
        limit=limit,
        language=language,
        include_all_statuses=True
    )


@router.get("/articles/{article_id}", response_model=ArticleDetail)
async def get_article(
    article_id: int,
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional)
):
    """Get article by ID."""
    service = KnowledgeBaseService(db)
    try:
        user_id = current_user.id if current_user else None
        return await service.get_article_detail(
            article_id=article_id,
            user_id=user_id,
            language=language
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/articles/slug/{slug}", response_model=ArticleDetail)
async def get_article_by_slug(
    slug: str,
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional)
):
    """Get article by slug."""
    service = KnowledgeBaseService(db)
    try:
        user_id = current_user.id if current_user else None
        return await service.get_article_detail(
            slug=slug,
            user_id=user_id,
            language=language
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/articles", response_model=ArticleRead)
async def create_article(
    data: ArticleCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Create article (admin)."""
    service = KnowledgeBaseService(db)
    article = await service.create_article(data, current_user.id)
    return {
        **article.__dict__,
        "title": article.title_ru,
        "excerpt": article.excerpt_ru,
        "tags": None
    }


@router.patch("/articles/{article_id}", response_model=ArticleRead)
async def update_article(
    article_id: int,
    data: ArticleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Update article (admin)."""
    service = KnowledgeBaseService(db)
    try:
        article = await service.update_article(article_id, data, current_user.id)
        return {
            **article.__dict__,
            "title": article.title_ru,
            "excerpt": article.excerpt_ru,
            "tags": None
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/articles/{article_id}/publish")
async def publish_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Publish article (admin)."""
    service = KnowledgeBaseService(db)
    try:
        await service.publish_article(article_id, current_user.id)
        return {"message": "Article published"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/articles/{article_id}/archive")
async def archive_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Archive article (admin)."""
    service = KnowledgeBaseService(db)
    try:
        await service.archive_article(article_id, current_user.id)
        return {"message": "Article archived"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete("/articles/{article_id}")
async def delete_article(
    article_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Delete article permanently (admin)."""
    service = KnowledgeBaseService(db)
    try:
        await service.delete_article(article_id)
        return {"message": "Article deleted"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/articles/{article_id}/versions", response_model=List[ArticleVersionRead])
async def get_article_versions(
    article_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get article version history (admin)."""
    service = KnowledgeBaseService(db)
    return await service.get_article_versions(article_id)


# ============ Attachments ============

@router.post("/articles/{article_id}/attachments", response_model=AttachmentRead)
async def add_attachment(
    article_id: int,
    data: AttachmentCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Add attachment to article (admin)."""
    service = KnowledgeBaseService(db)
    return await service.add_attachment(article_id, data, current_user.id)


@router.delete("/attachments/{attachment_id}")
async def delete_attachment(
    attachment_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Delete attachment (admin)."""
    service = KnowledgeBaseService(db)
    await service.delete_attachment(attachment_id)
    return {"message": "Attachment deleted"}


# ============ Feedback ============

@router.post("/articles/{article_id}/feedback")
async def submit_feedback(
    article_id: int,
    data: FeedbackCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Submit article feedback (helpful/not helpful)."""
    service = KnowledgeBaseService(db)
    try:
        await service.submit_feedback(article_id, current_user.id, data)
        return {"message": "Feedback submitted"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ============ Bookmarks ============

@router.get("/bookmarks", response_model=List[BookmarkRead])
async def get_bookmarks(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get my bookmarked articles."""
    service = KnowledgeBaseService(db)
    return await service.get_bookmarks(current_user.id, skip, limit, language)


@router.post("/articles/{article_id}/bookmark", response_model=BookmarkRead)
async def add_bookmark(
    article_id: int,
    data: BookmarkCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Bookmark article."""
    service = KnowledgeBaseService(db)
    try:
        bookmark = await service.add_bookmark(article_id, current_user.id, data)
        # Fetch article info for response
        from app.models.knowledge_base import KBArticle
        from sqlmodel import select
        art_result = await db.execute(select(KBArticle).where(KBArticle.id == article_id))
        article = art_result.scalar_one_or_none()
        return {
            **bookmark.__dict__,
            "article_title": article.title_ru if article else None,
            "article_slug": article.slug if article else None
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/articles/{article_id}/bookmark")
async def delete_bookmark(
    article_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Remove bookmark."""
    service = KnowledgeBaseService(db)
    await service.delete_bookmark(article_id, current_user.id)
    return {"message": "Bookmark removed"}


# ============ FAQ ============

@router.get("/faq", response_model=List[FAQRead])
async def get_faqs(
    category_id: Optional[int] = None,
    featured_only: bool = False,
    search: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional)
):
    """Get FAQs."""
    service = KnowledgeBaseService(db)
    return await service.get_faqs(
        category_id=category_id,
        featured_only=featured_only,
        search=search,
        skip=skip,
        limit=limit,
        language=language
    )


@router.post("/faq", response_model=FAQRead)
async def create_faq(
    data: FAQCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Create FAQ (admin)."""
    service = KnowledgeBaseService(db)
    faq = await service.create_faq(data, current_user.id)
    return {
        **faq.__dict__,
        "question": faq.question_ru,
        "answer": faq.answer_ru,
        "category_name": None
    }


@router.patch("/faq/{faq_id}", response_model=FAQRead)
async def update_faq(
    faq_id: int,
    data: FAQUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Update FAQ (admin)."""
    service = KnowledgeBaseService(db)
    try:
        faq = await service.update_faq(faq_id, data)
        return {
            **faq.__dict__,
            "question": faq.question_ru,
            "answer": faq.answer_ru,
            "category_name": None
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete("/faq/{faq_id}")
async def delete_faq(
    faq_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Delete FAQ (admin)."""
    service = KnowledgeBaseService(db)
    await service.delete_faq(faq_id)
    return {"message": "FAQ deleted"}


# ============ Search ============

@router.post("/search", response_model=SearchResult)
async def search_knowledge_base(
    request: SearchRequest,
    language: str = Query("ru", max_length=5),
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional)
):
    """Search articles and FAQs."""
    service = KnowledgeBaseService(db)
    user_id = current_user.id if current_user else None
    return await service.search(request, user_id, language)


# ============ Stats ============

@router.post("/recalculate-counts")
async def recalculate_category_counts(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Recalculate article counts for all categories (admin)."""
    service = KnowledgeBaseService(db)
    count = await service.recalculate_all_category_counts()
    return {"message": f"Recalculated counts for {count} categories"}


@router.get("/stats", response_model=KBStats)
async def get_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles([
        SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN
    ]))
):
    """Get knowledge base statistics (admin)."""
    service = KnowledgeBaseService(db)
    return await service.get_stats()
