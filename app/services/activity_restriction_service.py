"""
Activity Restrictions service - conditional activities.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
import json
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity_restrictions import (
    ActivityRestriction, ActivityRestrictionRule,
    RestrictionType, RestrictionOperator
)
from app.schemas.advanced_features import (
    ActivityRestrictionCreate, ActivityRestrictionUpdate,
    ActivityRestrictionRuleCreate
)


class ActivityRestrictionService:
    """Service for activity restriction operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_restriction(
        self,
        data: ActivityRestrictionCreate,
        user_id: int
    ) -> ActivityRestriction:
        """Create an activity restriction."""
        restriction = ActivityRestriction(
            module_id=data.module_id,
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            show_availability=data.show_availability,
            require_all=data.require_all,
            is_active=True,
            sort_order=data.sort_order or 0,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(restriction)
        await self.db.commit()
        await self.db.refresh(restriction)
        return restriction

    async def get_restriction(self, restriction_id: int) -> Optional[ActivityRestriction]:
        """Get restriction by ID."""
        result = await self.db.execute(
            select(ActivityRestriction).where(ActivityRestriction.id == restriction_id)
        )
        return result.scalar_one_or_none()

    async def get_module_restrictions(
        self,
        module_id: int
    ) -> List[ActivityRestriction]:
        """Get restrictions for a module."""
        result = await self.db.execute(
            select(ActivityRestriction)
            .where(
                ActivityRestriction.module_id == module_id,
                ActivityRestriction.is_active == True
            )
            .order_by(ActivityRestriction.sort_order)
        )
        return list(result.scalars().all())

    async def update_restriction(
        self,
        restriction_id: int,
        data: ActivityRestrictionUpdate
    ) -> Optional[ActivityRestriction]:
        """Update restriction."""
        restriction = await self.get_restriction(restriction_id)
        if not restriction:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(restriction, key, value)
        restriction.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(restriction)
        return restriction

    async def delete_restriction(self, restriction_id: int) -> bool:
        """Delete restriction."""
        restriction = await self.get_restriction(restriction_id)
        if not restriction:
            return False

        await self.db.delete(restriction)
        await self.db.commit()
        return True

    # Rules

    async def add_rule(
        self,
        restriction_id: int,
        data: ActivityRestrictionRuleCreate
    ) -> ActivityRestrictionRule:
        """Add a rule to restriction."""
        rule = ActivityRestrictionRule(
            restriction_id=restriction_id,
            rule_type=data.rule_type,
            operator=data.operator,
            value_json=json.dumps(data.value) if data.value else None,
            reference_module_id=data.reference_module_id,
            reference_quiz_id=data.reference_quiz_id,
            reference_group_id=data.reference_group_id,
            sort_order=data.sort_order or 0,
            created_at=utc_now()
        )
        self.db.add(rule)
        await self.db.commit()
        await self.db.refresh(rule)
        return rule

    async def get_rule(self, rule_id: int) -> Optional[ActivityRestrictionRule]:
        """Get rule by ID."""
        result = await self.db.execute(
            select(ActivityRestrictionRule).where(ActivityRestrictionRule.id == rule_id)
        )
        return result.scalar_one_or_none()

    async def get_restriction_rules(
        self,
        restriction_id: int
    ) -> List[ActivityRestrictionRule]:
        """Get rules for restriction."""
        result = await self.db.execute(
            select(ActivityRestrictionRule)
            .where(ActivityRestrictionRule.restriction_id == restriction_id)
            .order_by(ActivityRestrictionRule.sort_order)
        )
        return list(result.scalars().all())

    async def update_rule(
        self,
        rule_id: int,
        data: dict
    ) -> Optional[ActivityRestrictionRule]:
        """Update rule."""
        rule = await self.get_rule(rule_id)
        if not rule:
            return None

        if "value" in data:
            data["value_json"] = json.dumps(data.pop("value"))

        for key, value in data.items():
            setattr(rule, key, value)

        await self.db.commit()
        await self.db.refresh(rule)
        return rule

    async def delete_rule(self, rule_id: int) -> bool:
        """Delete rule."""
        rule = await self.get_rule(rule_id)
        if not rule:
            return False

        await self.db.delete(rule)
        await self.db.commit()
        return True

    # Evaluation

    async def check_access(
        self,
        module_id: int,
        user_id: int,
        user_context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Check if user can access module based on restrictions."""
        restrictions = await self.get_module_restrictions(module_id)

        if not restrictions:
            return {"allowed": True, "reason": None}

        results = []
        for restriction in restrictions:
            rules = await self.get_restriction_rules(restriction.id)
            if not rules:
                continue

            rule_results = []
            for rule in rules:
                passed = await self._evaluate_rule(rule, user_id, user_context)
                rule_results.append({
                    "rule_id": rule.id,
                    "rule_type": rule.rule_type,
                    "passed": passed
                })

            # Check if restriction is satisfied
            if restriction.require_all:
                satisfied = all(r["passed"] for r in rule_results)
            else:
                satisfied = any(r["passed"] for r in rule_results)

            results.append({
                "restriction_id": restriction.id,
                "name_ru": restriction.name_ru,
                "name_tj": restriction.name_tj,
                "satisfied": satisfied,
                "rules": rule_results,
                "show_availability": restriction.show_availability
            })

        # All restrictions must be satisfied
        allowed = all(r["satisfied"] for r in results)
        failed_restrictions = [r for r in results if not r["satisfied"]]

        return {
            "allowed": allowed,
            "restrictions": results,
            "failed_restrictions": failed_restrictions,
            "reason": self._get_failure_reason(failed_restrictions) if not allowed else None
        }

    async def _evaluate_rule(
        self,
        rule: ActivityRestrictionRule,
        user_id: int,
        context: Dict[str, Any]
    ) -> bool:
        """Evaluate a single rule."""
        rule_type = rule.rule_type
        operator = rule.operator
        value = json.loads(rule.value_json) if rule.value_json else None

        if rule_type == RestrictionType.COMPLETION:
            # Check module completion
            completed_modules = context.get("completed_modules", [])
            if operator == RestrictionOperator.EQUAL:
                return rule.reference_module_id in completed_modules
            elif operator == RestrictionOperator.NOT_EQUAL:
                return rule.reference_module_id not in completed_modules

        elif rule_type == RestrictionType.GRADE:
            # Check grade threshold
            grades = context.get("grades", {})
            grade = grades.get(str(rule.reference_module_id), 0)
            threshold = value if isinstance(value, (int, float)) else 0

            if operator == RestrictionOperator.GREATER_THAN:
                return grade > threshold
            elif operator == RestrictionOperator.GREATER_EQUAL:
                return grade >= threshold
            elif operator == RestrictionOperator.LESS_THAN:
                return grade < threshold
            elif operator == RestrictionOperator.LESS_EQUAL:
                return grade <= threshold
            elif operator == RestrictionOperator.EQUAL:
                return grade == threshold

        elif rule_type == RestrictionType.DATE:
            # Check date restriction
            now = utc_now()
            if value:
                target_date = datetime.fromisoformat(value)
                if operator == RestrictionOperator.GREATER_THAN:
                    return now > target_date
                elif operator == RestrictionOperator.LESS_THAN:
                    return now < target_date

        elif rule_type == RestrictionType.GROUP:
            # Check group membership
            user_groups = context.get("groups", [])
            if operator == RestrictionOperator.EQUAL:
                return rule.reference_group_id in user_groups
            elif operator == RestrictionOperator.NOT_EQUAL:
                return rule.reference_group_id not in user_groups

        elif rule_type == RestrictionType.PROFILE:
            # Check profile field
            profile = context.get("profile", {})
            field = value.get("field") if isinstance(value, dict) else None
            expected = value.get("value") if isinstance(value, dict) else None

            if field and expected:
                actual = profile.get(field)
                if operator == RestrictionOperator.EQUAL:
                    return actual == expected
                elif operator == RestrictionOperator.NOT_EQUAL:
                    return actual != expected

        elif rule_type == RestrictionType.ROLE:
            # Check user role
            user_roles = context.get("roles", [])
            if operator == RestrictionOperator.EQUAL:
                return value in user_roles
            elif operator == RestrictionOperator.NOT_EQUAL:
                return value not in user_roles

        return False

    def _get_failure_reason(
        self,
        failed_restrictions: List[Dict[str, Any]]
    ) -> str:
        """Generate failure reason message."""
        if not failed_restrictions:
            return ""

        # Return first restriction name as reason
        first = failed_restrictions[0]
        return first.get("name_ru") or first.get("name_tj") or "Доступ ограничен"

    # Utilities

    async def copy_restrictions(
        self,
        source_module_id: int,
        target_module_id: int,
        user_id: int
    ) -> List[ActivityRestriction]:
        """Copy restrictions from one module to another."""
        source_restrictions = await self.get_module_restrictions(source_module_id)
        new_restrictions = []

        for source in source_restrictions:
            # Create new restriction
            new_restriction = ActivityRestriction(
                module_id=target_module_id,
                name_ru=source.name_ru,
                name_tj=source.name_tj,
                description_ru=source.description_ru,
                description_tj=source.description_tj,
                show_availability=source.show_availability,
                require_all=source.require_all,
                is_active=source.is_active,
                sort_order=source.sort_order,
                created_by=user_id,
                created_at=utc_now(),
                updated_at=utc_now()
            )
            self.db.add(new_restriction)
            await self.db.commit()
            await self.db.refresh(new_restriction)

            # Copy rules
            source_rules = await self.get_restriction_rules(source.id)
            for rule in source_rules:
                new_rule = ActivityRestrictionRule(
                    restriction_id=new_restriction.id,
                    rule_type=rule.rule_type,
                    operator=rule.operator,
                    value_json=rule.value_json,
                    reference_module_id=rule.reference_module_id,
                    reference_quiz_id=rule.reference_quiz_id,
                    reference_group_id=rule.reference_group_id,
                    sort_order=rule.sort_order,
                    created_at=utc_now()
                )
                self.db.add(new_rule)

            await self.db.commit()
            new_restrictions.append(new_restriction)

        return new_restrictions
