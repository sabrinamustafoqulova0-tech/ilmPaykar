"""
Portfolio service - user work showcase.
"""

from datetime import datetime
from typing import Optional, List
import secrets
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.portfolio import (
    Portfolio, PortfolioItem, PortfolioShare, PortfolioComment,
    PortfolioVisibility, PortfolioLayout
)
from app.schemas.advanced_features import (
    PortfolioCreate, PortfolioUpdate,
    PortfolioItemCreate, PortfolioItemUpdate,
    PortfolioShareRequest
)


class PortfolioService:
    """Service for portfolio operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_portfolio(
        self,
        data: PortfolioCreate,
        user_id: int
    ) -> Portfolio:
        """Create a new portfolio."""
        # Check if this is the first portfolio (make it default)
        result = await self.db.execute(
            select(func.count(Portfolio.id)).where(Portfolio.user_id == user_id)
        )
        is_first = result.scalar() == 0

        portfolio = Portfolio(
            user_id=user_id,
            title_ru=data.title_ru,
            title_tj=data.title_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            visibility=data.visibility,
            layout=data.layout,
            is_default=is_first,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(portfolio)
        await self.db.commit()
        await self.db.refresh(portfolio)
        return portfolio

    async def get_portfolio(self, portfolio_id: int) -> Optional[Portfolio]:
        """Get portfolio by ID."""
        result = await self.db.execute(
            select(Portfolio).where(Portfolio.id == portfolio_id)
        )
        return result.scalar_one_or_none()

    async def get_portfolio_by_token(self, token: str) -> Optional[Portfolio]:
        """Get portfolio by share token."""
        result = await self.db.execute(
            select(Portfolio).where(Portfolio.share_token == token)
        )
        portfolio = result.scalar_one_or_none()

        if portfolio and portfolio.share_token_expires_at:
            if portfolio.share_token_expires_at < utc_now():
                return None

        return portfolio

    async def get_user_portfolios(
        self,
        user_id: int,
        limit: int = 20,
        offset: int = 0
    ) -> List[Portfolio]:
        """Get portfolios for a user."""
        result = await self.db.execute(
            select(Portfolio)
            .where(Portfolio.user_id == user_id)
            .order_by(Portfolio.is_default.desc(), Portfolio.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_public_portfolios(
        self,
        limit: int = 20,
        offset: int = 0
    ) -> List[Portfolio]:
        """Get public portfolios."""
        result = await self.db.execute(
            select(Portfolio)
            .where(Portfolio.visibility == PortfolioVisibility.PUBLIC)
            .order_by(Portfolio.view_count.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def update_portfolio(
        self,
        portfolio_id: int,
        user_id: int,
        data: PortfolioUpdate
    ) -> Optional[Portfolio]:
        """Update portfolio."""
        portfolio = await self.get_portfolio(portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(portfolio, key, value)
        portfolio.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(portfolio)
        return portfolio

    async def delete_portfolio(
        self,
        portfolio_id: int,
        user_id: int
    ) -> bool:
        """Delete portfolio."""
        portfolio = await self.get_portfolio(portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return False

        await self.db.delete(portfolio)
        await self.db.commit()
        return True

    async def set_default(
        self,
        portfolio_id: int,
        user_id: int
    ) -> Optional[Portfolio]:
        """Set portfolio as default."""
        portfolio = await self.get_portfolio(portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return None

        # Unset current default
        result = await self.db.execute(
            select(Portfolio).where(
                Portfolio.user_id == user_id,
                Portfolio.is_default == True
            )
        )
        current_default = result.scalar_one_or_none()
        if current_default:
            current_default.is_default = False

        portfolio.is_default = True
        portfolio.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(portfolio)
        return portfolio

    async def generate_share_token(
        self,
        portfolio_id: int,
        user_id: int,
        expires_days: Optional[int] = None
    ) -> Optional[str]:
        """Generate share token for portfolio."""
        portfolio = await self.get_portfolio(portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return None

        portfolio.share_token = secrets.token_urlsafe(32)
        if expires_days:
            from datetime import timedelta
            portfolio.share_token_expires_at = utc_now() + timedelta(days=expires_days)
        portfolio.updated_at = utc_now()

        await self.db.commit()
        return portfolio.share_token

    async def increment_view_count(self, portfolio_id: int) -> None:
        """Increment portfolio view count."""
        portfolio = await self.get_portfolio(portfolio_id)
        if portfolio:
            portfolio.view_count += 1
            await self.db.commit()

    # Portfolio Items

    async def create_item(
        self,
        data: PortfolioItemCreate,
        user_id: int
    ) -> Optional[PortfolioItem]:
        """Create portfolio item."""
        portfolio = await self.get_portfolio(data.portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return None

        # Get max sort order
        result = await self.db.execute(
            select(func.max(PortfolioItem.sort_order)).where(
                PortfolioItem.portfolio_id == data.portfolio_id
            )
        )
        max_order = result.scalar() or 0

        item = PortfolioItem(
            portfolio_id=data.portfolio_id,
            item_type=data.item_type,
            title_ru=data.title_ru,
            title_tj=data.title_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            source_id=data.source_id,
            source_type=data.source_type,
            external_url=data.external_url,
            date_achieved=data.date_achieved,
            sort_order=max_order + 1,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(item)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def get_item(self, item_id: int) -> Optional[PortfolioItem]:
        """Get portfolio item by ID."""
        result = await self.db.execute(
            select(PortfolioItem).where(PortfolioItem.id == item_id)
        )
        return result.scalar_one_or_none()

    async def get_items(
        self,
        portfolio_id: int,
        limit: int = 50,
        offset: int = 0
    ) -> List[PortfolioItem]:
        """Get items for a portfolio."""
        result = await self.db.execute(
            select(PortfolioItem)
            .where(PortfolioItem.portfolio_id == portfolio_id)
            .order_by(PortfolioItem.sort_order)
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def update_item(
        self,
        item_id: int,
        user_id: int,
        data: PortfolioItemUpdate
    ) -> Optional[PortfolioItem]:
        """Update portfolio item."""
        item = await self.get_item(item_id)
        if not item:
            return None

        # Verify ownership
        portfolio = await self.get_portfolio(item.portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(item, key, value)
        item.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def delete_item(
        self,
        item_id: int,
        user_id: int
    ) -> bool:
        """Delete portfolio item."""
        item = await self.get_item(item_id)
        if not item:
            return False

        portfolio = await self.get_portfolio(item.portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return False

        await self.db.delete(item)
        await self.db.commit()
        return True

    async def reorder_items(
        self,
        portfolio_id: int,
        user_id: int,
        item_orders: List[dict]
    ) -> bool:
        """Reorder portfolio items."""
        portfolio = await self.get_portfolio(portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return False

        for order_data in item_orders:
            item_id = order_data.get("id")
            new_order = order_data.get("sort_order")
            if item_id and new_order is not None:
                item = await self.get_item(item_id)
                if item and item.portfolio_id == portfolio_id:
                    item.sort_order = new_order

        await self.db.commit()
        return True

    # Sharing

    async def share_portfolio(
        self,
        portfolio_id: int,
        user_id: int,
        data: PortfolioShareRequest
    ) -> Optional[PortfolioShare]:
        """Share portfolio with user or email."""
        portfolio = await self.get_portfolio(portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return None

        share = PortfolioShare(
            portfolio_id=portfolio_id,
            shared_with_user_id=data.shared_with_user_id,
            shared_with_email=data.shared_with_email,
            permission=data.permission,
            message=data.message,
            expires_at=data.expires_at,
            created_at=utc_now()
        )
        self.db.add(share)
        await self.db.commit()
        await self.db.refresh(share)
        return share

    async def get_shared_with_me(
        self,
        user_id: int,
        limit: int = 20,
        offset: int = 0
    ) -> List[PortfolioShare]:
        """Get portfolios shared with user."""
        result = await self.db.execute(
            select(PortfolioShare)
            .where(PortfolioShare.shared_with_user_id == user_id)
            .order_by(PortfolioShare.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    # Comments

    async def add_comment(
        self,
        user_id: int,
        portfolio_id: Optional[int] = None,
        item_id: Optional[int] = None,
        text: str = ""
    ) -> Optional[PortfolioComment]:
        """Add comment to portfolio or item."""
        comment = PortfolioComment(
            portfolio_id=portfolio_id,
            item_id=item_id,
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
        portfolio_id: Optional[int] = None,
        item_id: Optional[int] = None
    ) -> List[PortfolioComment]:
        """Get comments."""
        query = select(PortfolioComment)

        if portfolio_id:
            query = query.where(PortfolioComment.portfolio_id == portfolio_id)
        if item_id:
            query = query.where(PortfolioComment.item_id == item_id)

        query = query.order_by(PortfolioComment.created_at)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    # Import from platform

    async def import_from_course(
        self,
        portfolio_id: int,
        user_id: int,
        course_id: int
    ) -> Optional[PortfolioItem]:
        """Import certificate from completed course."""
        from app.models.certificate import Certificate
        from app.models.course import Course

        # Verify portfolio ownership
        portfolio = await self.get_portfolio(portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return None

        # Find certificate for this course
        result = await self.db.execute(
            select(Certificate).where(
                Certificate.user_id == user_id,
                Certificate.reference_type == "course_progress",
                Certificate.reference_id == course_id,
                Certificate.is_valid == True
            )
        )
        certificate = result.scalar_one_or_none()

        if not certificate:
            return None

        # Get course details
        course_result = await self.db.execute(
            select(Course).where(Course.id == course_id)
        )
        course = course_result.scalar_one_or_none()

        if not course:
            return None

        # Check if already imported
        existing = await self.db.execute(
            select(PortfolioItem).where(
                PortfolioItem.portfolio_id == portfolio_id,
                PortfolioItem.source_type == "certificate",
                PortfolioItem.source_id == certificate.id
            )
        )
        if existing.scalar_one_or_none():
            return None  # Already imported

        # Get max sort order
        order_result = await self.db.execute(
            select(func.max(PortfolioItem.sort_order)).where(
                PortfolioItem.portfolio_id == portfolio_id
            )
        )
        max_order = order_result.scalar() or 0

        # Create portfolio item
        item = PortfolioItem(
            portfolio_id=portfolio_id,
            item_type="certificate",
            title_ru=f"Сертификат: {course.title_ru}",
            title_tj=f"Сертификат: {course.title_tj}",
            description_ru=f"Успешное завершение курса «{course.title_ru}»",
            description_tj=f"Хатми муваффақиятноки курс «{course.title_tj}»",
            source_id=certificate.id,
            source_type="certificate",
            external_url=certificate.pdf_url,
            date_achieved=certificate.issued_at.date() if certificate.issued_at else None,
            sort_order=max_order + 1,
            metadata_json=f'{{"course_id": {course_id}, "certificate_number": "{certificate.certificate_number}"}}',
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(item)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def import_from_badge(
        self,
        portfolio_id: int,
        user_id: int,
        badge_id: int
    ) -> Optional[PortfolioItem]:
        """Import badge to portfolio."""
        from app.models.badges import BadgeIssued, BadgeTemplate

        # Verify portfolio ownership
        portfolio = await self.get_portfolio(portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return None

        # Find issued badge
        result = await self.db.execute(
            select(BadgeIssued).where(
                BadgeIssued.id == badge_id,
                BadgeIssued.user_id == user_id,
                BadgeIssued.is_visible == True
            )
        )
        badge_issued = result.scalar_one_or_none()

        if not badge_issued:
            return None

        # Get badge template
        template_result = await self.db.execute(
            select(BadgeTemplate).where(BadgeTemplate.id == badge_issued.badge_template_id)
        )
        template = template_result.scalar_one_or_none()

        if not template:
            return None

        # Check if already imported
        existing = await self.db.execute(
            select(PortfolioItem).where(
                PortfolioItem.portfolio_id == portfolio_id,
                PortfolioItem.source_type == "badge",
                PortfolioItem.source_id == badge_issued.id
            )
        )
        if existing.scalar_one_or_none():
            return None  # Already imported

        # Get max sort order
        order_result = await self.db.execute(
            select(func.max(PortfolioItem.sort_order)).where(
                PortfolioItem.portfolio_id == portfolio_id
            )
        )
        max_order = order_result.scalar() or 0

        # Create portfolio item
        item = PortfolioItem(
            portfolio_id=portfolio_id,
            item_type="badge",
            title_ru=template.name_ru,
            title_tj=template.name_tj,
            description_ru=template.description_ru,
            description_tj=template.description_tj,
            source_id=badge_issued.id,
            source_type="badge",
            external_url=template.image_url,
            date_achieved=badge_issued.issued_at.date() if badge_issued.issued_at else None,
            sort_order=max_order + 1,
            metadata_json=f'{{"badge_template_id": {template.id}, "badge_level": "{template.level}"}}',
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(item)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def import_from_assignment(
        self,
        portfolio_id: int,
        user_id: int,
        submission_id: int
    ) -> Optional[PortfolioItem]:
        """Import assignment submission to portfolio."""
        from app.models.quiz import AssignmentSubmission, Assignment

        # Verify portfolio ownership
        portfolio = await self.get_portfolio(portfolio_id)
        if not portfolio or portfolio.user_id != user_id:
            return None

        # Find submission
        result = await self.db.execute(
            select(AssignmentSubmission).where(
                AssignmentSubmission.id == submission_id,
                AssignmentSubmission.user_id == user_id,
                AssignmentSubmission.status == "graded"
            )
        )
        submission = result.scalar_one_or_none()

        if not submission:
            return None

        # Get assignment details
        assignment_result = await self.db.execute(
            select(Assignment).where(Assignment.id == submission.assignment_id)
        )
        assignment = assignment_result.scalar_one_or_none()

        if not assignment:
            return None

        # Check if already imported
        existing = await self.db.execute(
            select(PortfolioItem).where(
                PortfolioItem.portfolio_id == portfolio_id,
                PortfolioItem.source_type == "assignment",
                PortfolioItem.source_id == submission.id
            )
        )
        if existing.scalar_one_or_none():
            return None  # Already imported

        # Get max sort order
        order_result = await self.db.execute(
            select(func.max(PortfolioItem.sort_order)).where(
                PortfolioItem.portfolio_id == portfolio_id
            )
        )
        max_order = order_result.scalar() or 0

        # Build description with grade
        grade_str = f"Оценка: {submission.score}/{submission.max_score}" if submission.score else ""
        description_ru = f"Выполненное задание: {assignment.title_ru}. {grade_str}".strip()
        description_tj = f"Вазифаи иҷрошуда: {assignment.title_tj}. {grade_str}".strip()

        # Create portfolio item
        item = PortfolioItem(
            portfolio_id=portfolio_id,
            item_type="assignment",
            title_ru=assignment.title_ru,
            title_tj=assignment.title_tj,
            description_ru=description_ru,
            description_tj=description_tj,
            source_id=submission.id,
            source_type="assignment",
            external_url=submission.file_url,
            date_achieved=submission.submitted_at.date() if submission.submitted_at else None,
            sort_order=max_order + 1,
            metadata_json=f'{{"assignment_id": {assignment.id}, "score": {submission.score or 0}, "max_score": {submission.max_score or 100}}}',
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(item)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def get_importable_items(
        self,
        user_id: int,
        portfolio_id: int
    ) -> dict:
        """
        Get list of items that can be imported to portfolio.
        Returns certificates, badges, and assignments not yet imported.
        """
        from app.models.certificate import Certificate
        from app.models.badges import BadgeIssued, BadgeTemplate
        from app.models.quiz import AssignmentSubmission, Assignment

        # Get already imported source IDs
        existing_result = await self.db.execute(
            select(PortfolioItem.source_type, PortfolioItem.source_id).where(
                PortfolioItem.portfolio_id == portfolio_id
            )
        )
        existing = {(row[0], row[1]) for row in existing_result.fetchall()}

        # Certificates
        cert_result = await self.db.execute(
            select(Certificate).where(
                Certificate.user_id == user_id,
                Certificate.is_valid == True
            ).order_by(Certificate.issued_at.desc())
        )
        certificates = [
            {
                "id": c.id,
                "type": "certificate",
                "title": c.title_ru,
                "date": c.issued_at.isoformat() if c.issued_at else None,
                "imported": ("certificate", c.id) in existing
            }
            for c in cert_result.scalars().all()
        ]

        # Badges
        badge_result = await self.db.execute(
            select(BadgeIssued, BadgeTemplate)
            .join(BadgeTemplate, BadgeIssued.badge_template_id == BadgeTemplate.id)
            .where(
                BadgeIssued.user_id == user_id,
                BadgeIssued.is_visible == True
            ).order_by(BadgeIssued.issued_at.desc())
        )
        badges = [
            {
                "id": b.BadgeIssued.id,
                "type": "badge",
                "title": b.BadgeTemplate.name_ru,
                "image": b.BadgeTemplate.image_url,
                "date": b.BadgeIssued.issued_at.isoformat() if b.BadgeIssued.issued_at else None,
                "imported": ("badge", b.BadgeIssued.id) in existing
            }
            for b in badge_result.fetchall()
        ]

        # Assignments (graded only)
        assign_result = await self.db.execute(
            select(AssignmentSubmission, Assignment)
            .join(Assignment, AssignmentSubmission.assignment_id == Assignment.id)
            .where(
                AssignmentSubmission.user_id == user_id,
                AssignmentSubmission.status == "graded"
            ).order_by(AssignmentSubmission.submitted_at.desc())
        )
        assignments = [
            {
                "id": a.AssignmentSubmission.id,
                "type": "assignment",
                "title": a.Assignment.title_ru,
                "score": a.AssignmentSubmission.score,
                "max_score": a.AssignmentSubmission.max_score,
                "date": a.AssignmentSubmission.submitted_at.isoformat() if a.AssignmentSubmission.submitted_at else None,
                "imported": ("assignment", a.AssignmentSubmission.id) in existing
            }
            for a in assign_result.fetchall()
        ]

        return {
            "certificates": certificates,
            "badges": badges,
            "assignments": assignments
        }
