"""
Module Comments Service - comments/notes on course modules.
"""

from datetime import datetime
from typing import Optional, List

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, and_

from app.models.course import ModuleComment, ModuleCommentStatus
from app.utils.datetime_utils import utc_now


class ModuleCommentService:
    """Service for managing module comments."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_comment(
        self,
        module_id: int,
        course_id: int,
        text: str,
        author_id: int,
        comment_type: str = "note",
        is_internal: bool = True,
        parent_id: Optional[int] = None
    ) -> ModuleComment:
        """Create a new comment on a module."""
        comment = ModuleComment(
            module_id=module_id,
            course_id=course_id,
            text=text,
            comment_type=comment_type,
            author_id=author_id,
            is_internal=is_internal,
            parent_id=parent_id,
            status=ModuleCommentStatus.ACTIVE,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.session.add(comment)
        await self.session.commit()
        await self.session.refresh(comment)
        return comment

    async def get_comment(self, comment_id: int) -> Optional[ModuleComment]:
        """Get comment by ID."""
        result = await self.session.execute(
            select(ModuleComment).where(ModuleComment.id == comment_id)
        )
        return result.scalar_one_or_none()

    async def get_module_comments(
        self,
        module_id: int,
        include_resolved: bool = False,
        limit: int = 100
    ) -> List[dict]:
        """Get comments for a specific module."""
        from app.models.user import User

        query = select(ModuleComment).where(ModuleComment.module_id == module_id)

        if not include_resolved:
            query = query.where(ModuleComment.status == ModuleCommentStatus.ACTIVE)

        query = query.order_by(ModuleComment.created_at.desc()).limit(limit)
        result = await self.session.execute(query)
        comments = list(result.scalars().all())

        formatted = []
        for comment in comments:
            # Get author info
            author_result = await self.session.execute(
                select(User.full_name).where(User.id == comment.author_id)
            )
            author_name = author_result.scalar_one_or_none()

            # Get replies count
            replies_result = await self.session.execute(
                select(func.count(ModuleComment.id))
                .where(ModuleComment.parent_id == comment.id)
            )
            replies_count = replies_result.scalar() or 0

            formatted.append({
                "id": comment.id,
                "module_id": comment.module_id,
                "course_id": comment.course_id,
                "text": comment.text,
                "comment_type": comment.comment_type,
                "status": comment.status,
                "is_internal": comment.is_internal,
                "author_id": comment.author_id,
                "author_name": author_name,
                "replies_count": replies_count,
                "created_at": comment.created_at,
                "updated_at": comment.updated_at,
                "resolved_at": comment.resolved_at,
                "resolution_note": comment.resolution_note
            })

        return formatted

    async def get_course_comments(
        self,
        course_id: int,
        status: Optional[ModuleCommentStatus] = None,
        comment_type: Optional[str] = None,
        limit: int = 200
    ) -> List[dict]:
        """Get all comments for a course."""
        from app.models.user import User
        from app.models.course import CourseModule

        query = select(ModuleComment).where(ModuleComment.course_id == course_id)

        if status:
            query = query.where(ModuleComment.status == status)
        if comment_type:
            query = query.where(ModuleComment.comment_type == comment_type)

        query = query.order_by(ModuleComment.module_id, ModuleComment.created_at.desc()).limit(limit)
        result = await self.session.execute(query)
        comments = list(result.scalars().all())

        formatted = []
        for comment in comments:
            # Get author info
            author_result = await self.session.execute(
                select(User.full_name).where(User.id == comment.author_id)
            )
            author_name = author_result.scalar_one_or_none()

            # Get module title
            module_result = await self.session.execute(
                select(CourseModule.title_ru).where(CourseModule.id == comment.module_id)
            )
            module_title = module_result.scalar_one_or_none()

            formatted.append({
                "id": comment.id,
                "module_id": comment.module_id,
                "module_title": module_title,
                "text": comment.text,
                "comment_type": comment.comment_type,
                "status": comment.status,
                "author_id": comment.author_id,
                "author_name": author_name,
                "created_at": comment.created_at,
                "resolved_at": comment.resolved_at
            })

        return formatted

    async def update_comment(
        self,
        comment_id: int,
        text: Optional[str] = None,
        comment_type: Optional[str] = None
    ) -> Optional[ModuleComment]:
        """Update comment text or type."""
        comment = await self.get_comment(comment_id)
        if not comment:
            return None

        if text is not None:
            comment.text = text
        if comment_type is not None:
            comment.comment_type = comment_type

        comment.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(comment)
        return comment

    async def resolve_comment(
        self,
        comment_id: int,
        resolved_by: int,
        resolution_note: Optional[str] = None
    ) -> Optional[ModuleComment]:
        """Mark comment as resolved."""
        comment = await self.get_comment(comment_id)
        if not comment:
            return None

        comment.status = ModuleCommentStatus.RESOLVED
        comment.resolved_at = utc_now()
        comment.resolved_by = resolved_by
        comment.resolution_note = resolution_note
        comment.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(comment)
        return comment

    async def archive_comment(self, comment_id: int) -> bool:
        """Archive a comment."""
        comment = await self.get_comment(comment_id)
        if not comment:
            return False

        comment.status = ModuleCommentStatus.ARCHIVED
        comment.updated_at = utc_now()
        await self.session.commit()
        return True

    async def get_replies(self, comment_id: int) -> List[dict]:
        """Get replies to a comment."""
        from app.models.user import User

        result = await self.session.execute(
            select(ModuleComment)
            .where(ModuleComment.parent_id == comment_id)
            .order_by(ModuleComment.created_at)
        )
        replies = list(result.scalars().all())

        formatted = []
        for reply in replies:
            author_result = await self.session.execute(
                select(User.full_name).where(User.id == reply.author_id)
            )
            author_name = author_result.scalar_one_or_none()

            formatted.append({
                "id": reply.id,
                "text": reply.text,
                "author_id": reply.author_id,
                "author_name": author_name,
                "created_at": reply.created_at
            })

        return formatted

    async def get_comment_stats(self, course_id: int) -> dict:
        """Get comment statistics for a course."""
        # Total comments
        total = await self.session.execute(
            select(func.count(ModuleComment.id))
            .where(ModuleComment.course_id == course_id)
        )
        total_count = total.scalar() or 0

        # Active comments
        active = await self.session.execute(
            select(func.count(ModuleComment.id))
            .where(
                ModuleComment.course_id == course_id,
                ModuleComment.status == ModuleCommentStatus.ACTIVE
            )
        )
        active_count = active.scalar() or 0

        # By type
        type_counts = {}
        for comment_type in ["note", "issue", "suggestion", "question"]:
            type_result = await self.session.execute(
                select(func.count(ModuleComment.id))
                .where(
                    ModuleComment.course_id == course_id,
                    ModuleComment.comment_type == comment_type
                )
            )
            type_counts[comment_type] = type_result.scalar() or 0

        # Modules with most comments
        modules_result = await self.session.execute(
            select(
                ModuleComment.module_id,
                func.count(ModuleComment.id).label("count")
            )
            .where(ModuleComment.course_id == course_id)
            .group_by(ModuleComment.module_id)
            .order_by(func.count(ModuleComment.id).desc())
            .limit(5)
        )
        top_modules = [
            {"module_id": row.module_id, "count": row.count}
            for row in modules_result.all()
        ]

        return {
            "total_comments": total_count,
            "active_comments": active_count,
            "resolved_comments": total_count - active_count,
            "by_type": type_counts,
            "top_modules": top_modules
        }
