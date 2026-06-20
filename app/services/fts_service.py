"""
Full-Text Search service using PostgreSQL tsvector/tsquery.
"""

import logging
from typing import List, Dict, Any, Optional
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class FullTextSearchService:
    """PostgreSQL Full-Text Search service."""

    def __init__(self, db: AsyncSession):
        self.db = db

    def _build_tsquery(self, query: str, language: str = "russian") -> str:
        """
        Build tsquery from user input.
        Handles multi-word queries with OR/AND operators.
        """
        # Clean and split query
        words = query.strip().split()
        if not words:
            return ""

        # Build query with prefix matching for partial words
        parts = []
        for word in words:
            # Remove special characters
            clean_word = "".join(c for c in word if c.isalnum())
            if clean_word:
                parts.append(f"{clean_word}:*")

        # Join with OR for broader results
        return " | ".join(parts)

    async def search_all(
        self,
        query: str,
        types: Optional[List[str]] = None,
        limit: int = 10,
        user_id: Optional[int] = None,
        user_store_id: Optional[int] = None,
        is_admin: bool = False,
    ) -> Dict[str, Any]:
        """
        Search across all entity types using Full-Text Search.

        Args:
            query: Search query string
            types: List of types to search (courses, paths, articles, news, users, gifts)
            limit: Max results per type
            user_id: Current user ID for permissions
            user_store_id: User's store ID for filtering
            is_admin: Whether user has admin privileges

        Returns:
            Dict with results grouped by type
        """
        if not query or len(query) < 2:
            return {"query": query, "results": {}, "total_count": 0}

        if types is None:
            types = ["courses", "paths", "articles", "news", "users", "gifts"]

        tsquery = self._build_tsquery(query)
        if not tsquery:
            return {"query": query, "results": {}, "total_count": 0}

        results = {}
        total_count = 0

        # Search each type
        if "courses" in types:
            courses = await self._search_courses(tsquery, limit)
            results["courses"] = courses
            total_count += len(courses)

        if "paths" in types:
            paths = await self._search_learning_paths(tsquery, limit)
            results["paths"] = paths
            total_count += len(paths)

        if "articles" in types:
            articles = await self._search_articles(tsquery, limit)
            results["articles"] = articles
            total_count += len(articles)

        if "news" in types:
            news = await self._search_news(tsquery, limit)
            results["news"] = news
            total_count += len(news)

        if "users" in types and is_admin:
            users = await self._search_users(tsquery, limit, user_store_id, is_admin)
            results["users"] = users
            total_count += len(users)

        if "gifts" in types:
            gifts = await self._search_gifts(tsquery, limit)
            results["gifts"] = gifts
            total_count += len(gifts)

        return {
            "query": query,
            "results": results,
            "total_count": total_count
        }

    async def _search_courses(self, tsquery: str, limit: int) -> List[Dict]:
        """Search courses using FTS."""
        sql = text("""
            SELECT
                id,
                title_ru,
                title_tj,
                COALESCE(SUBSTRING(description_ru, 1, 150), '') as description,
                cover_url,
                ts_rank(search_vector, to_tsquery('russian', :query)) as rank
            FROM courses
            WHERE
                is_published = true
                AND search_vector @@ to_tsquery('russian', :query)
            ORDER BY rank DESC, created_at DESC
            LIMIT :limit
        """)

        result = await self.db.execute(sql, {"query": tsquery, "limit": limit})
        rows = result.fetchall()

        return [
            {
                "id": row.id,
                "type": "course",
                "title": row.title_ru,
                "subtitle": row.title_tj,
                "description": row.description + "..." if row.description else None,
                "url": f"/courses/{row.id}",
                "image_url": row.cover_url,
                "rank": float(row.rank) if row.rank else 0,
            }
            for row in rows
        ]

    async def _search_learning_paths(self, tsquery: str, limit: int) -> List[Dict]:
        """Search learning paths using FTS."""
        sql = text("""
            SELECT
                id,
                title_ru,
                title_tj,
                COALESCE(SUBSTRING(description_ru, 1, 150), '') as description,
                cover_url,
                ts_rank(search_vector, to_tsquery('russian', :query)) as rank
            FROM learning_paths
            WHERE
                is_published = true
                AND search_vector @@ to_tsquery('russian', :query)
            ORDER BY rank DESC, created_at DESC
            LIMIT :limit
        """)

        result = await self.db.execute(sql, {"query": tsquery, "limit": limit})
        rows = result.fetchall()

        return [
            {
                "id": row.id,
                "type": "learning_path",
                "title": row.title_ru,
                "subtitle": row.title_tj,
                "description": row.description + "..." if row.description else None,
                "url": f"/paths/{row.id}",
                "image_url": row.cover_url,
                "rank": float(row.rank) if row.rank else 0,
            }
            for row in rows
        ]

    async def _search_articles(self, tsquery: str, limit: int) -> List[Dict]:
        """Search KB articles using FTS."""
        sql = text("""
            SELECT
                id,
                title_ru,
                title_tj,
                slug,
                COALESCE(SUBSTRING(excerpt_ru, 1, 150), '') as description,
                ts_rank(search_vector, to_tsquery('russian', :query)) as rank
            FROM kb_articles
            WHERE
                status = 'published'
                AND search_vector @@ to_tsquery('russian', :query)
            ORDER BY rank DESC, created_at DESC
            LIMIT :limit
        """)

        result = await self.db.execute(sql, {"query": tsquery, "limit": limit})
        rows = result.fetchall()

        return [
            {
                "id": row.id,
                "type": "article",
                "title": row.title_ru,
                "subtitle": row.title_tj,
                "description": row.description + "..." if row.description else None,
                "url": f"/kb/articles/{row.slug}",
                "rank": float(row.rank) if row.rank else 0,
            }
            for row in rows
        ]

    async def _search_news(self, tsquery: str, limit: int) -> List[Dict]:
        """Search news posts using FTS."""
        sql = text("""
            SELECT
                id,
                title_ru,
                title_tj,
                COALESCE(SUBSTRING(excerpt_ru, 1, 150), '') as description,
                cover_url,
                published_at,
                ts_rank(search_vector, to_tsquery('russian', :query)) as rank
            FROM news_posts
            WHERE
                status = 'published'
                AND search_vector @@ to_tsquery('russian', :query)
            ORDER BY rank DESC, published_at DESC
            LIMIT :limit
        """)

        result = await self.db.execute(sql, {"query": tsquery, "limit": limit})
        rows = result.fetchall()

        return [
            {
                "id": row.id,
                "type": "news",
                "title": row.title_ru,
                "subtitle": row.title_tj,
                "description": row.description + "..." if row.description else None,
                "url": f"/news/{row.id}",
                "image_url": row.cover_url,
                "published_at": row.published_at.isoformat() if row.published_at else None,
                "rank": float(row.rank) if row.rank else 0,
            }
            for row in rows
        ]

    async def _search_users(
        self,
        tsquery: str,
        limit: int,
        store_id: Optional[int] = None,
        is_admin: bool = False
    ) -> List[Dict]:
        """Search users using FTS."""
        # Build store filter
        store_filter = ""
        params = {"query": tsquery, "limit": limit}

        if not is_admin and store_id:
            store_filter = "AND store_id = :store_id"
            params["store_id"] = store_id

        sql = text(f"""
            SELECT
                id,
                full_name,
                phone,
                employee_code,
                ts_rank(search_vector, to_tsquery('simple', :query)) as rank
            FROM users
            WHERE
                is_active = true
                AND search_vector @@ to_tsquery('simple', :query)
                {store_filter}
            ORDER BY rank DESC, full_name
            LIMIT :limit
        """)

        result = await self.db.execute(sql, params)
        rows = result.fetchall()

        return [
            {
                "id": row.id,
                "type": "user",
                "title": row.full_name,
                "subtitle": row.phone,
                "description": f"Сотрудник #{row.employee_code}" if row.employee_code else None,
                "url": f"/users/{row.id}",
                "rank": float(row.rank) if row.rank else 0,
            }
            for row in rows
        ]

    async def _search_gifts(self, tsquery: str, limit: int) -> List[Dict]:
        """Search gift items using FTS."""
        sql = text("""
            SELECT
                id,
                name_ru,
                name_tj,
                COALESCE(SUBSTRING(description_ru, 1, 150), '') as description,
                image_url,
                points_price,
                ts_rank(search_vector, to_tsquery('russian', :query)) as rank
            FROM gift_items
            WHERE
                is_active = true
                AND search_vector @@ to_tsquery('russian', :query)
            ORDER BY rank DESC, created_at DESC
            LIMIT :limit
        """)

        result = await self.db.execute(sql, {"query": tsquery, "limit": limit})
        rows = result.fetchall()

        return [
            {
                "id": row.id,
                "type": "gift",
                "title": row.name_ru,
                "subtitle": row.name_tj,
                "description": row.description + "..." if row.description else None,
                "url": f"/gifts/{row.id}",
                "image_url": row.image_url,
                "points_price": row.points_price,
                "rank": float(row.rank) if row.rank else 0,
            }
            for row in rows
        ]

    async def get_suggestions(
        self,
        query: str,
        limit: int = 10
    ) -> List[Dict[str, str]]:
        """
        Get search suggestions/autocomplete from course and path titles.
        """
        if not query or len(query) < 1:
            return []

        # Use prefix matching
        pattern = f"{query}%"

        sql = text("""
            (
                SELECT title_ru as text, 'course' as type
                FROM courses
                WHERE is_published = true AND LOWER(title_ru) LIKE LOWER(:pattern)
                LIMIT :half_limit
            )
            UNION ALL
            (
                SELECT title_ru as text, 'path' as type
                FROM learning_paths
                WHERE is_published = true AND LOWER(title_ru) LIKE LOWER(:pattern)
                LIMIT :half_limit
            )
            ORDER BY
                CASE WHEN LOWER(text) LIKE LOWER(:exact_pattern) THEN 0 ELSE 1 END,
                LENGTH(text)
            LIMIT :limit
        """)

        result = await self.db.execute(sql, {
            "pattern": pattern,
            "exact_pattern": f"{query.lower()}%",
            "half_limit": limit // 2 + 1,
            "limit": limit
        })
        rows = result.fetchall()

        return [{"text": row.text, "type": row.type} for row in rows]


# Factory function
def get_fts_service(db: AsyncSession) -> FullTextSearchService:
    """Get FTS service instance."""
    return FullTextSearchService(db)
