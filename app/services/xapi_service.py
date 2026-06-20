"""
xAPI (Tin Can) service - Learning Record Store implementation.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
import json
import uuid
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.xapi import (
    XAPIStatement, XAPIState, XAPIActivityProfile, XAPIAgentProfile
)
from app.schemas.advanced_features import (
    XAPIStatementCreate, XAPIStateCreate
)


class XAPIService:
    """Service for xAPI/LRS operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def store_statement(
        self,
        data: XAPIStatementCreate
    ) -> XAPIStatement:
        """Store an xAPI statement."""
        statement_id = data.statement_id or str(uuid.uuid4())

        statement = XAPIStatement(
            statement_id=statement_id,
            actor_json=data.actor_json,
            verb_id=data.verb_id,
            verb_display_json=data.verb_display_json,
            object_type=data.object_type,
            object_id=data.object_id,
            object_definition_json=data.object_definition_json,
            result_json=data.result_json,
            context_json=data.context_json,
            timestamp=data.timestamp or utc_now(),
            stored=utc_now(),
            authority_json=data.authority_json,
            user_id=data.user_id,
            course_id=data.course_id,
            module_id=data.module_id,
            raw_statement_json=data.raw_statement_json
        )
        self.db.add(statement)
        await self.db.commit()
        await self.db.refresh(statement)
        return statement

    async def store_statements_batch(
        self,
        statements: List[XAPIStatementCreate]
    ) -> List[str]:
        """Store multiple xAPI statements."""
        statement_ids = []
        for data in statements:
            statement = await self.store_statement(data)
            statement_ids.append(statement.statement_id)
        return statement_ids

    async def get_statement(self, statement_id: str) -> Optional[XAPIStatement]:
        """Get statement by ID."""
        result = await self.db.execute(
            select(XAPIStatement).where(XAPIStatement.statement_id == statement_id)
        )
        return result.scalar_one_or_none()

    async def query_statements(
        self,
        agent: Optional[str] = None,
        verb: Optional[str] = None,
        activity: Optional[str] = None,
        registration: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        user_id: Optional[int] = None,
        course_id: Optional[int] = None,
        limit: int = 100,
        offset: int = 0,
        ascending: bool = False
    ) -> List[XAPIStatement]:
        """Query statements with filters."""
        query = select(XAPIStatement)

        conditions = []
        if agent:
            conditions.append(XAPIStatement.actor_json.contains(agent))
        if verb:
            conditions.append(XAPIStatement.verb_id == verb)
        if activity:
            conditions.append(XAPIStatement.object_id == activity)
        if since:
            conditions.append(XAPIStatement.stored >= since)
        if until:
            conditions.append(XAPIStatement.stored <= until)
        if user_id:
            conditions.append(XAPIStatement.user_id == user_id)
        if course_id:
            conditions.append(XAPIStatement.course_id == course_id)

        if conditions:
            query = query.where(and_(*conditions))

        if ascending:
            query = query.order_by(XAPIStatement.stored.asc())
        else:
            query = query.order_by(XAPIStatement.stored.desc())

        query = query.offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def void_statement(
        self,
        statement_id: str,
        voiding_actor_json: str
    ) -> Optional[XAPIStatement]:
        """Void an xAPI statement."""
        statement = await self.get_statement(statement_id)
        if not statement:
            return None

        statement.voided = True

        # Create voiding statement
        voiding_statement = XAPIStatement(
            statement_id=str(uuid.uuid4()),
            actor_json=voiding_actor_json,
            verb_id="http://adlnet.gov/expapi/verbs/voided",
            verb_display_json=json.dumps({"en": "voided"}),
            object_type="StatementRef",
            object_id=statement_id,
            stored=utc_now(),
            timestamp=utc_now()
        )
        self.db.add(voiding_statement)

        await self.db.commit()
        return statement

    # State API

    async def set_state(
        self,
        activity_id: str,
        agent_json: str,
        state_id: str,
        state_data: str,
        registration: Optional[str] = None
    ) -> XAPIState:
        """Set or update state document."""
        result = await self.db.execute(
            select(XAPIState).where(
                XAPIState.activity_id == activity_id,
                XAPIState.agent_json == agent_json,
                XAPIState.state_id == state_id
            )
        )
        state = result.scalar_one_or_none()

        if state:
            state.state_data = state_data
            state.updated_at = utc_now()
        else:
            state = XAPIState(
                activity_id=activity_id,
                agent_json=agent_json,
                state_id=state_id,
                registration=registration,
                state_data=state_data,
                created_at=utc_now(),
                updated_at=utc_now()
            )
            self.db.add(state)

        await self.db.commit()
        await self.db.refresh(state)
        return state

    async def get_state(
        self,
        activity_id: str,
        agent_json: str,
        state_id: str
    ) -> Optional[XAPIState]:
        """Get state document."""
        result = await self.db.execute(
            select(XAPIState).where(
                XAPIState.activity_id == activity_id,
                XAPIState.agent_json == agent_json,
                XAPIState.state_id == state_id
            )
        )
        return result.scalar_one_or_none()

    async def get_state_ids(
        self,
        activity_id: str,
        agent_json: str,
        since: Optional[datetime] = None
    ) -> List[str]:
        """Get state IDs for activity/agent."""
        query = select(XAPIState.state_id).where(
            XAPIState.activity_id == activity_id,
            XAPIState.agent_json == agent_json
        )
        if since:
            query = query.where(XAPIState.updated_at >= since)

        result = await self.db.execute(query)
        return [row[0] for row in result.fetchall()]

    async def delete_state(
        self,
        activity_id: str,
        agent_json: str,
        state_id: str
    ) -> bool:
        """Delete state document."""
        state = await self.get_state(activity_id, agent_json, state_id)
        if not state:
            return False

        await self.db.delete(state)
        await self.db.commit()
        return True

    async def delete_all_states(
        self,
        activity_id: str,
        agent_json: str
    ) -> int:
        """Delete all states for activity/agent."""
        result = await self.db.execute(
            select(XAPIState).where(
                XAPIState.activity_id == activity_id,
                XAPIState.agent_json == agent_json
            )
        )
        states = result.scalars().all()
        count = len(states)

        for state in states:
            await self.db.delete(state)

        await self.db.commit()
        return count

    # Activity Profile API

    async def set_activity_profile(
        self,
        activity_id: str,
        profile_id: str,
        profile_data: str
    ) -> XAPIActivityProfile:
        """Set or update activity profile."""
        result = await self.db.execute(
            select(XAPIActivityProfile).where(
                XAPIActivityProfile.activity_id == activity_id,
                XAPIActivityProfile.profile_id == profile_id
            )
        )
        profile = result.scalar_one_or_none()

        if profile:
            profile.profile_data = profile_data
            profile.updated_at = utc_now()
        else:
            profile = XAPIActivityProfile(
                activity_id=activity_id,
                profile_id=profile_id,
                profile_data=profile_data,
                created_at=utc_now(),
                updated_at=utc_now()
            )
            self.db.add(profile)

        await self.db.commit()
        await self.db.refresh(profile)
        return profile

    async def get_activity_profile(
        self,
        activity_id: str,
        profile_id: str
    ) -> Optional[XAPIActivityProfile]:
        """Get activity profile."""
        result = await self.db.execute(
            select(XAPIActivityProfile).where(
                XAPIActivityProfile.activity_id == activity_id,
                XAPIActivityProfile.profile_id == profile_id
            )
        )
        return result.scalar_one_or_none()

    async def get_activity_profile_ids(
        self,
        activity_id: str,
        since: Optional[datetime] = None
    ) -> List[str]:
        """Get profile IDs for activity."""
        query = select(XAPIActivityProfile.profile_id).where(
            XAPIActivityProfile.activity_id == activity_id
        )
        if since:
            query = query.where(XAPIActivityProfile.updated_at >= since)

        result = await self.db.execute(query)
        return [row[0] for row in result.fetchall()]

    async def delete_activity_profile(
        self,
        activity_id: str,
        profile_id: str
    ) -> bool:
        """Delete activity profile."""
        profile = await self.get_activity_profile(activity_id, profile_id)
        if not profile:
            return False

        await self.db.delete(profile)
        await self.db.commit()
        return True

    # Agent Profile API

    async def set_agent_profile(
        self,
        agent_json: str,
        profile_id: str,
        profile_data: str
    ) -> XAPIAgentProfile:
        """Set or update agent profile."""
        result = await self.db.execute(
            select(XAPIAgentProfile).where(
                XAPIAgentProfile.agent_json == agent_json,
                XAPIAgentProfile.profile_id == profile_id
            )
        )
        profile = result.scalar_one_or_none()

        if profile:
            profile.profile_data = profile_data
            profile.updated_at = utc_now()
        else:
            profile = XAPIAgentProfile(
                agent_json=agent_json,
                profile_id=profile_id,
                profile_data=profile_data,
                created_at=utc_now(),
                updated_at=utc_now()
            )
            self.db.add(profile)

        await self.db.commit()
        await self.db.refresh(profile)
        return profile

    async def get_agent_profile(
        self,
        agent_json: str,
        profile_id: str
    ) -> Optional[XAPIAgentProfile]:
        """Get agent profile."""
        result = await self.db.execute(
            select(XAPIAgentProfile).where(
                XAPIAgentProfile.agent_json == agent_json,
                XAPIAgentProfile.profile_id == profile_id
            )
        )
        return result.scalar_one_or_none()

    async def get_agent_profile_ids(
        self,
        agent_json: str,
        since: Optional[datetime] = None
    ) -> List[str]:
        """Get profile IDs for agent."""
        query = select(XAPIAgentProfile.profile_id).where(
            XAPIAgentProfile.agent_json == agent_json
        )
        if since:
            query = query.where(XAPIAgentProfile.updated_at >= since)

        result = await self.db.execute(query)
        return [row[0] for row in result.fetchall()]

    async def delete_agent_profile(
        self,
        agent_json: str,
        profile_id: str
    ) -> bool:
        """Delete agent profile."""
        profile = await self.get_agent_profile(agent_json, profile_id)
        if not profile:
            return False

        await self.db.delete(profile)
        await self.db.commit()
        return True

    # Analytics

    async def get_user_activity_summary(
        self,
        user_id: int,
        since: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """Get activity summary for user."""
        query = select(
            XAPIStatement.verb_id,
            func.count(XAPIStatement.id).label("count")
        ).where(XAPIStatement.user_id == user_id)

        if since:
            query = query.where(XAPIStatement.stored >= since)

        query = query.group_by(XAPIStatement.verb_id)
        result = await self.db.execute(query)

        verbs = {}
        for row in result.fetchall():
            verbs[row[0]] = row[1]

        return {
            "user_id": user_id,
            "verb_counts": verbs,
            "total_statements": sum(verbs.values())
        }

    async def get_course_activity_summary(
        self,
        course_id: int,
        since: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """Get activity summary for course."""
        query = select(
            XAPIStatement.verb_id,
            func.count(XAPIStatement.id).label("count")
        ).where(XAPIStatement.course_id == course_id)

        if since:
            query = query.where(XAPIStatement.stored >= since)

        query = query.group_by(XAPIStatement.verb_id)
        result = await self.db.execute(query)

        verbs = {}
        for row in result.fetchall():
            verbs[row[0]] = row[1]

        # Get unique users
        users_result = await self.db.execute(
            select(func.count(func.distinct(XAPIStatement.user_id)))
            .where(XAPIStatement.course_id == course_id)
        )
        unique_users = users_result.scalar() or 0

        return {
            "course_id": course_id,
            "verb_counts": verbs,
            "total_statements": sum(verbs.values()),
            "unique_users": unique_users
        }
