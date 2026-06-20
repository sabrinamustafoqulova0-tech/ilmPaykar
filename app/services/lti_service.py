"""
LTI 1.3 service - external tool integration.
"""

from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
import json
import secrets
import hashlib
from jose import jwt
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lti import (
    LTITool, LTIContext, LTILaunch, LTIGrade,
    LTIToolStatus
)
from app.schemas.advanced_features import (
    LTIToolCreate, LTIToolUpdate
)


class LTIService:
    """Service for LTI 1.3 operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_tool(
        self,
        data: LTIToolCreate,
        user_id: int
    ) -> LTITool:
        """Register an LTI tool."""
        # Generate client credentials
        client_id = secrets.token_hex(16)

        tool = LTITool(
            name=data.name,
            description=data.description,
            tool_url=data.tool_url,
            login_url=data.login_url,
            redirect_urls_json=json.dumps(data.redirect_urls) if data.redirect_urls else None,
            client_id=client_id,
            deployment_id=data.deployment_id or secrets.token_hex(8),
            public_keyset_url=data.public_keyset_url,
            public_key_pem=data.public_key_pem,
            icon_url=data.icon_url,
            custom_params_json=json.dumps(data.custom_params) if data.custom_params else None,
            deep_linking_enabled=data.deep_linking_enabled,
            assignment_grade_service=data.assignment_grade_service,
            names_role_service=data.names_role_service,
            status=LTIToolStatus.ACTIVE,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(tool)
        await self.db.commit()
        await self.db.refresh(tool)
        return tool

    async def get_tool(self, tool_id: int) -> Optional[LTITool]:
        """Get tool by ID."""
        result = await self.db.execute(
            select(LTITool).where(LTITool.id == tool_id)
        )
        return result.scalar_one_or_none()

    async def get_tool_by_client_id(self, client_id: str) -> Optional[LTITool]:
        """Get tool by client ID."""
        result = await self.db.execute(
            select(LTITool).where(LTITool.client_id == client_id)
        )
        return result.scalar_one_or_none()

    async def get_tools(
        self,
        status: Optional[LTIToolStatus] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[LTITool]:
        """Get registered tools."""
        query = select(LTITool)

        if status:
            query = query.where(LTITool.status == status)

        query = query.order_by(LTITool.created_at.desc()).offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def update_tool(
        self,
        tool_id: int,
        data: LTIToolUpdate
    ) -> Optional[LTITool]:
        """Update tool configuration."""
        tool = await self.get_tool(tool_id)
        if not tool:
            return None

        update_data = data.model_dump(exclude_unset=True)

        # Handle JSON fields
        if "redirect_urls" in update_data:
            update_data["redirect_urls_json"] = json.dumps(update_data.pop("redirect_urls"))
        if "custom_params" in update_data:
            update_data["custom_params_json"] = json.dumps(update_data.pop("custom_params"))

        for key, value in update_data.items():
            setattr(tool, key, value)
        tool.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(tool)
        return tool

    async def delete_tool(self, tool_id: int) -> bool:
        """Delete tool."""
        tool = await self.get_tool(tool_id)
        if not tool:
            return False

        await self.db.delete(tool)
        await self.db.commit()
        return True

    async def deactivate_tool(self, tool_id: int) -> Optional[LTITool]:
        """Deactivate tool."""
        tool = await self.get_tool(tool_id)
        if not tool:
            return None

        tool.status = LTIToolStatus.INACTIVE
        tool.updated_at = utc_now()
        await self.db.commit()
        await self.db.refresh(tool)
        return tool

    # LTI Context (Course linkage)

    async def create_context(
        self,
        tool_id: int,
        course_id: int,
        context_type: str = "CourseSection"
    ) -> LTIContext:
        """Create LTI context for course."""
        context_id = secrets.token_hex(16)

        context = LTIContext(
            tool_id=tool_id,
            course_id=course_id,
            context_id=context_id,
            context_type=context_type,
            created_at=utc_now()
        )
        self.db.add(context)
        await self.db.commit()
        await self.db.refresh(context)
        return context

    async def get_context(
        self,
        tool_id: int,
        course_id: int
    ) -> Optional[LTIContext]:
        """Get context for tool and course."""
        result = await self.db.execute(
            select(LTIContext).where(
                LTIContext.tool_id == tool_id,
                LTIContext.course_id == course_id
            )
        )
        return result.scalar_one_or_none()

    async def get_or_create_context(
        self,
        tool_id: int,
        course_id: int
    ) -> LTIContext:
        """Get or create context."""
        context = await self.get_context(tool_id, course_id)
        if not context:
            context = await self.create_context(tool_id, course_id)
        return context

    # LTI Launch

    async def create_launch(
        self,
        tool_id: int,
        user_id: int,
        course_id: Optional[int] = None,
        module_id: Optional[int] = None,
        launch_type: str = "resource",
        target_link_uri: Optional[str] = None,
        custom_params: Optional[dict] = None
    ) -> LTILaunch:
        """Create and record LTI launch."""
        tool = await self.get_tool(tool_id)
        if not tool:
            raise ValueError("Tool not found")

        launch_id = secrets.token_hex(16)
        nonce = secrets.token_hex(16)
        state = secrets.token_hex(32)

        launch = LTILaunch(
            tool_id=tool_id,
            user_id=user_id,
            course_id=course_id,
            module_id=module_id,
            launch_id=launch_id,
            launch_type=launch_type,
            target_link_uri=target_link_uri or tool.tool_url,
            nonce=nonce,
            state=state,
            custom_params_json=json.dumps(custom_params) if custom_params else None,
            launched_at=utc_now(),
            created_at=utc_now()
        )
        self.db.add(launch)
        await self.db.commit()
        await self.db.refresh(launch)
        return launch

    async def get_launch(self, launch_id: str) -> Optional[LTILaunch]:
        """Get launch by ID."""
        result = await self.db.execute(
            select(LTILaunch).where(LTILaunch.launch_id == launch_id)
        )
        return result.scalar_one_or_none()

    async def get_launch_by_state(self, state: str) -> Optional[LTILaunch]:
        """Get launch by state parameter."""
        result = await self.db.execute(
            select(LTILaunch).where(LTILaunch.state == state)
        )
        return result.scalar_one_or_none()

    async def complete_launch(self, launch_id: str) -> Optional[LTILaunch]:
        """Mark launch as completed."""
        launch = await self.get_launch(launch_id)
        if not launch:
            return None

        launch.completed_at = utc_now()
        await self.db.commit()
        await self.db.refresh(launch)
        return launch

    async def get_user_launches(
        self,
        user_id: int,
        tool_id: Optional[int] = None,
        limit: int = 50
    ) -> List[LTILaunch]:
        """Get launches for user."""
        query = select(LTILaunch).where(LTILaunch.user_id == user_id)

        if tool_id:
            query = query.where(LTILaunch.tool_id == tool_id)

        query = query.order_by(LTILaunch.launched_at.desc()).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    # LTI Grades (Assignment and Grade Services)

    async def submit_grade(
        self,
        launch_id: str,
        user_id: int,
        score_given: float,
        score_maximum: float,
        activity_progress: str = "Completed",
        grading_progress: str = "FullyGraded",
        comment: Optional[str] = None
    ) -> LTIGrade:
        """Submit grade from LTI tool."""
        launch = await self.get_launch(launch_id)
        if not launch:
            raise ValueError("Launch not found")

        grade = LTIGrade(
            launch_id=launch.id,
            user_id=user_id,
            score_given=score_given,
            score_maximum=score_maximum,
            activity_progress=activity_progress,
            grading_progress=grading_progress,
            comment=comment,
            submitted_at=utc_now(),
            created_at=utc_now()
        )
        self.db.add(grade)
        await self.db.commit()
        await self.db.refresh(grade)
        return grade

    async def get_grades(
        self,
        launch_id: Optional[str] = None,
        user_id: Optional[int] = None,
        limit: int = 50
    ) -> List[LTIGrade]:
        """Get grades."""
        query = select(LTIGrade)

        if launch_id:
            launch = await self.get_launch(launch_id)
            if launch:
                query = query.where(LTIGrade.launch_id == launch.id)
        if user_id:
            query = query.where(LTIGrade.user_id == user_id)

        query = query.order_by(LTIGrade.submitted_at.desc()).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def sync_grade_to_gradebook(
        self,
        grade_id: int
    ) -> Optional[LTIGrade]:
        """Sync grade to platform gradebook."""
        result = await self.db.execute(
            select(LTIGrade).where(LTIGrade.id == grade_id)
        )
        grade = result.scalar_one_or_none()
        if not grade:
            return None

        # TODO: Implement actual gradebook sync
        grade.synced_at = utc_now()
        await self.db.commit()
        await self.db.refresh(grade)
        return grade

    # JWT Token Generation for LTI 1.3

    def generate_id_token(
        self,
        tool: LTITool,
        launch: LTILaunch,
        user_data: dict,
        context_data: Optional[dict] = None,
        private_key: str = ""
    ) -> str:
        """Generate LTI 1.3 ID token."""
        now = utc_now()
        exp = now + timedelta(hours=1)

        claims = {
            "iss": "https://ilm.paykar.tj",  # Platform issuer
            "sub": str(launch.user_id),
            "aud": tool.client_id,
            "exp": int(exp.timestamp()),
            "iat": int(now.timestamp()),
            "nonce": launch.nonce,
            "https://purl.imsglobal.org/spec/lti/claim/message_type": "LtiResourceLinkRequest",
            "https://purl.imsglobal.org/spec/lti/claim/version": "1.3.0",
            "https://purl.imsglobal.org/spec/lti/claim/deployment_id": tool.deployment_id,
            "https://purl.imsglobal.org/spec/lti/claim/target_link_uri": launch.target_link_uri,
            "https://purl.imsglobal.org/spec/lti/claim/resource_link": {
                "id": launch.launch_id,
                "title": "Resource"
            }
        }

        # Add user claims
        if user_data:
            claims.update({
                "name": user_data.get("name", ""),
                "given_name": user_data.get("given_name", ""),
                "family_name": user_data.get("family_name", ""),
                "email": user_data.get("email", ""),
                "https://purl.imsglobal.org/spec/lti/claim/roles": user_data.get("roles", [])
            })

        # Add context claims
        if context_data:
            claims["https://purl.imsglobal.org/spec/lti/claim/context"] = {
                "id": context_data.get("id", ""),
                "type": context_data.get("type", ["CourseSection"]),
                "label": context_data.get("label", ""),
                "title": context_data.get("title", "")
            }

        # Add custom params
        if launch.custom_params_json:
            custom = json.loads(launch.custom_params_json)
            claims["https://purl.imsglobal.org/spec/lti/claim/custom"] = custom

        # TODO: Sign with private key
        # For now, return unsigned for development
        if private_key:
            return jwt.encode(claims, private_key, algorithm="RS256")
        else:
            return json.dumps(claims)

    # Statistics

    async def get_tool_stats(
        self,
        tool_id: int
    ) -> Dict[str, Any]:
        """Get tool usage statistics."""
        # Total launches
        total_result = await self.db.execute(
            select(func.count(LTILaunch.id)).where(LTILaunch.tool_id == tool_id)
        )
        total_launches = total_result.scalar() or 0

        # Unique users
        users_result = await self.db.execute(
            select(func.count(func.distinct(LTILaunch.user_id)))
            .where(LTILaunch.tool_id == tool_id)
        )
        unique_users = users_result.scalar() or 0

        # Unique courses
        courses_result = await self.db.execute(
            select(func.count(func.distinct(LTILaunch.course_id)))
            .where(
                LTILaunch.tool_id == tool_id,
                LTILaunch.course_id.isnot(None)
            )
        )
        unique_courses = courses_result.scalar() or 0

        # Recent launches (last 30 days)
        recent_result = await self.db.execute(
            select(func.count(LTILaunch.id))
            .where(
                LTILaunch.tool_id == tool_id,
                LTILaunch.launched_at >= utc_now() - timedelta(days=30)
            )
        )
        recent_launches = recent_result.scalar() or 0

        return {
            "tool_id": tool_id,
            "total_launches": total_launches,
            "unique_users": unique_users,
            "unique_courses": unique_courses,
            "launches_last_30_days": recent_launches
        }
