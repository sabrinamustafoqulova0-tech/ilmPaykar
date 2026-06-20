"""
Extended Certificate Service - badges, sharing, showcase, renewal.
"""

import json
import secrets
import logging
from datetime import datetime, date, timedelta
from typing import Optional, List, Tuple, Dict, Any

from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.certificate_extended import (
    Badge, UserBadge, BadgeCategory, BadgeLevel,
    CertificateShare, CertificateShareView, SharePlatform,
    CertificateRenewalRequest, RenewalStatus,
    CertificateShowcase, ShowcaseCertificate, ShowcaseBadge,
    CertificateGroup, CertificateGroupMembership,
    CertificateExpiryNotification, LinkedInCertificatePost,
)
from app.models.certificate import Certificate
from app.models.user import User
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


class CertificateExtendedService:
    """Extended certificate features service."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Badges ============

    async def create_badge(
        self,
        name_ru: str,
        name_tj: str,
        category: BadgeCategory,
        level: BadgeLevel,
        created_by: int,
        description_ru: Optional[str] = None,
        description_tj: Optional[str] = None,
        icon_url: Optional[str] = None,
        color: str = "#4299e1",
        criteria: Optional[Dict] = None,
        points_value: int = 0,
        max_recipients: Optional[int] = None,
        is_auto_award: bool = True,
    ) -> Badge:
        """Create a new badge."""
        badge = Badge(
            name_ru=name_ru,
            name_tj=name_tj,
            description_ru=description_ru,
            description_tj=description_tj,
            category=category,
            level=level,
            icon_url=icon_url,
            color=color,
            criteria_json=json.dumps(criteria) if criteria else None,
            points_value=points_value,
            max_recipients=max_recipients,
            is_auto_award=is_auto_award,
            created_by=created_by,
        )

        self.session.add(badge)
        await self.session.commit()
        await self.session.refresh(badge)
        return badge

    async def get_badge(self, badge_id: int) -> Optional[Badge]:
        """Get badge by ID."""
        result = await self.session.execute(
            select(Badge).where(Badge.id == badge_id)
        )
        return result.scalar_one_or_none()

    async def get_badges(
        self,
        category: Optional[BadgeCategory] = None,
        level: Optional[BadgeLevel] = None,
        is_active: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[Badge], int]:
        """Get all badges with filters."""
        query = select(Badge)

        conditions = [Badge.is_active == is_active]
        if category:
            conditions.append(Badge.category == category)
        if level:
            conditions.append(Badge.level == level)

        query = query.where(and_(*conditions))

        # Count
        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        # Results
        query = query.order_by(Badge.level.desc(), Badge.name_ru)
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        badges = list(result.scalars().all())

        return badges, total

    async def award_badge(
        self,
        user_id: int,
        badge_id: int,
        awarded_by: Optional[int] = None,
        reason: Optional[str] = None,
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None,
    ) -> Optional[UserBadge]:
        """Award a badge to a user."""
        # Check if badge exists and is available
        badge = await self.get_badge(badge_id)
        if not badge or not badge.is_active:
            return None

        # Check max recipients
        if badge.max_recipients and badge.current_recipients >= badge.max_recipients:
            return None

        # Check if already awarded
        existing = await self.session.execute(
            select(UserBadge).where(
                and_(
                    UserBadge.user_id == user_id,
                    UserBadge.badge_id == badge_id,
                    UserBadge.is_revoked == False,
                )
            )
        )
        if existing.scalar_one_or_none():
            return None

        # Award badge
        user_badge = UserBadge(
            user_id=user_id,
            badge_id=badge_id,
            awarded_by=awarded_by,
            award_reason=reason,
            reference_type=reference_type,
            reference_id=reference_id,
        )

        self.session.add(user_badge)

        # Update badge recipient count
        badge.current_recipients += 1

        await self.session.commit()
        await self.session.refresh(user_badge)
        return user_badge

    async def revoke_badge(
        self,
        user_badge_id: int,
        revoked_by: int,
        reason: Optional[str] = None,
    ) -> Optional[UserBadge]:
        """Revoke a badge from a user."""
        result = await self.session.execute(
            select(UserBadge).where(UserBadge.id == user_badge_id)
        )
        user_badge = result.scalar_one_or_none()
        if not user_badge:
            return None

        user_badge.is_revoked = True
        user_badge.revoked_at = utc_now()
        user_badge.revoked_by = revoked_by
        user_badge.revoke_reason = reason

        # Update badge recipient count
        badge = await self.get_badge(user_badge.badge_id)
        if badge:
            badge.current_recipients = max(0, badge.current_recipients - 1)

        await self.session.commit()
        await self.session.refresh(user_badge)
        return user_badge

    async def get_user_badges(
        self,
        user_id: int,
        include_revoked: bool = False,
    ) -> List[Dict]:
        """Get all badges for a user."""
        query = select(UserBadge, Badge).join(Badge).where(
            UserBadge.user_id == user_id
        )

        if not include_revoked:
            query = query.where(UserBadge.is_revoked == False)

        query = query.order_by(UserBadge.awarded_at.desc())

        result = await self.session.execute(query)
        rows = result.all()

        return [
            {
                "user_badge_id": ub.id,
                "badge_id": b.id,
                "name_ru": b.name_ru,
                "name_tj": b.name_tj,
                "description_ru": b.description_ru,
                "category": b.category.value,
                "level": b.level.value,
                "icon_url": b.icon_url,
                "color": b.color,
                "points_value": b.points_value,
                "awarded_at": ub.awarded_at,
                "is_featured": ub.is_featured,
                "is_revoked": ub.is_revoked,
            }
            for ub, b in rows
        ]

    async def check_badge_criteria(
        self,
        user_id: int,
        badge_id: int,
    ) -> bool:
        """Check if user meets badge criteria."""
        badge = await self.get_badge(badge_id)
        if not badge or not badge.criteria_json:
            return False

        criteria = json.loads(badge.criteria_json)
        criteria_type = criteria.get("type")

        # Implement criteria checks
        if criteria_type == "course_complete":
            # Check if user completed specific course
            course_id = criteria.get("course_id")
            # TODO: Check course progress
            return False

        elif criteria_type == "courses_count":
            # Check if user completed N courses
            min_count = criteria.get("min_count", 1)
            # TODO: Count completed courses
            return False

        elif criteria_type == "skill_level":
            # Check if user has skill at certain level
            skill_id = criteria.get("skill_id")
            min_level = criteria.get("min_level", 1)
            # TODO: Check skill level
            return False

        return False

    # ============ Certificate Sharing ============

    async def create_share(
        self,
        certificate_id: int,
        user_id: int,
        platform: SharePlatform = SharePlatform.LINK,
        recipient_email: Optional[str] = None,
        recipient_name: Optional[str] = None,
        message: Optional[str] = None,
        expires_days: Optional[int] = None,
    ) -> CertificateShare:
        """Create a shareable link for a certificate."""
        share_code = secrets.token_urlsafe(16)

        expires_at = None
        if expires_days:
            expires_at = utc_now() + timedelta(days=expires_days)

        share = CertificateShare(
            certificate_id=certificate_id,
            user_id=user_id,
            platform=platform,
            share_code=share_code,
            recipient_email=recipient_email,
            recipient_name=recipient_name,
            message=message,
            expires_at=expires_at,
        )

        self.session.add(share)
        await self.session.commit()
        await self.session.refresh(share)
        return share

    async def get_share_by_code(self, share_code: str) -> Optional[CertificateShare]:
        """Get share by code."""
        result = await self.session.execute(
            select(CertificateShare).where(
                and_(
                    CertificateShare.share_code == share_code,
                    CertificateShare.is_active == True,
                )
            )
        )
        return result.scalar_one_or_none()

    async def record_share_view(
        self,
        share_id: int,
        viewer_ip: Optional[str] = None,
        viewer_user_agent: Optional[str] = None,
        viewer_user_id: Optional[int] = None,
    ) -> None:
        """Record a view of a shared certificate."""
        view = CertificateShareView(
            share_id=share_id,
            viewer_ip=viewer_ip,
            viewer_user_agent=viewer_user_agent,
            viewer_user_id=viewer_user_id,
        )
        self.session.add(view)

        # Update share view count
        result = await self.session.execute(
            select(CertificateShare).where(CertificateShare.id == share_id)
        )
        share = result.scalar_one_or_none()
        if share:
            share.view_count += 1
            share.last_viewed_at = utc_now()

        await self.session.commit()

    async def get_user_shares(
        self,
        user_id: int,
        limit: int = 50,
    ) -> List[CertificateShare]:
        """Get all shares created by a user."""
        result = await self.session.execute(
            select(CertificateShare)
            .where(CertificateShare.user_id == user_id)
            .order_by(CertificateShare.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def deactivate_share(self, share_id: int) -> bool:
        """Deactivate a share."""
        result = await self.session.execute(
            select(CertificateShare).where(CertificateShare.id == share_id)
        )
        share = result.scalar_one_or_none()
        if not share:
            return False

        share.is_active = False
        await self.session.commit()
        return True

    # ============ Certificate Renewal ============

    async def request_renewal(
        self,
        certificate_id: int,
        user_id: int,
        reason: Optional[str] = None,
    ) -> CertificateRenewalRequest:
        """Request certificate renewal."""
        request = CertificateRenewalRequest(
            certificate_id=certificate_id,
            user_id=user_id,
            reason=reason,
        )

        self.session.add(request)
        await self.session.commit()
        await self.session.refresh(request)
        return request

    async def get_renewal_request(
        self,
        request_id: int,
    ) -> Optional[CertificateRenewalRequest]:
        """Get renewal request by ID."""
        result = await self.session.execute(
            select(CertificateRenewalRequest).where(
                CertificateRenewalRequest.id == request_id
            )
        )
        return result.scalar_one_or_none()

    async def get_pending_renewals(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[CertificateRenewalRequest], int]:
        """Get pending renewal requests (admin)."""
        query = select(CertificateRenewalRequest).where(
            CertificateRenewalRequest.status == RenewalStatus.PENDING
        )

        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        query = query.order_by(CertificateRenewalRequest.created_at.asc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        requests = list(result.scalars().all())

        return requests, total

    async def process_renewal(
        self,
        request_id: int,
        status: RenewalStatus,
        processed_by: int,
        notes: Optional[str] = None,
        requires_reassessment: bool = False,
        requires_course_retake: bool = False,
        additional_requirements: Optional[str] = None,
    ) -> Optional[CertificateRenewalRequest]:
        """Process a renewal request."""
        request = await self.get_renewal_request(request_id)
        if not request:
            return None

        request.status = status
        request.processed_by = processed_by
        request.processed_at = utc_now()
        request.processor_notes = notes
        request.requires_reassessment = requires_reassessment
        request.requires_course_retake = requires_course_retake
        request.additional_requirements = additional_requirements
        request.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(request)
        return request

    async def get_user_renewal_requests(
        self,
        user_id: int,
    ) -> List[CertificateRenewalRequest]:
        """Get renewal requests for a user."""
        result = await self.session.execute(
            select(CertificateRenewalRequest)
            .where(CertificateRenewalRequest.user_id == user_id)
            .order_by(CertificateRenewalRequest.created_at.desc())
        )
        return list(result.scalars().all())

    # ============ Certificate Showcase ============

    async def get_or_create_showcase(
        self,
        user_id: int,
    ) -> CertificateShowcase:
        """Get or create user's showcase."""
        result = await self.session.execute(
            select(CertificateShowcase).where(
                CertificateShowcase.user_id == user_id
            )
        )
        showcase = result.scalar_one_or_none()

        if not showcase:
            # Generate unique slug
            slug = f"user-{user_id}-{secrets.token_hex(4)}"

            showcase = CertificateShowcase(
                user_id=user_id,
                public_url_slug=slug,
            )
            self.session.add(showcase)
            await self.session.commit()
            await self.session.refresh(showcase)

        return showcase

    async def get_showcase_by_slug(
        self,
        slug: str,
    ) -> Optional[CertificateShowcase]:
        """Get showcase by public URL slug."""
        result = await self.session.execute(
            select(CertificateShowcase).where(
                and_(
                    CertificateShowcase.public_url_slug == slug,
                    CertificateShowcase.is_public == True,
                )
            )
        )
        return result.scalar_one_or_none()

    async def update_showcase(
        self,
        user_id: int,
        is_public: Optional[bool] = None,
        display_name: Optional[str] = None,
        bio_ru: Optional[str] = None,
        bio_tj: Optional[str] = None,
        theme: Optional[str] = None,
        primary_color: Optional[str] = None,
    ) -> Optional[CertificateShowcase]:
        """Update showcase settings."""
        showcase = await self.get_or_create_showcase(user_id)

        if is_public is not None:
            showcase.is_public = is_public
        if display_name is not None:
            showcase.display_name = display_name
        if bio_ru is not None:
            showcase.bio_ru = bio_ru
        if bio_tj is not None:
            showcase.bio_tj = bio_tj
        if theme is not None:
            showcase.theme = theme
        if primary_color is not None:
            showcase.primary_color = primary_color

        showcase.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(showcase)
        return showcase

    async def add_certificate_to_showcase(
        self,
        user_id: int,
        certificate_id: int,
        is_featured: bool = False,
    ) -> Optional[ShowcaseCertificate]:
        """Add a certificate to showcase."""
        showcase = await self.get_or_create_showcase(user_id)

        # Check if already added
        existing = await self.session.execute(
            select(ShowcaseCertificate).where(
                and_(
                    ShowcaseCertificate.showcase_id == showcase.id,
                    ShowcaseCertificate.certificate_id == certificate_id,
                )
            )
        )
        if existing.scalar_one_or_none():
            return None

        # Get display order
        count_result = await self.session.execute(
            select(func.count()).where(
                ShowcaseCertificate.showcase_id == showcase.id
            )
        )
        display_order = (count_result.scalar() or 0) + 1

        showcase_cert = ShowcaseCertificate(
            showcase_id=showcase.id,
            certificate_id=certificate_id,
            is_featured=is_featured,
            display_order=display_order,
        )

        self.session.add(showcase_cert)
        await self.session.commit()
        await self.session.refresh(showcase_cert)
        return showcase_cert

    async def remove_certificate_from_showcase(
        self,
        user_id: int,
        certificate_id: int,
    ) -> bool:
        """Remove a certificate from showcase."""
        showcase = await self.get_or_create_showcase(user_id)

        result = await self.session.execute(
            select(ShowcaseCertificate).where(
                and_(
                    ShowcaseCertificate.showcase_id == showcase.id,
                    ShowcaseCertificate.certificate_id == certificate_id,
                )
            )
        )
        showcase_cert = result.scalar_one_or_none()
        if not showcase_cert:
            return False

        await self.session.delete(showcase_cert)
        await self.session.commit()
        return True

    async def get_showcase_content(
        self,
        showcase_id: int,
    ) -> Dict:
        """Get all certificates and badges in a showcase."""
        # Get certificates
        cert_result = await self.session.execute(
            select(ShowcaseCertificate, Certificate)
            .join(Certificate)
            .where(ShowcaseCertificate.showcase_id == showcase_id)
            .order_by(ShowcaseCertificate.display_order)
        )
        certificates = [
            {
                "certificate_id": c.id,
                "certificate_number": c.certificate_number,
                "title_ru": c.title_ru,
                "title_tj": c.title_tj,
                "certificate_type": c.certificate_type,
                "issued_at": c.issued_at,
                "is_featured": sc.is_featured,
                "custom_description": sc.custom_description,
            }
            for sc, c in cert_result.all()
        ]

        # Get badges
        badge_result = await self.session.execute(
            select(ShowcaseBadge, UserBadge, Badge)
            .join(UserBadge, ShowcaseBadge.user_badge_id == UserBadge.id)
            .join(Badge, UserBadge.badge_id == Badge.id)
            .where(ShowcaseBadge.showcase_id == showcase_id)
            .order_by(ShowcaseBadge.display_order)
        )
        badges = [
            {
                "badge_id": b.id,
                "name_ru": b.name_ru,
                "name_tj": b.name_tj,
                "icon_url": b.icon_url,
                "color": b.color,
                "level": b.level.value,
                "awarded_at": ub.awarded_at,
                "is_featured": sb.is_featured,
            }
            for sb, ub, b in badge_result.all()
        ]

        return {
            "certificates": certificates,
            "badges": badges,
        }

    async def record_showcase_view(
        self,
        showcase_id: int,
    ) -> None:
        """Record a view of a showcase."""
        result = await self.session.execute(
            select(CertificateShowcase).where(
                CertificateShowcase.id == showcase_id
            )
        )
        showcase = result.scalar_one_or_none()
        if showcase:
            showcase.total_views += 1
            showcase.last_viewed_at = utc_now()
            await self.session.commit()

    # ============ Certificate Groups ============

    async def create_group(
        self,
        name_ru: str,
        name_tj: str,
        description_ru: Optional[str] = None,
        description_tj: Optional[str] = None,
        icon: Optional[str] = None,
        color: str = "#4299e1",
        parent_id: Optional[int] = None,
    ) -> CertificateGroup:
        """Create a certificate group."""
        group = CertificateGroup(
            name_ru=name_ru,
            name_tj=name_tj,
            description_ru=description_ru,
            description_tj=description_tj,
            icon=icon,
            color=color,
            parent_id=parent_id,
        )

        self.session.add(group)
        await self.session.commit()
        await self.session.refresh(group)
        return group

    async def get_groups(
        self,
        parent_id: Optional[int] = None,
    ) -> List[CertificateGroup]:
        """Get certificate groups."""
        query = select(CertificateGroup).where(
            CertificateGroup.is_active == True
        )

        if parent_id is None:
            query = query.where(CertificateGroup.parent_id.is_(None))
        else:
            query = query.where(CertificateGroup.parent_id == parent_id)

        query = query.order_by(CertificateGroup.sort_order)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def add_certificate_to_group(
        self,
        certificate_id: int,
        group_id: int,
    ) -> CertificateGroupMembership:
        """Add a certificate to a group."""
        membership = CertificateGroupMembership(
            certificate_id=certificate_id,
            group_id=group_id,
        )

        self.session.add(membership)
        await self.session.commit()
        await self.session.refresh(membership)
        return membership

    # ============ Expiry Notifications ============

    async def get_expiring_certificates(
        self,
        days_ahead: int = 30,
    ) -> List[Certificate]:
        """Get certificates expiring within N days."""
        expiry_date = date.today() + timedelta(days=days_ahead)

        result = await self.session.execute(
            select(Certificate).where(
                and_(
                    Certificate.is_valid == True,
                    Certificate.valid_until.isnot(None),
                    Certificate.valid_until <= expiry_date,
                    Certificate.valid_until >= date.today(),
                )
            ).order_by(Certificate.valid_until.asc())
        )
        return list(result.scalars().all())

    async def record_expiry_notification(
        self,
        certificate_id: int,
        user_id: int,
        days_until_expiry: int,
        notification_type: str = "in_app",
    ) -> CertificateExpiryNotification:
        """Record that an expiry notification was sent."""
        notification = CertificateExpiryNotification(
            certificate_id=certificate_id,
            user_id=user_id,
            days_until_expiry=days_until_expiry,
            notification_type=notification_type,
        )

        self.session.add(notification)
        await self.session.commit()
        await self.session.refresh(notification)
        return notification

    async def check_notification_sent(
        self,
        certificate_id: int,
        days_until_expiry: int,
    ) -> bool:
        """Check if notification was already sent for this expiry period."""
        result = await self.session.execute(
            select(CertificateExpiryNotification).where(
                and_(
                    CertificateExpiryNotification.certificate_id == certificate_id,
                    CertificateExpiryNotification.days_until_expiry == days_until_expiry,
                )
            )
        )
        return result.scalar_one_or_none() is not None

    # ============ Statistics ============

    async def get_badge_stats(self) -> Dict:
        """Get badge statistics."""
        # Total badges
        total_result = await self.session.execute(
            select(func.count(Badge.id)).where(Badge.is_active == True)
        )
        total_badges = total_result.scalar() or 0

        # Total awarded
        awarded_result = await self.session.execute(
            select(func.count(UserBadge.id)).where(UserBadge.is_revoked == False)
        )
        total_awarded = awarded_result.scalar() or 0

        # By category
        category_result = await self.session.execute(
            select(Badge.category, func.count(UserBadge.id))
            .join(UserBadge, Badge.id == UserBadge.badge_id)
            .where(UserBadge.is_revoked == False)
            .group_by(Badge.category)
        )
        by_category = {row[0].value: row[1] for row in category_result.all()}

        # By level
        level_result = await self.session.execute(
            select(Badge.level, func.count(UserBadge.id))
            .join(UserBadge, Badge.id == UserBadge.badge_id)
            .where(UserBadge.is_revoked == False)
            .group_by(Badge.level)
        )
        by_level = {row[0].value: row[1] for row in level_result.all()}

        return {
            "total_badges": total_badges,
            "total_awarded": total_awarded,
            "by_category": by_category,
            "by_level": by_level,
        }

    async def get_sharing_stats(self) -> Dict:
        """Get certificate sharing statistics."""
        # Total shares
        total_result = await self.session.execute(
            select(func.count(CertificateShare.id))
        )
        total_shares = total_result.scalar() or 0

        # Total views
        views_result = await self.session.execute(
            select(func.sum(CertificateShare.view_count))
        )
        total_views = views_result.scalar() or 0

        # By platform
        platform_result = await self.session.execute(
            select(CertificateShare.platform, func.count(CertificateShare.id))
            .group_by(CertificateShare.platform)
        )
        by_platform = {row[0].value: row[1] for row in platform_result.all()}

        return {
            "total_shares": total_shares,
            "total_views": total_views,
            "by_platform": by_platform,
        }
