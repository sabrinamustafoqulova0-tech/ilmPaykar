"""
Course Templates service - templates, backup, restore, duplicate.
"""

from datetime import datetime
from typing import Optional, List
import json
import uuid
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities import (
    get_legacy_module_type_for_activity,
    normalize_activity_key,
)
from app.models.course_templates import (
    CourseTemplate, CourseBackup, CourseRestore,
    BackupStatus, BackupType, RestoreStatus
)
from app.models.course import Course, CourseModule, CourseStatus, ModuleType
from app.schemas.advanced_features import (
    CourseTemplateCreate, CourseTemplateUpdate,
    CourseBackupCreate, CourseRestoreCreate, CourseDuplicateRequest
)


class CourseTemplateService:
    """Service for course template operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_template(
        self,
        data: CourseTemplateCreate,
        user_id: int
    ) -> CourseTemplate:
        """Create a course template."""
        template_data = None

        if data.source_course_id:
            # Extract course structure
            template_data = await self._extract_course_structure(
                data.source_course_id,
                data.include_content,
                data.include_activities,
                data.include_quizzes
            )

        template = CourseTemplate(
            source_course_id=data.source_course_id,
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            category=data.category,
            template_data_json=json.dumps(template_data) if template_data else None,
            include_content=data.include_content,
            include_activities=data.include_activities,
            include_quizzes=data.include_quizzes,
            is_public=data.is_public,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(template)
        await self.db.commit()
        await self.db.refresh(template)
        return template

    async def _extract_course_structure(
        self,
        course_id: int,
        include_content: bool,
        include_activities: bool,
        include_quizzes: bool
    ) -> dict:
        """Extract course structure for template."""
        result = await self.db.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()
        if not course:
            return {}

        # Get modules
        result = await self.db.execute(
            select(CourseModule)
            .where(CourseModule.course_id == course_id)
            .order_by(CourseModule.sort_order)
        )
        modules = result.scalars().all()

        structure = {
            "course": {
                "title_ru": course.title_ru,
                "title_tj": course.title_tj,
                "description_ru": course.description_ru,
                "description_tj": course.description_tj,
                "course_type": course.course_type,
                "estimated_minutes": course.estimated_minutes,
                "completion_threshold": course.completion_threshold,
                "certificate_enabled": course.certificate_enabled
            },
            "modules": []
        }

        for module in modules:
            activity_key = (
                normalize_activity_key(
                    getattr(module, "activity_key", None),
                    module.module_type,
                )
                or ModuleType.TEXT.value
            )
            module_data = {
                "title_ru": module.title_ru,
                "title_tj": module.title_tj,
                "description_ru": module.description_ru,
                "description_tj": module.description_tj,
                "activity_key": activity_key,
                "module_type": module.module_type,
                "config_version": module.config_version,
                "sort_order": module.sort_order,
                "estimated_minutes": module.estimated_minutes,
                "is_required": module.is_required,
                "completion_type": module.completion_type,
                "pass_score": module.pass_score,
                "min_watch_percent": module.min_watch_percent,
            }

            if include_content and module.content_id:
                module_data["content_id"] = module.content_id

            if module.config_json:
                module_data["config_json"] = module.config_json

            structure["modules"].append(module_data)

        return structure

    async def get_template(self, template_id: int) -> Optional[CourseTemplate]:
        """Get template by ID."""
        result = await self.db.execute(
            select(CourseTemplate).where(CourseTemplate.id == template_id)
        )
        return result.scalar_one_or_none()

    async def get_templates(
        self,
        category: Optional[str] = None,
        is_public: Optional[bool] = None,
        user_id: Optional[int] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[CourseTemplate]:
        """Get templates with filtering."""
        query = select(CourseTemplate)

        conditions = []
        if category:
            conditions.append(CourseTemplate.category == category)
        if is_public is not None:
            conditions.append(CourseTemplate.is_public == is_public)
        if user_id:
            conditions.append(CourseTemplate.created_by == user_id)

        if conditions:
            query = query.where(*conditions)

        query = query.order_by(CourseTemplate.usage_count.desc()).offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def update_template(
        self,
        template_id: int,
        data: CourseTemplateUpdate
    ) -> Optional[CourseTemplate]:
        """Update template."""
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
        """Delete template."""
        template = await self.get_template(template_id)
        if not template:
            return False

        await self.db.delete(template)
        await self.db.commit()
        return True

    async def create_course_from_template(
        self,
        template_id: int,
        title_ru: str,
        title_tj: str,
        user_id: int
    ) -> Optional[Course]:
        """Create a new course from template."""
        template = await self.get_template(template_id)
        if not template or not template.template_data_json:
            return None

        structure = json.loads(template.template_data_json)
        course_data = structure.get("course", {})

        # Create course
        course = Course(
            title_ru=title_ru,
            title_tj=title_tj,
            description_ru=course_data.get("description_ru"),
            description_tj=course_data.get("description_tj"),
            course_type=course_data.get("course_type", "standard"),
            estimated_minutes=course_data.get("estimated_minutes", 0),
            completion_threshold=course_data.get("completion_threshold", 100),
            certificate_enabled=course_data.get("certificate_enabled", False),
            status=CourseStatus.DRAFT,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(course)
        await self.db.commit()
        await self.db.refresh(course)

        # Create modules
        for module_data in structure.get("modules", []):
            activity_key = (
                normalize_activity_key(
                    module_data.get("activity_key"),
                    module_data.get("module_type"),
                )
                or ModuleType.TEXT.value
            )
            module = CourseModule(
                course_id=course.id,
                title_ru=module_data.get("title_ru"),
                title_tj=module_data.get("title_tj"),
                description_ru=module_data.get("description_ru"),
                description_tj=module_data.get("description_tj"),
                activity_key=activity_key,
                module_type=(
                    get_legacy_module_type_for_activity(activity_key)
                    or ModuleType.TEXT
                ),
                config_version=module_data.get("config_version", 1),
                sort_order=module_data.get("sort_order", 0),
                estimated_minutes=module_data.get("estimated_minutes", 0),
                is_required=module_data.get("is_required", True),
                completion_type=module_data.get("completion_type", "auto"),
                pass_score=module_data.get("pass_score"),
                min_watch_percent=module_data.get("min_watch_percent"),
                content_id=module_data.get("content_id") if template.include_content else None,
                config_json=module_data.get("config_json"),
                created_at=utc_now(),
                updated_at=utc_now()
            )
            self.db.add(module)

        # Update usage count
        template.usage_count += 1
        await self.db.commit()

        return course

    async def duplicate_course(
        self,
        data: CourseDuplicateRequest,
        user_id: int
    ) -> Optional[Course]:
        """Duplicate an existing course."""
        # Get source course
        result = await self.db.execute(
            select(Course).where(Course.id == data.course_id)
        )
        source_course = result.scalar_one_or_none()
        if not source_course:
            return None

        # Create new course
        new_course = Course(
            title_ru=data.new_title_ru,
            title_tj=data.new_title_tj,
            description_ru=source_course.description_ru,
            description_tj=source_course.description_tj,
            short_description_ru=source_course.short_description_ru,
            short_description_tj=source_course.short_description_tj,
            cover_url=source_course.cover_url,
            course_type=source_course.course_type,
            estimated_minutes=source_course.estimated_minutes,
            completion_threshold=source_course.completion_threshold,
            certificate_enabled=source_course.certificate_enabled,
            category_id=source_course.category_id,
            tags=source_course.tags,
            status=CourseStatus.DRAFT,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(new_course)
        await self.db.commit()
        await self.db.refresh(new_course)

        # Copy modules
        result = await self.db.execute(
            select(CourseModule)
            .where(CourseModule.course_id == data.course_id)
            .order_by(CourseModule.sort_order)
        )
        modules = result.scalars().all()

        for module in modules:
            activity_key = (
                normalize_activity_key(
                    getattr(module, "activity_key", None),
                    module.module_type,
                )
                or ModuleType.TEXT.value
            )
            new_module = CourseModule(
                course_id=new_course.id,
                title_ru=module.title_ru,
                title_tj=module.title_tj,
                description_ru=module.description_ru,
                description_tj=module.description_tj,
                activity_key=activity_key,
                module_type=module.module_type,
                config_version=module.config_version,
                sort_order=module.sort_order,
                estimated_minutes=module.estimated_minutes,
                content_id=module.content_id,
                config_json=module.config_json,
                is_required=module.is_required,
                completion_type=module.completion_type,
                pass_score=module.pass_score,
                min_watch_percent=module.min_watch_percent,
                created_at=utc_now(),
                updated_at=utc_now()
            )
            self.db.add(new_module)

        await self.db.commit()
        return new_course

    async def create_backup(
        self,
        data: CourseBackupCreate,
        user_id: int
    ) -> CourseBackup:
        """Create a course backup."""
        filename = f"backup_{data.course_id}_{utc_now().strftime('%Y%m%d_%H%M%S')}.zip"
        storage_key = f"backups/{data.course_id}/{filename}"

        backup = CourseBackup(
            course_id=data.course_id,
            filename=filename,
            storage_key=storage_key,
            backup_type=data.backup_type,
            include_user_data=data.include_user_data,
            include_files=data.include_files,
            status=BackupStatus.PENDING,
            created_by=user_id,
            created_at=utc_now()
        )
        self.db.add(backup)
        await self.db.commit()
        await self.db.refresh(backup)

        # TODO: Trigger async backup job

        return backup

    async def get_backup(self, backup_id: int) -> Optional[CourseBackup]:
        """Get backup by ID."""
        result = await self.db.execute(
            select(CourseBackup).where(CourseBackup.id == backup_id)
        )
        return result.scalar_one_or_none()

    async def get_backups(
        self,
        course_id: int,
        limit: int = 20
    ) -> List[CourseBackup]:
        """Get backups for a course."""
        result = await self.db.execute(
            select(CourseBackup)
            .where(CourseBackup.course_id == course_id)
            .order_by(CourseBackup.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def create_restore(
        self,
        data: CourseRestoreCreate,
        user_id: int
    ) -> CourseRestore:
        """Create a course restore operation."""
        restore = CourseRestore(
            backup_id=data.backup_id,
            new_course_title_ru=data.new_course_title_ru,
            new_course_title_tj=data.new_course_title_tj,
            restore_options_json=data.restore_options_json,
            status=RestoreStatus.PENDING,
            created_by=user_id,
            created_at=utc_now()
        )
        self.db.add(restore)
        await self.db.commit()
        await self.db.refresh(restore)

        # TODO: Trigger async restore job

        return restore

    async def get_restore(self, restore_id: int) -> Optional[CourseRestore]:
        """Get restore operation by ID."""
        result = await self.db.execute(
            select(CourseRestore).where(CourseRestore.id == restore_id)
        )
        return result.scalar_one_or_none()
