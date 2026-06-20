"""
Enrollment Rules Service - automatic course assignment based on conditions.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, and_, or_

from app.models.enrollment_rules import (
    EnrollmentRule, EnrollmentRuleCondition, EnrollmentRuleAction,
    EnrollmentRuleExecution, EnrollmentRuleUserLog,
    RuleConditionType, RuleActionType, RuleTriggerType
)
from app.models.user import User
from app.models.course import Course
from app.models.learning_path import LearningPath, Enrollment
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


class EnrollmentRulesService:
    """Service for automatic enrollment rules."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Rule CRUD ============

    async def get_rules(
        self,
        is_active: Optional[bool] = None,
        trigger_type: Optional[RuleTriggerType] = None,
        skip: int = 0,
        limit: int = 50
    ) -> List[EnrollmentRule]:
        """Get enrollment rules with optional filtering."""
        query = select(EnrollmentRule)

        if is_active is not None:
            query = query.where(EnrollmentRule.is_active == is_active)
        if trigger_type:
            query = query.where(EnrollmentRule.trigger_type == trigger_type)

        query = query.order_by(EnrollmentRule.priority.desc(), EnrollmentRule.id)
        query = query.offset(skip).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_rule(self, rule_id: int) -> Optional[EnrollmentRule]:
        """Get rule by ID with conditions and actions."""
        result = await self.session.execute(
            select(EnrollmentRule).where(EnrollmentRule.id == rule_id)
        )
        return result.scalar_one_or_none()

    async def get_rule_with_details(self, rule_id: int) -> Optional[Dict]:
        """Get rule with conditions and actions."""
        rule = await self.get_rule(rule_id)
        if not rule:
            return None

        # Get conditions
        cond_result = await self.session.execute(
            select(EnrollmentRuleCondition)
            .where(EnrollmentRuleCondition.rule_id == rule_id)
            .order_by(EnrollmentRuleCondition.sort_order)
        )
        conditions = list(cond_result.scalars().all())

        # Get actions
        act_result = await self.session.execute(
            select(EnrollmentRuleAction)
            .where(EnrollmentRuleAction.rule_id == rule_id)
            .order_by(EnrollmentRuleAction.sort_order)
        )
        actions = list(act_result.scalars().all())

        return {
            "rule": rule,
            "conditions": conditions,
            "actions": actions
        }

    async def create_rule(
        self,
        name_ru: str,
        trigger_type: RuleTriggerType,
        created_by: int,
        name_tj: Optional[str] = None,
        description_ru: Optional[str] = None,
        description_tj: Optional[str] = None,
        schedule_cron: Optional[str] = None,
        trigger_date: Optional[datetime] = None,
        match_all_conditions: bool = True,
        deadline_days: Optional[int] = None,
        priority: int = 0,
        is_retroactive: bool = False,
        is_active: bool = True
    ) -> EnrollmentRule:
        """Create enrollment rule."""
        rule = EnrollmentRule(
            name_ru=name_ru,
            name_tj=name_tj,
            description_ru=description_ru,
            description_tj=description_tj,
            trigger_type=trigger_type,
            schedule_cron=schedule_cron,
            trigger_date=trigger_date,
            match_all_conditions=match_all_conditions,
            deadline_days=deadline_days,
            priority=priority,
            is_retroactive=is_retroactive,
            is_active=is_active,
            created_by=created_by
        )
        self.session.add(rule)
        await self.session.commit()
        await self.session.refresh(rule)
        return rule

    async def update_rule(
        self,
        rule_id: int,
        updated_by: int,
        **kwargs
    ) -> Optional[EnrollmentRule]:
        """Update enrollment rule."""
        rule = await self.get_rule(rule_id)
        if not rule:
            return None

        for key, value in kwargs.items():
            if hasattr(rule, key) and value is not None:
                setattr(rule, key, value)

        rule.updated_by = updated_by
        rule.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(rule)
        return rule

    async def delete_rule(self, rule_id: int) -> bool:
        """Delete enrollment rule and related data."""
        rule = await self.get_rule(rule_id)
        if not rule:
            return False

        # Delete conditions
        await self.session.execute(
            select(EnrollmentRuleCondition)
            .where(EnrollmentRuleCondition.rule_id == rule_id)
        )

        # Delete actions
        await self.session.execute(
            select(EnrollmentRuleAction)
            .where(EnrollmentRuleAction.rule_id == rule_id)
        )

        await self.session.delete(rule)
        await self.session.commit()
        return True

    # ============ Conditions ============

    async def add_condition(
        self,
        rule_id: int,
        condition_type: RuleConditionType,
        operator: str = "equals",
        value_string: Optional[str] = None,
        value_int: Optional[int] = None,
        value_json: Optional[str] = None,
        value_date_from: Optional[datetime] = None,
        value_date_to: Optional[datetime] = None,
        sort_order: int = 0
    ) -> EnrollmentRuleCondition:
        """Add condition to rule."""
        condition = EnrollmentRuleCondition(
            rule_id=rule_id,
            condition_type=condition_type,
            operator=operator,
            value_string=value_string,
            value_int=value_int,
            value_json=value_json,
            value_date_from=value_date_from,
            value_date_to=value_date_to,
            sort_order=sort_order
        )
        self.session.add(condition)
        await self.session.commit()
        await self.session.refresh(condition)
        return condition

    async def remove_condition(self, condition_id: int) -> bool:
        """Remove condition from rule."""
        result = await self.session.execute(
            select(EnrollmentRuleCondition)
            .where(EnrollmentRuleCondition.id == condition_id)
        )
        condition = result.scalar_one_or_none()
        if not condition:
            return False

        await self.session.delete(condition)
        await self.session.commit()
        return True

    # ============ Actions ============

    async def add_action(
        self,
        rule_id: int,
        action_type: RuleActionType,
        course_id: Optional[int] = None,
        learning_path_id: Optional[int] = None,
        badge_id: Optional[int] = None,
        notification_template_id: Optional[int] = None,
        group_id: Optional[int] = None,
        action_config_json: Optional[str] = None,
        sort_order: int = 0
    ) -> EnrollmentRuleAction:
        """Add action to rule."""
        action = EnrollmentRuleAction(
            rule_id=rule_id,
            action_type=action_type,
            course_id=course_id,
            learning_path_id=learning_path_id,
            badge_id=badge_id,
            notification_template_id=notification_template_id,
            group_id=group_id,
            action_config_json=action_config_json,
            sort_order=sort_order
        )
        self.session.add(action)
        await self.session.commit()
        await self.session.refresh(action)
        return action

    async def remove_action(self, action_id: int) -> bool:
        """Remove action from rule."""
        result = await self.session.execute(
            select(EnrollmentRuleAction)
            .where(EnrollmentRuleAction.id == action_id)
        )
        action = result.scalar_one_or_none()
        if not action:
            return False

        await self.session.delete(action)
        await self.session.commit()
        return True

    # ============ Rule Evaluation ============

    async def evaluate_user(
        self,
        user: User,
        trigger_type: RuleTriggerType
    ) -> List[Dict]:
        """Evaluate all applicable rules for a user."""
        # Get active rules for this trigger
        rules = await self.get_rules(
            is_active=True,
            trigger_type=trigger_type
        )

        matched_rules = []
        for rule in rules:
            if await self._user_matches_rule(user, rule):
                matched_rules.append(rule)

        return matched_rules

    async def _user_matches_rule(
        self,
        user: User,
        rule: EnrollmentRule
    ) -> bool:
        """Check if user matches rule conditions."""
        details = await self.get_rule_with_details(rule.id)
        if not details:
            return False

        conditions = details["conditions"]
        if not conditions:
            return True  # No conditions = match all

        results = []
        for condition in conditions:
            match = await self._evaluate_condition(user, condition)
            results.append(match)

        if rule.match_all_conditions:
            return all(results)
        else:
            return any(results)

    async def _evaluate_condition(
        self,
        user: User,
        condition: EnrollmentRuleCondition
    ) -> bool:
        """Evaluate single condition against user."""
        cond_type = condition.condition_type
        operator = condition.operator

        if cond_type == RuleConditionType.NEW_EMPLOYEE:
            days = condition.value_int or 30
            if user.created_at:
                cutoff = utc_now() - timedelta(days=days)
                return user.created_at >= cutoff
            return False

        elif cond_type == RuleConditionType.STORE:
            if condition.value_json:
                store_ids = json.loads(condition.value_json)
                if operator == "in":
                    return user.store_id in store_ids
                elif operator == "not_in":
                    return user.store_id not in store_ids
            elif condition.value_int:
                if operator == "equals":
                    return user.store_id == condition.value_int
                elif operator == "not_equals":
                    return user.store_id != condition.value_int
            return False

        elif cond_type == RuleConditionType.POSITION:
            if condition.value_string:
                user_position = getattr(user, 'position', '') or ''
                if operator == "equals":
                    return user_position.lower() == condition.value_string.lower()
                elif operator == "contains":
                    return condition.value_string.lower() in user_position.lower()
            return False

        elif cond_type == RuleConditionType.ROLE:
            if condition.value_string:
                user_roles = [r.name for r in (user.roles or [])]
                if operator == "equals":
                    return condition.value_string in user_roles
                elif operator == "not_equals":
                    return condition.value_string not in user_roles
            return False

        elif cond_type == RuleConditionType.HIRE_DATE_RANGE:
            if condition.value_date_from and condition.value_date_to:
                hire_date = getattr(user, 'hire_date', None) or user.created_at
                return condition.value_date_from <= hire_date <= condition.value_date_to
            return False

        elif cond_type == RuleConditionType.COMPLETED_COURSE:
            if condition.value_int:
                result = await self.session.execute(
                    select(Enrollment).where(
                        Enrollment.user_id == user.id,
                        Enrollment.course_id == condition.value_int,
                        Enrollment.status == "completed"
                    )
                )
                return result.scalar_one_or_none() is not None
            return False

        elif cond_type == RuleConditionType.NOT_COMPLETED:
            if condition.value_int:
                result = await self.session.execute(
                    select(Enrollment).where(
                        Enrollment.user_id == user.id,
                        Enrollment.course_id == condition.value_int,
                        Enrollment.status == "completed"
                    )
                )
                return result.scalar_one_or_none() is None
            return False

        return False

    # ============ Rule Execution ============

    async def execute_rule(
        self,
        rule_id: int,
        triggered_by: Optional[int] = None,
        target_user_ids: Optional[List[int]] = None
    ) -> EnrollmentRuleExecution:
        """Execute enrollment rule."""
        rule = await self.get_rule(rule_id)
        if not rule:
            raise ValueError(f"Rule {rule_id} not found")

        # Create execution record
        execution = EnrollmentRuleExecution(
            rule_id=rule_id,
            trigger_type=rule.trigger_type.value,
            triggered_by=triggered_by
        )
        self.session.add(execution)
        await self.session.commit()
        await self.session.refresh(execution)

        try:
            # Get users to evaluate
            if target_user_ids:
                result = await self.session.execute(
                    select(User).where(User.id.in_(target_user_ids))
                )
                users = list(result.scalars().all())
            else:
                result = await self.session.execute(
                    select(User).where(User.is_active == True)
                )
                users = list(result.scalars().all())

            execution.users_evaluated = len(users)

            # Get rule details
            details = await self.get_rule_with_details(rule_id)
            actions = details["actions"]

            matched_users = []
            for user in users:
                if await self._user_matches_rule(user, rule):
                    matched_users.append(user)

            execution.users_matched = len(matched_users)

            # Execute actions for matched users
            enrolled_count = 0
            errors = 0

            for user in matched_users:
                for action in actions:
                    success, error = await self._execute_action(user, action, execution.id)
                    if success:
                        enrolled_count += 1
                    else:
                        errors += 1
                        logger.error(f"Action failed for user {user.id}: {error}")

            execution.users_enrolled = enrolled_count
            execution.errors_count = errors
            execution.status = "completed"
            execution.finished_at = utc_now()

            # Update rule stats
            rule.last_run_at = utc_now()
            rule.last_run_affected = execution.users_enrolled

            await self.session.commit()
            await self.session.refresh(execution)
            return execution

        except Exception as e:
            logger.exception(f"Rule execution failed: {e}")
            execution.status = "failed"
            execution.error_message = str(e)
            execution.finished_at = utc_now()
            await self.session.commit()
            raise

    async def _execute_action(
        self,
        user: User,
        action: EnrollmentRuleAction,
        execution_id: int
    ) -> tuple[bool, Optional[str]]:
        """Execute single action for user."""
        try:
            if action.action_type == RuleActionType.ENROLL_COURSE:
                if action.course_id:
                    # Check if already enrolled
                    existing = await self.session.execute(
                        select(Enrollment).where(
                            Enrollment.user_id == user.id,
                            Enrollment.course_id == action.course_id
                        )
                    )
                    if existing.scalar_one_or_none():
                        return True, None  # Already enrolled

                    # Create enrollment
                    enrollment = Enrollment(
                        user_id=user.id,
                        course_id=action.course_id,
                        status="active",
                        enrolled_by="system"
                    )
                    self.session.add(enrollment)

                    # Log
                    log = EnrollmentRuleUserLog(
                        execution_id=execution_id,
                        user_id=user.id,
                        action_taken="enrolled",
                        target_id=action.course_id,
                        target_type="course"
                    )
                    self.session.add(log)
                    return True, None

            elif action.action_type == RuleActionType.SEND_NOTIFICATION:
                # Would integrate with notification service
                log = EnrollmentRuleUserLog(
                    execution_id=execution_id,
                    user_id=user.id,
                    action_taken="notified",
                    target_id=action.notification_template_id,
                    target_type="notification"
                )
                self.session.add(log)
                return True, None

            return False, "Unknown action type"

        except Exception as e:
            log = EnrollmentRuleUserLog(
                execution_id=execution_id,
                user_id=user.id,
                action_taken=action.action_type.value,
                success=False,
                error_message=str(e)
            )
            self.session.add(log)
            return False, str(e)

    # ============ Trigger Handlers ============

    async def on_user_created(self, user: User) -> List[EnrollmentRuleExecution]:
        """Handle new user creation - evaluate applicable rules."""
        matched_rules = await self.evaluate_user(user, RuleTriggerType.ON_USER_CREATE)
        executions = []

        for rule in matched_rules:
            execution = await self.execute_rule(
                rule.id,
                target_user_ids=[user.id]
            )
            executions.append(execution)

        return executions

    async def on_user_updated(self, user: User) -> List[EnrollmentRuleExecution]:
        """Handle user update - evaluate applicable rules."""
        matched_rules = await self.evaluate_user(user, RuleTriggerType.ON_USER_UPDATE)
        executions = []

        for rule in matched_rules:
            execution = await self.execute_rule(
                rule.id,
                target_user_ids=[user.id]
            )
            executions.append(execution)

        return executions

    async def on_course_completed(
        self,
        user: User,
        course_id: int
    ) -> List[EnrollmentRuleExecution]:
        """Handle course completion - evaluate applicable rules."""
        matched_rules = await self.evaluate_user(
            user,
            RuleTriggerType.ON_COURSE_COMPLETE
        )
        executions = []

        for rule in matched_rules:
            execution = await self.execute_rule(
                rule.id,
                target_user_ids=[user.id]
            )
            executions.append(execution)

        return executions

    # ============ Execution History ============

    async def get_executions(
        self,
        rule_id: Optional[int] = None,
        status: Optional[str] = None,
        skip: int = 0,
        limit: int = 50
    ) -> List[EnrollmentRuleExecution]:
        """Get rule executions history."""
        query = select(EnrollmentRuleExecution)

        if rule_id:
            query = query.where(EnrollmentRuleExecution.rule_id == rule_id)
        if status:
            query = query.where(EnrollmentRuleExecution.status == status)

        query = query.order_by(EnrollmentRuleExecution.started_at.desc())
        query = query.offset(skip).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_user_logs(
        self,
        execution_id: int,
        skip: int = 0,
        limit: int = 100
    ) -> List[EnrollmentRuleUserLog]:
        """Get user logs for execution."""
        result = await self.session.execute(
            select(EnrollmentRuleUserLog)
            .where(EnrollmentRuleUserLog.execution_id == execution_id)
            .order_by(EnrollmentRuleUserLog.id)
            .offset(skip)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_stats(self) -> Dict:
        """Get enrollment rules statistics."""
        # Total rules
        total = await self.session.execute(
            select(func.count(EnrollmentRule.id))
        )
        total_rules = total.scalar() or 0

        # Active rules
        active = await self.session.execute(
            select(func.count(EnrollmentRule.id))
            .where(EnrollmentRule.is_active == True)
        )
        active_rules = active.scalar() or 0

        # Executions today
        today = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
        today_exec = await self.session.execute(
            select(func.count(EnrollmentRuleExecution.id))
            .where(EnrollmentRuleExecution.started_at >= today)
        )
        executions_today = today_exec.scalar() or 0

        # Total enrollments from rules
        total_enrolled = await self.session.execute(
            select(func.sum(EnrollmentRuleExecution.users_enrolled))
        )
        total_enrolled_count = total_enrolled.scalar() or 0

        return {
            "total_rules": total_rules,
            "active_rules": active_rules,
            "executions_today": executions_today,
            "total_enrolled_by_rules": total_enrolled_count
        }
