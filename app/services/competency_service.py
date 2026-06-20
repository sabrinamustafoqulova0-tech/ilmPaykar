"""
Competency Framework service - skills and learning plans management.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
import json
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.competency import (
    CompetencyFramework, CompetencyScale, CompetencyScaleLevel,
    Competency, UserCompetency, CompetencyEvidence,
    CourseCompetency, LearningPlan, LearningPlanCompetency,
    CompetencyStatus, EvidenceType, LearningPlanStatus
)
from app.schemas.advanced_features import (
    CompetencyFrameworkCreate, CompetencyFrameworkUpdate,
    CompetencyCreate, CompetencyUpdate,
    UserCompetencyAssess, LearningPlanCreate
)


class CompetencyService:
    """Service for competency framework operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # Frameworks

    async def create_framework(
        self,
        data: CompetencyFrameworkCreate,
        user_id: int
    ) -> CompetencyFramework:
        """Create a competency framework."""
        framework = CompetencyFramework(
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            version=data.version or "1.0",
            external_id=data.external_id,
            is_active=True,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(framework)
        await self.db.commit()
        await self.db.refresh(framework)
        return framework

    async def get_framework(self, framework_id: int) -> Optional[CompetencyFramework]:
        """Get framework by ID."""
        result = await self.db.execute(
            select(CompetencyFramework).where(CompetencyFramework.id == framework_id)
        )
        return result.scalar_one_or_none()

    async def get_frameworks(
        self,
        is_active: Optional[bool] = True,
        limit: int = 50,
        offset: int = 0
    ) -> List[CompetencyFramework]:
        """Get frameworks."""
        query = select(CompetencyFramework)

        if is_active is not None:
            query = query.where(CompetencyFramework.is_active == is_active)

        query = query.order_by(CompetencyFramework.created_at.desc()).offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def update_framework(
        self,
        framework_id: int,
        data: CompetencyFrameworkUpdate
    ) -> Optional[CompetencyFramework]:
        """Update framework."""
        framework = await self.get_framework(framework_id)
        if not framework:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(framework, key, value)
        framework.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(framework)
        return framework

    async def delete_framework(self, framework_id: int) -> bool:
        """Delete framework (soft delete)."""
        framework = await self.get_framework(framework_id)
        if not framework:
            return False

        framework.is_active = False
        framework.updated_at = utc_now()
        await self.db.commit()
        return True

    # Scales

    async def create_scale(
        self,
        framework_id: int,
        name_ru: str,
        name_tj: str,
        levels: List[dict]
    ) -> CompetencyScale:
        """Create a competency scale with levels."""
        scale = CompetencyScale(
            framework_id=framework_id,
            name_ru=name_ru,
            name_tj=name_tj,
            created_at=utc_now()
        )
        self.db.add(scale)
        await self.db.commit()
        await self.db.refresh(scale)

        # Create levels
        for level_data in levels:
            level = CompetencyScaleLevel(
                scale_id=scale.id,
                level=level_data.get("level", 1),
                name_ru=level_data.get("name_ru", ""),
                name_tj=level_data.get("name_tj", ""),
                description_ru=level_data.get("description_ru"),
                description_tj=level_data.get("description_tj"),
                proficiency=level_data.get("proficiency", False)
            )
            self.db.add(level)

        await self.db.commit()
        return scale

    async def get_scale(self, scale_id: int) -> Optional[CompetencyScale]:
        """Get scale with levels."""
        result = await self.db.execute(
            select(CompetencyScale).where(CompetencyScale.id == scale_id)
        )
        return result.scalar_one_or_none()

    async def get_scales_by_framework(
        self,
        framework_id: int
    ) -> List[CompetencyScale]:
        """Get scales for framework."""
        result = await self.db.execute(
            select(CompetencyScale).where(CompetencyScale.framework_id == framework_id)
        )
        return list(result.scalars().all())

    async def get_scale_levels(self, scale_id: int) -> List[CompetencyScaleLevel]:
        """Get levels for scale."""
        result = await self.db.execute(
            select(CompetencyScaleLevel)
            .where(CompetencyScaleLevel.scale_id == scale_id)
            .order_by(CompetencyScaleLevel.level)
        )
        return list(result.scalars().all())

    # Competencies

    async def create_competency(
        self,
        data: CompetencyCreate,
        user_id: int
    ) -> Competency:
        """Create a competency."""
        competency = Competency(
            framework_id=data.framework_id,
            scale_id=data.scale_id,
            parent_id=data.parent_id,
            code=data.code,
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            sort_order=data.sort_order or 0,
            external_id=data.external_id,
            is_active=True,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(competency)
        await self.db.commit()
        await self.db.refresh(competency)
        return competency

    async def get_competency(self, competency_id: int) -> Optional[Competency]:
        """Get competency by ID."""
        result = await self.db.execute(
            select(Competency).where(Competency.id == competency_id)
        )
        return result.scalar_one_or_none()

    async def get_competencies(
        self,
        framework_id: Optional[int] = None,
        parent_id: Optional[int] = None,
        is_active: Optional[bool] = True,
        limit: int = 100,
        offset: int = 0
    ) -> List[Competency]:
        """Get competencies with filtering."""
        query = select(Competency)

        conditions = []
        if framework_id:
            conditions.append(Competency.framework_id == framework_id)
        if parent_id is not None:
            if parent_id == 0:
                conditions.append(Competency.parent_id.is_(None))
            else:
                conditions.append(Competency.parent_id == parent_id)
        if is_active is not None:
            conditions.append(Competency.is_active == is_active)

        if conditions:
            query = query.where(and_(*conditions))

        query = query.order_by(Competency.sort_order, Competency.code).offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_competency_tree(
        self,
        framework_id: int
    ) -> List[dict]:
        """Get competency tree for framework."""
        competencies = await self.get_competencies(framework_id=framework_id, is_active=True, limit=1000)

        # Build tree
        competency_map = {c.id: {
            "id": c.id,
            "code": c.code,
            "name_ru": c.name_ru,
            "name_tj": c.name_tj,
            "parent_id": c.parent_id,
            "children": []
        } for c in competencies}

        tree = []
        for c in competencies:
            if c.parent_id and c.parent_id in competency_map:
                competency_map[c.parent_id]["children"].append(competency_map[c.id])
            elif not c.parent_id:
                tree.append(competency_map[c.id])

        return tree

    async def update_competency(
        self,
        competency_id: int,
        data: CompetencyUpdate
    ) -> Optional[Competency]:
        """Update competency."""
        competency = await self.get_competency(competency_id)
        if not competency:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(competency, key, value)
        competency.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(competency)
        return competency

    async def delete_competency(self, competency_id: int) -> bool:
        """Delete competency (soft delete)."""
        competency = await self.get_competency(competency_id)
        if not competency:
            return False

        competency.is_active = False
        competency.updated_at = utc_now()
        await self.db.commit()
        return True

    # User Competencies

    async def assess_user_competency(
        self,
        data: UserCompetencyAssess,
        assessed_by: int
    ) -> UserCompetency:
        """Assess or update user competency."""
        result = await self.db.execute(
            select(UserCompetency).where(
                UserCompetency.user_id == data.user_id,
                UserCompetency.competency_id == data.competency_id
            )
        )
        user_comp = result.scalar_one_or_none()

        if user_comp:
            user_comp.level = data.level
            user_comp.status = data.status or CompetencyStatus.IN_PROGRESS
            user_comp.assessed_by = assessed_by
            user_comp.assessed_at = utc_now()
            user_comp.notes = data.notes
            user_comp.updated_at = utc_now()
        else:
            user_comp = UserCompetency(
                user_id=data.user_id,
                competency_id=data.competency_id,
                level=data.level,
                status=data.status or CompetencyStatus.IN_PROGRESS,
                assessed_by=assessed_by,
                assessed_at=utc_now(),
                notes=data.notes,
                created_at=utc_now(),
                updated_at=utc_now()
            )
            self.db.add(user_comp)

        await self.db.commit()
        await self.db.refresh(user_comp)
        return user_comp

    async def get_user_competencies(
        self,
        user_id: int,
        framework_id: Optional[int] = None
    ) -> List[UserCompetency]:
        """Get user competencies."""
        query = select(UserCompetency).where(UserCompetency.user_id == user_id)

        if framework_id:
            query = query.join(Competency).where(Competency.framework_id == framework_id)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_user_competency(
        self,
        user_id: int,
        competency_id: int
    ) -> Optional[UserCompetency]:
        """Get specific user competency."""
        result = await self.db.execute(
            select(UserCompetency).where(
                UserCompetency.user_id == user_id,
                UserCompetency.competency_id == competency_id
            )
        )
        return result.scalar_one_or_none()

    # Competency Evidence

    async def add_evidence(
        self,
        user_competency_id: int,
        evidence_type: EvidenceType,
        source_type: str,
        source_id: int,
        description: Optional[str] = None,
        url: Optional[str] = None
    ) -> CompetencyEvidence:
        """Add evidence for competency."""
        evidence = CompetencyEvidence(
            user_competency_id=user_competency_id,
            evidence_type=evidence_type,
            source_type=source_type,
            source_id=source_id,
            description=description,
            url=url,
            created_at=utc_now()
        )
        self.db.add(evidence)
        await self.db.commit()
        await self.db.refresh(evidence)
        return evidence

    async def get_evidence(
        self,
        user_competency_id: int
    ) -> List[CompetencyEvidence]:
        """Get evidence for user competency."""
        result = await self.db.execute(
            select(CompetencyEvidence)
            .where(CompetencyEvidence.user_competency_id == user_competency_id)
            .order_by(CompetencyEvidence.created_at.desc())
        )
        return list(result.scalars().all())

    # Course-Competency Mapping

    async def map_course_to_competency(
        self,
        course_id: int,
        competency_id: int,
        target_level: int,
        is_primary: bool = False
    ) -> CourseCompetency:
        """Map course to competency."""
        mapping = CourseCompetency(
            course_id=course_id,
            competency_id=competency_id,
            target_level=target_level,
            is_primary=is_primary,
            created_at=utc_now()
        )
        self.db.add(mapping)
        await self.db.commit()
        await self.db.refresh(mapping)
        return mapping

    async def get_course_competencies(
        self,
        course_id: int
    ) -> List[CourseCompetency]:
        """Get competencies for course."""
        result = await self.db.execute(
            select(CourseCompetency).where(CourseCompetency.course_id == course_id)
        )
        return list(result.scalars().all())

    async def get_competency_courses(
        self,
        competency_id: int
    ) -> List[CourseCompetency]:
        """Get courses for competency."""
        result = await self.db.execute(
            select(CourseCompetency).where(CourseCompetency.competency_id == competency_id)
        )
        return list(result.scalars().all())

    async def remove_course_competency_mapping(
        self,
        course_id: int,
        competency_id: int
    ) -> bool:
        """Remove course-competency mapping."""
        result = await self.db.execute(
            select(CourseCompetency).where(
                CourseCompetency.course_id == course_id,
                CourseCompetency.competency_id == competency_id
            )
        )
        mapping = result.scalar_one_or_none()
        if not mapping:
            return False

        await self.db.delete(mapping)
        await self.db.commit()
        return True

    # Learning Plans

    async def create_learning_plan(
        self,
        data: LearningPlanCreate,
        created_by: int
    ) -> LearningPlan:
        """Create learning plan for user."""
        plan = LearningPlan(
            user_id=data.user_id,
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            due_date=data.due_date,
            status=LearningPlanStatus.DRAFT,
            created_by=created_by,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(plan)
        await self.db.commit()
        await self.db.refresh(plan)

        # Add competencies
        for comp_data in data.competencies:
            plan_comp = LearningPlanCompetency(
                learning_plan_id=plan.id,
                competency_id=comp_data.get("competency_id"),
                target_level=comp_data.get("target_level", 1),
                priority=comp_data.get("priority", "medium"),
                created_at=utc_now()
            )
            self.db.add(plan_comp)

        await self.db.commit()
        return plan

    async def get_learning_plan(self, plan_id: int) -> Optional[LearningPlan]:
        """Get learning plan by ID."""
        result = await self.db.execute(
            select(LearningPlan).where(LearningPlan.id == plan_id)
        )
        return result.scalar_one_or_none()

    async def get_user_learning_plans(
        self,
        user_id: int,
        status: Optional[LearningPlanStatus] = None
    ) -> List[LearningPlan]:
        """Get learning plans for user."""
        query = select(LearningPlan).where(LearningPlan.user_id == user_id)

        if status:
            query = query.where(LearningPlan.status == status)

        query = query.order_by(LearningPlan.created_at.desc())
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_plan_competencies(
        self,
        plan_id: int
    ) -> List[LearningPlanCompetency]:
        """Get competencies in learning plan."""
        result = await self.db.execute(
            select(LearningPlanCompetency)
            .where(LearningPlanCompetency.learning_plan_id == plan_id)
            .order_by(LearningPlanCompetency.priority)
        )
        return list(result.scalars().all())

    async def activate_learning_plan(
        self,
        plan_id: int
    ) -> Optional[LearningPlan]:
        """Activate learning plan."""
        plan = await self.get_learning_plan(plan_id)
        if not plan:
            return None

        plan.status = LearningPlanStatus.ACTIVE
        plan.updated_at = utc_now()
        await self.db.commit()
        await self.db.refresh(plan)
        return plan

    async def complete_learning_plan(
        self,
        plan_id: int
    ) -> Optional[LearningPlan]:
        """Mark learning plan as completed."""
        plan = await self.get_learning_plan(plan_id)
        if not plan:
            return None

        plan.status = LearningPlanStatus.COMPLETED
        plan.completed_at = utc_now()
        plan.updated_at = utc_now()
        await self.db.commit()
        await self.db.refresh(plan)
        return plan

    async def update_plan_competency_progress(
        self,
        plan_id: int,
        competency_id: int,
        current_level: int
    ) -> Optional[LearningPlanCompetency]:
        """Update competency progress in plan."""
        result = await self.db.execute(
            select(LearningPlanCompetency).where(
                LearningPlanCompetency.learning_plan_id == plan_id,
                LearningPlanCompetency.competency_id == competency_id
            )
        )
        plan_comp = result.scalar_one_or_none()
        if not plan_comp:
            return None

        plan_comp.current_level = current_level
        if current_level >= plan_comp.target_level:
            plan_comp.achieved_at = utc_now()

        await self.db.commit()
        await self.db.refresh(plan_comp)
        return plan_comp

    # Gap Analysis

    async def get_user_competency_gaps(
        self,
        user_id: int,
        framework_id: int,
        position_competencies: Optional[List[dict]] = None
    ) -> List[Dict[str, Any]]:
        """Get competency gaps for user."""
        # Get all competencies in framework
        competencies = await self.get_competencies(framework_id=framework_id, is_active=True)

        # Get user competencies
        user_comps = await self.get_user_competencies(user_id, framework_id)
        user_comp_map = {uc.competency_id: uc for uc in user_comps}

        gaps = []
        for comp in competencies:
            user_comp = user_comp_map.get(comp.id)
            current_level = user_comp.level if user_comp else 0

            # Determine target level
            target_level = 0
            if position_competencies:
                for pc in position_competencies:
                    if pc.get("competency_id") == comp.id:
                        target_level = pc.get("target_level", 0)
                        break

            if target_level > 0 and current_level < target_level:
                gaps.append({
                    "competency_id": comp.id,
                    "competency_code": comp.code,
                    "competency_name_ru": comp.name_ru,
                    "competency_name_tj": comp.name_tj,
                    "current_level": current_level,
                    "target_level": target_level,
                    "gap": target_level - current_level
                })

        return sorted(gaps, key=lambda x: x["gap"], reverse=True)

    # Statistics

    async def get_framework_stats(
        self,
        framework_id: int
    ) -> Dict[str, Any]:
        """Get framework statistics."""
        # Total competencies
        comp_result = await self.db.execute(
            select(func.count(Competency.id)).where(
                Competency.framework_id == framework_id,
                Competency.is_active == True
            )
        )
        total_competencies = comp_result.scalar() or 0

        # Users with assessments
        users_result = await self.db.execute(
            select(func.count(func.distinct(UserCompetency.user_id)))
            .join(Competency)
            .where(Competency.framework_id == framework_id)
        )
        users_assessed = users_result.scalar() or 0

        # Average proficiency
        avg_result = await self.db.execute(
            select(func.avg(UserCompetency.level))
            .join(Competency)
            .where(Competency.framework_id == framework_id)
        )
        avg_level = avg_result.scalar() or 0

        return {
            "framework_id": framework_id,
            "total_competencies": total_competencies,
            "users_assessed": users_assessed,
            "average_level": round(avg_level, 2) if avg_level else 0
        }
