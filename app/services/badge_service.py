"""
Badge service - OpenBadges functionality.
"""

from datetime import datetime, timedelta
from typing import Optional, List
import json
import uuid
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.badges import (
    BadgeTemplate, BadgeIssued, BadgeEndorsement,
    BadgeVisibility
)
from app.schemas.advanced_features import (
    BadgeTemplateCreate, BadgeTemplateUpdate,
    BadgeIssueRequest, BadgeShareRequest
)


class BadgeService:
    """Service for badge operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_template(
        self,
        data: BadgeTemplateCreate,
        user_id: int
    ) -> BadgeTemplate:
        """Create a badge template."""
        template = BadgeTemplate(
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            image_url=data.image_url,
            criteria_narrative_ru=data.criteria_narrative_ru,
            criteria_narrative_tj=data.criteria_narrative_tj,
            criteria_json=data.criteria_json,
            issuer_name=data.issuer_name,
            issuer_url=data.issuer_url,
            issuer_email=data.issuer_email,
            expires_days=data.expires_days,
            is_open_badge=data.is_open_badge,
            auto_issue=data.auto_issue,
            auto_issue_config_json=data.auto_issue_config_json,
            course_id=data.course_id,
            learning_path_id=data.learning_path_id,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(template)
        await self.db.commit()
        await self.db.refresh(template)
        return template

    async def get_template(self, template_id: int) -> Optional[BadgeTemplate]:
        """Get template by ID."""
        result = await self.db.execute(
            select(BadgeTemplate).where(BadgeTemplate.id == template_id)
        )
        return result.scalar_one_or_none()

    async def get_templates(
        self,
        is_active: Optional[bool] = True,
        course_id: Optional[int] = None,
        learning_path_id: Optional[int] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[BadgeTemplate]:
        """Get badge templates with filtering."""
        query = select(BadgeTemplate)

        conditions = []
        if is_active is not None:
            conditions.append(BadgeTemplate.is_active == is_active)
        if course_id:
            conditions.append(BadgeTemplate.course_id == course_id)
        if learning_path_id:
            conditions.append(BadgeTemplate.learning_path_id == learning_path_id)

        if conditions:
            query = query.where(*conditions)

        query = query.order_by(BadgeTemplate.created_at.desc()).offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def update_template(
        self,
        template_id: int,
        data: BadgeTemplateUpdate
    ) -> Optional[BadgeTemplate]:
        """Update badge template."""
        template = await self.get_template(template_id)
        if not template:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(template, key, value)
        template.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(template)
        return template

    async def delete_template(self, template_id: int) -> bool:
        """Delete badge template (soft delete by deactivating)."""
        template = await self.get_template(template_id)
        if not template:
            return False

        template.is_active = False
        template.updated_at = utc_now()
        await self.db.commit()
        return True

    async def issue_badge(
        self,
        template_id: int,
        data: BadgeIssueRequest,
        issued_by: int,
        source_type: Optional[str] = None,
        source_id: Optional[int] = None
    ) -> Optional[BadgeIssued]:
        """Issue a badge to a user."""
        template = await self.get_template(template_id)
        if not template or not template.is_active:
            return None

        # Check if already issued
        result = await self.db.execute(
            select(BadgeIssued).where(
                BadgeIssued.badge_template_id == template_id,
                BadgeIssued.user_id == data.user_id,
                BadgeIssued.revoked == False
            )
        )
        if result.scalar_one_or_none():
            return None  # Already issued

        # Calculate expiry
        expires_at = None
        if template.expires_days:
            expires_at = utc_now() + timedelta(days=template.expires_days)

        badge_uid = str(uuid.uuid4())

        issued_badge = BadgeIssued(
            badge_template_id=template_id,
            user_id=data.user_id,
            uid=badge_uid,
            issued_at=utc_now(),
            expires_at=expires_at,
            evidence_url=data.evidence_url,
            evidence_narrative=data.evidence_narrative,
            issued_by=issued_by,
            source_type=source_type,
            source_id=source_id,
            created_at=utc_now()
        )

        # Generate OpenBadge assertion if enabled
        if template.is_open_badge:
            assertion = self._generate_assertion(template, issued_badge)
            issued_badge.assertion_json = json.dumps(assertion)
            # TODO: Generate baked image with embedded assertion

        self.db.add(issued_badge)

        # Update template stats
        template.total_issued += 1

        await self.db.commit()
        await self.db.refresh(issued_badge)
        return issued_badge

    def _generate_assertion(
        self,
        template: BadgeTemplate,
        badge: BadgeIssued
    ) -> dict:
        """Generate OpenBadge 2.0 assertion."""
        base_url = "https://ilm.paykar.tj"  # TODO: Get from config

        assertion = {
            "@context": "https://w3id.org/openbadges/v2",
            "type": "Assertion",
            "id": f"{base_url}/api/v1/badges/{badge.uid}/assertion.json",
            "recipient": {
                "type": "email",
                "identity": f"sha256${badge.user_id}",  # TODO: Use actual email hash
                "hashed": True
            },
            "badge": {
                "type": "BadgeClass",
                "id": f"{base_url}/api/v1/badges/templates/{template.id}.json",
                "name": template.name_ru,
                "description": template.description_ru,
                "image": template.image_url,
                "criteria": {
                    "narrative": template.criteria_narrative_ru
                },
                "issuer": {
                    "type": "Issuer",
                    "id": f"{base_url}/api/v1/badges/issuer.json",
                    "name": template.issuer_name,
                    "url": template.issuer_url or base_url,
                    "email": template.issuer_email
                }
            },
            "issuedOn": badge.issued_at.isoformat(),
            "verification": {
                "type": "hosted"
            }
        }

        if badge.evidence_url:
            assertion["evidence"] = {
                "type": "Evidence",
                "id": badge.evidence_url,
                "narrative": badge.evidence_narrative
            }

        if badge.expires_at:
            assertion["expires"] = badge.expires_at.isoformat()

        return assertion

    async def get_issued_badge(self, badge_id: int) -> Optional[BadgeIssued]:
        """Get issued badge by ID."""
        result = await self.db.execute(
            select(BadgeIssued).where(BadgeIssued.id == badge_id)
        )
        return result.scalar_one_or_none()

    async def get_issued_badge_by_uid(self, uid: str) -> Optional[BadgeIssued]:
        """Get issued badge by UID."""
        result = await self.db.execute(
            select(BadgeIssued).where(BadgeIssued.uid == uid)
        )
        return result.scalar_one_or_none()

    async def get_user_badges(
        self,
        user_id: int,
        include_revoked: bool = False,
        limit: int = 50,
        offset: int = 0
    ) -> List[BadgeIssued]:
        """Get badges for a user."""
        query = select(BadgeIssued).where(BadgeIssued.user_id == user_id)

        if not include_revoked:
            query = query.where(BadgeIssued.revoked == False)

        query = query.order_by(BadgeIssued.issued_at.desc()).offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def revoke_badge(
        self,
        badge_id: int,
        reason: str
    ) -> Optional[BadgeIssued]:
        """Revoke an issued badge."""
        badge = await self.get_issued_badge(badge_id)
        if not badge:
            return None

        badge.revoked = True
        badge.revoked_at = utc_now()
        badge.revocation_reason = reason

        await self.db.commit()
        await self.db.refresh(badge)
        return badge

    async def update_visibility(
        self,
        badge_id: int,
        user_id: int,
        visibility: str
    ) -> Optional[BadgeIssued]:
        """Update badge visibility."""
        badge = await self.get_issued_badge(badge_id)
        if not badge or badge.user_id != user_id:
            return None

        badge.visibility = visibility
        await self.db.commit()
        await self.db.refresh(badge)
        return badge

    async def share_badge(
        self,
        badge_id: int,
        user_id: int,
        data: BadgeShareRequest
    ) -> Optional[BadgeIssued]:
        """Record badge share to external platform."""
        badge = await self.get_issued_badge(badge_id)
        if not badge or badge.user_id != user_id:
            return None

        shared_to = json.loads(badge.shared_to_json) if badge.shared_to_json else []
        shared_to.append({
            "platform": data.platform,
            "shared_at": utc_now().isoformat()
        })
        badge.shared_to_json = json.dumps(shared_to)

        await self.db.commit()
        await self.db.refresh(badge)
        return badge

    async def check_and_auto_issue(
        self,
        user_id: int,
        event_type: str,
        event_id: int
    ) -> List[BadgeIssued]:
        """Check and auto-issue badges based on completion events."""
        # Get templates with auto-issue enabled
        result = await self.db.execute(
            select(BadgeTemplate).where(
                BadgeTemplate.auto_issue == True,
                BadgeTemplate.is_active == True
            )
        )
        templates = result.scalars().all()

        issued_badges = []

        for template in templates:
            if not template.auto_issue_config_json:
                continue

            config = json.loads(template.auto_issue_config_json)

            # Check if event matches criteria
            if config.get("event_type") != event_type:
                continue

            # Check course completion
            if event_type == "course_completion" and template.course_id:
                if event_id == template.course_id:
                    badge = await self.issue_badge(
                        template.id,
                        BadgeIssueRequest(user_id=user_id),
                        issued_by=0,  # System
                        source_type="course",
                        source_id=event_id
                    )
                    if badge:
                        issued_badges.append(badge)

            # Check learning path completion
            elif event_type == "path_completion" and template.learning_path_id:
                if event_id == template.learning_path_id:
                    badge = await self.issue_badge(
                        template.id,
                        BadgeIssueRequest(user_id=user_id),
                        issued_by=0,  # System
                        source_type="learning_path",
                        source_id=event_id
                    )
                    if badge:
                        issued_badges.append(badge)

        return issued_badges

    async def get_badge_stats(
        self,
        template_id: Optional[int] = None
    ) -> dict:
        """Get badge statistics."""
        query = select(func.count(BadgeIssued.id))

        if template_id:
            query = query.where(BadgeIssued.badge_template_id == template_id)

        result = await self.db.execute(query.where(BadgeIssued.revoked == False))
        total_active = result.scalar()

        result = await self.db.execute(query.where(BadgeIssued.revoked == True))
        total_revoked = result.scalar()

        return {
            "total_active": total_active or 0,
            "total_revoked": total_revoked or 0
        }
