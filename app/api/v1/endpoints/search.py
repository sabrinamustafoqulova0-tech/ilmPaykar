"""
Global search endpoint.
Search across users, courses, articles, news using PostgreSQL Full-Text Search.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, or_
from typing import Optional

from app.core.database import get_session
from app.core.security import get_current_user_required
from app.models.user import User
from app.models.course import Course
from app.models.learning_path import LearningPath
from app.models.knowledge_base import KBArticle
from app.models.news import NewsPost
from app.models.role import SystemRoles
from app.services.fts_service import get_fts_service

router = APIRouter()


@router.get("")
async def global_search(
    q: str = Query(..., min_length=2, max_length=100, description="Поисковый запрос"),
    types: Optional[str] = Query(
        None,
        description="Типы для поиска через запятую: users,courses,paths,articles,news,gifts"
    ),
    limit: int = Query(10, ge=1, le=50, description="Лимит результатов на тип"),
    use_fts: bool = Query(True, description="Использовать полнотекстовый поиск"),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """
    Global search across multiple entity types.

    Returns results grouped by type with relevance ranking.
    Uses PostgreSQL Full-Text Search for better relevance and performance.
    """
    # Determine which types to search
    if types:
        search_types = [t.strip().lower() for t in types.split(",")]
    else:
        search_types = ["users", "courses", "paths", "articles", "news", "gifts"]

    # Check admin status
    is_admin = current_user.system_role in [
        SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN, SystemRoles.LD_ADMIN
    ]

    # Use Full-Text Search if enabled
    if use_fts:
        fts_service = get_fts_service(session)
        return await fts_service.search_all(
            query=q,
            types=search_types,
            limit=limit,
            user_id=current_user.id,
            user_store_id=current_user.store_id,
            is_admin=is_admin,
        )

    # Fallback to LIKE search
    search_term = f"%{q.lower()}%"

    results = {
        "query": q,
        "results": {},
        "total_count": 0
    }

    # Search Users
    if "users" in search_types:
        user_results = await _search_users(session, search_term, limit, current_user)
        results["results"]["users"] = user_results
        results["total_count"] += len(user_results)

    # Search Courses
    if "courses" in search_types:
        course_results = await _search_courses(session, search_term, limit)
        results["results"]["courses"] = course_results
        results["total_count"] += len(course_results)

    # Search Learning Paths
    if "paths" in search_types:
        path_results = await _search_learning_paths(session, search_term, limit)
        results["results"]["paths"] = path_results
        results["total_count"] += len(path_results)

    # Search KB Articles
    if "articles" in search_types:
        article_results = await _search_articles(session, search_term, limit)
        results["results"]["articles"] = article_results
        results["total_count"] += len(article_results)

    # Search News
    if "news" in search_types:
        news_results = await _search_news(session, search_term, limit)
        results["results"]["news"] = news_results
        results["total_count"] += len(news_results)

    return results


async def _search_users(
    session: AsyncSession,
    search_term: str,
    limit: int,
    current_user: User
) -> list:
    """Search users by name, phone, employee code."""
    from app.models.role import SystemRoles

    query = select(User).where(
        or_(
            func.lower(User.full_name).like(search_term),
            User.phone.like(search_term),
            func.lower(User.employee_code).like(search_term),
        ),
        User.is_active == True
    )

    # Restrict for non-admins
    if current_user.system_role not in [
        SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN, SystemRoles.LD_ADMIN
    ]:
        # Regular users can only search in their store
        if current_user.store_id:
            query = query.where(User.store_id == current_user.store_id)

    query = query.order_by(User.full_name).limit(limit)
    result = await session.execute(query)
    users = result.scalars().all()

    return [
        {
            "id": u.id,
            "type": "user",
            "title": u.full_name,
            "subtitle": u.phone,
            "description": f"Сотрудник #{u.employee_code}" if u.employee_code else None,
            "url": f"/users/{u.id}",
        }
        for u in users
    ]


async def _search_courses(
    session: AsyncSession,
    search_term: str,
    limit: int
) -> list:
    """Search courses by title, description."""
    query = select(Course).where(
        or_(
            func.lower(Course.title_ru).like(search_term),
            func.lower(Course.title_tj).like(search_term),
            func.lower(Course.description_ru).like(search_term),
        ),
        Course.is_published == True
    ).order_by(Course.title_ru).limit(limit)

    result = await session.execute(query)
    courses = result.scalars().all()

    return [
        {
            "id": c.id,
            "type": "course",
            "title": c.title_ru,
            "subtitle": c.title_tj,
            "description": (c.description_ru[:100] + "...") if c.description_ru and len(c.description_ru) > 100 else c.description_ru,
            "url": f"/courses/{c.id}",
            "image_url": c.cover_url,
        }
        for c in courses
    ]


async def _search_learning_paths(
    session: AsyncSession,
    search_term: str,
    limit: int
) -> list:
    """Search learning paths by title, description."""
    query = select(LearningPath).where(
        or_(
            func.lower(LearningPath.title_ru).like(search_term),
            func.lower(LearningPath.title_tj).like(search_term),
            func.lower(LearningPath.description_ru).like(search_term),
        ),
        LearningPath.is_published == True
    ).order_by(LearningPath.title_ru).limit(limit)

    result = await session.execute(query)
    paths = result.scalars().all()

    return [
        {
            "id": p.id,
            "type": "learning_path",
            "title": p.title_ru,
            "subtitle": p.title_tj,
            "description": (p.description_ru[:100] + "...") if p.description_ru and len(p.description_ru) > 100 else p.description_ru,
            "url": f"/paths/{p.id}",
            "image_url": p.cover_url,
        }
        for p in paths
    ]


async def _search_articles(
    session: AsyncSession,
    search_term: str,
    limit: int
) -> list:
    """Search KB articles by title, content."""
    from app.models.knowledge_base import ArticleStatus

    query = select(KBArticle).where(
        or_(
            func.lower(KBArticle.title_ru).like(search_term),
            func.lower(KBArticle.title_tj).like(search_term),
            func.lower(KBArticle.content_ru).like(search_term),
        ),
        KBArticle.status == ArticleStatus.PUBLISHED
    ).order_by(KBArticle.title_ru).limit(limit)

    result = await session.execute(query)
    articles = result.scalars().all()

    return [
        {
            "id": a.id,
            "type": "article",
            "title": a.title_ru,
            "subtitle": a.title_tj,
            "description": (a.excerpt_ru[:100] + "...") if a.excerpt_ru and len(a.excerpt_ru) > 100 else a.excerpt_ru,
            "url": f"/kb/articles/{a.slug}",
        }
        for a in articles
    ]


async def _search_news(
    session: AsyncSession,
    search_term: str,
    limit: int
) -> list:
    """Search news posts by title, content."""
    from app.models.news import PostStatus

    query = select(NewsPost).where(
        or_(
            func.lower(NewsPost.title_ru).like(search_term),
            func.lower(NewsPost.title_tj).like(search_term),
            func.lower(NewsPost.content_ru).like(search_term),
        ),
        NewsPost.status == PostStatus.PUBLISHED
    ).order_by(NewsPost.published_at.desc()).limit(limit)

    result = await session.execute(query)
    posts = result.scalars().all()

    return [
        {
            "id": p.id,
            "type": "news",
            "title": p.title_ru,
            "subtitle": p.title_tj,
            "description": (p.excerpt_ru[:100] + "...") if p.excerpt_ru and len(p.excerpt_ru) > 100 else p.excerpt_ru,
            "url": f"/news/{p.id}",
            "image_url": p.cover_url,
            "published_at": p.published_at.isoformat() if p.published_at else None,
        }
        for p in posts
    ]


@router.get("/suggestions")
async def search_suggestions(
    q: str = Query(..., min_length=1, max_length=50, description="Поисковый запрос"),
    limit: int = Query(10, ge=1, le=20),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """
    Get search suggestions/autocomplete.
    Returns quick suggestions from course and path titles.
    """
    fts_service = get_fts_service(session)
    suggestions = await fts_service.get_suggestions(q, limit)

    return {"query": q, "suggestions": suggestions}
