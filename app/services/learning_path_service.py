"""
Learning Path Service - paths and enrollment management.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Tuple

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import select, func

from app.activities import (
    ModuleGradeHandler,
    RuntimeCompletionHandler,
    get_activity_definition,
    normalize_activity_key,
)
from app.utils.datetime_utils import utc_now
from app.models.learning_path import (
    LearningPath,
    LearningPathItem,
    LearningPathStatus,
    Enrollment,
    EnrollmentStatus,
    CourseProgress,
    ModuleProgress,
    ProgressStatus,
    AssignmentRule,
)
from app.models.course import Course, CourseModule
from app.models.user import User
from app.models.role import Role
from app.models.audit_log import AuditLog, AuditActionType
from app.models.notifications import (
    NotificationChannel,
    NotificationPriority,
    NotificationType,
)
from app.models.certificate import Certificate
from app.services.sms_service import sms_service

logger = logging.getLogger(__name__)


class LearningPathService:
    """Service for learning path management."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # Learning Path CRUD

    async def create_path(
        self,
        title_ru: str,
        title_tj: str,
        created_by: int,
        items: List[dict] = None,
        **kwargs,
    ) -> LearningPath:
        """Create a new learning path."""
        path = LearningPath(
            title_ru=title_ru,
            title_tj=title_tj,
            created_by=created_by,
            status=LearningPathStatus.DRAFT,
            **kwargs,
        )

        self.session.add(path)
        await self.session.flush()

        # Add items
        if items:
            for i, item_data in enumerate(items):
                item = LearningPathItem(
                    learning_path_id=path.id,
                    course_id=item_data["course_id"],
                    sort_order=i,
                    is_required=item_data.get("is_required", True),
                    unlock_after_days=item_data.get("unlock_after_days", 0),
                    deadline_days=item_data.get("deadline_days"),
                )
                self.session.add(item)

        await self.session.commit()
        await self.session.refresh(path)

        return path

    async def get_path(self, path_id: int) -> Optional[LearningPath]:
        """Get learning path by ID."""
        result = await self.session.execute(
            select(LearningPath).where(LearningPath.id == path_id)
        )
        return result.scalar_one_or_none()

    async def get_path_with_items(self, path_id: int) -> Optional[LearningPath]:
        """Get learning path with items eagerly loaded."""
        result = await self.session.execute(
            select(LearningPath)
            .where(LearningPath.id == path_id)
            .options(selectinload(LearningPath.items))
        )
        return result.scalar_one_or_none()

    async def list_paths(
        self,
        status: Optional[LearningPathStatus] = None,
        role_id: Optional[int] = None,
        search: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[LearningPath], int, dict]:
        """List learning paths with filters."""
        query = select(LearningPath)

        if status:
            query = query.where(LearningPath.status == status)
        if role_id:
            query = query.where(LearningPath.target_role_id == role_id)
        if search:
            query = query.where(
                LearningPath.title_ru.ilike(f"%{search}%")
                | LearningPath.title_tj.ilike(f"%{search}%")
            )

        # Count total
        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        # Get page
        query = query.order_by(LearningPath.created_at.desc())
        query = query.offset(offset).limit(limit)
        result = await self.session.execute(query)
        paths = list(result.scalars().all())

        # Load course counts
        course_counts: dict[int, int] = {}
        if paths:
            path_ids = [p.id for p in paths]
            counts_result = await self.session.execute(
                select(LearningPathItem.learning_path_id, func.count().label("cnt"))
                .where(LearningPathItem.learning_path_id.in_(path_ids))
                .group_by(LearningPathItem.learning_path_id)
            )
            for row in counts_result.all():
                course_counts[row[0]] = row[1]

        return paths, total, course_counts

    async def update_path(self, path_id: int, **kwargs) -> Optional[LearningPath]:
        """Update learning path."""
        path = await self.get_path(path_id)
        if not path:
            return None

        for field, value in kwargs.items():
            if value is not None:
                setattr(path, field, value)

        path.updated_at = utc_now()

        self.session.add(path)
        await self.session.commit()
        await self.session.refresh(path)

        return path

    async def publish_path(self, path_id: int, published_by: int) -> Tuple[bool, str]:
        """Publish a learning path."""
        path = await self.get_path_with_items(path_id)
        if not path:
            return False, "Траектория не найдена"

        if not path.items:
            return False, "Добавьте хотя бы один курс"

        # Check all courses are published
        for item in path.items:
            course_result = await self.session.execute(
                select(Course).where(Course.id == item.course_id)
            )
            course = course_result.scalar_one_or_none()
            if not course or str(course.status) != "published":
                return (
                    False,
                    f"Курс {course.title_ru if course else item.course_id} не опубликован",
                )

        path.status = LearningPathStatus.PUBLISHED
        path.published_at = utc_now()
        path.published_by = published_by

        self.session.add(path)
        await self.session.commit()

        return True, "Траектория опубликована"

    async def update_path_items(self, path_id: int, items: List[dict]) -> bool:
        """Update learning path items."""
        # Delete existing items
        existing = await self.session.execute(
            select(LearningPathItem).where(LearningPathItem.learning_path_id == path_id)
        )
        for item in existing.scalars().all():
            await self.session.delete(item)

        # Add new items
        for i, item_data in enumerate(items):
            item = LearningPathItem(
                learning_path_id=path_id,
                course_id=item_data["course_id"],
                sort_order=i,
                is_required=item_data.get("is_required", True),
                unlock_after_days=item_data.get("unlock_after_days", 0),
                deadline_days=item_data.get("deadline_days"),
            )
            self.session.add(item)

        await self.session.commit()
        return True


class EnrollmentService:
    """Service for enrollment management."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def enroll_user(
        self,
        user_id: int,
        learning_path_id: int,
        deadline_at: Optional[datetime] = None,
        assigned_by: Optional[int] = None,
        assignment_type: str = "manual",
        send_notification: bool = True,
    ) -> Tuple[Enrollment, bool]:
        """
        Enroll user in learning path.

        Returns:
            Tuple of (enrollment, is_new)
        """
        # Check existing enrollment
        result = await self.session.execute(
            select(Enrollment).where(
                Enrollment.user_id == user_id,
                Enrollment.learning_path_id == learning_path_id,
                Enrollment.status != EnrollmentStatus.CANCELLED,
            )
        )
        existing = result.scalar_one_or_none()
        if existing:
            return existing, False

        # Get path info
        path_result = await self.session.execute(
            select(LearningPath).where(LearningPath.id == learning_path_id)
        )
        path = path_result.scalar_one_or_none()
        if not path:
            raise ValueError("Learning path not found")

        # Count courses
        count_result = await self.session.execute(
            select(func.count())
            .select_from(LearningPathItem)
            .where(LearningPathItem.learning_path_id == learning_path_id)
        )
        total_courses = count_result.scalar() or 0

        enrollment = Enrollment(
            user_id=user_id,
            learning_path_id=learning_path_id,
            status=EnrollmentStatus.ASSIGNED,
            total_courses=total_courses,
            deadline_at=deadline_at,
            assigned_by=assigned_by,
            assignment_type=assignment_type,
        )

        self.session.add(enrollment)
        await self.session.commit()
        await self.session.refresh(enrollment)

        enrollment = await self.update_enrollment_progress(enrollment.id)

        # Send notification
        if send_notification:
            await self._send_enrollment_notification(enrollment, path)

        return enrollment, True

    async def bulk_enroll(
        self,
        learning_path_id: int,
        user_ids: List[int] = None,
        role_id: int = None,
        store_id: int = None,
        deadline_at: Optional[datetime] = None,
        deadline_days: Optional[int] = None,
        assigned_by: Optional[int] = None,
        send_notification: bool = True,
    ) -> Tuple[int, int]:
        """
        Bulk enroll users.

        Returns:
            Tuple of (enrolled_count, skipped_count)
        """
        # Build user list
        if not user_ids:
            query = select(User.id).where(User.is_active == True)
            if role_id:
                query = query.where(User.role_id == role_id)
            if store_id:
                query = query.where(User.store_id == store_id)

            result = await self.session.execute(query)
            user_ids = [row[0] for row in result.all()]

        # Calculate deadline
        if deadline_days and not deadline_at:
            deadline_at = utc_now() + timedelta(days=deadline_days)

        enrolled = 0
        skipped = 0

        for user_id in user_ids:
            try:
                _, is_new = await self.enroll_user(
                    user_id=user_id,
                    learning_path_id=learning_path_id,
                    deadline_at=deadline_at,
                    assigned_by=assigned_by,
                    assignment_type="bulk",
                    send_notification=send_notification,
                )
                if is_new:
                    enrolled += 1
                else:
                    skipped += 1
            except Exception as e:
                logger.error(f"Failed to enroll user {user_id}: {e}")
                skipped += 1

        return enrolled, skipped

    async def get_enrollment(self, enrollment_id: int) -> Optional[Enrollment]:
        """Get enrollment by ID."""
        result = await self.session.execute(
            select(Enrollment).where(Enrollment.id == enrollment_id)
        )
        return result.scalar_one_or_none()

    async def get_user_enrollments(
        self, user_id: int, status: Optional[EnrollmentStatus] = None
    ) -> List[Enrollment]:
        """Get user's enrollments."""
        query = select(Enrollment).where(Enrollment.user_id == user_id)

        if status:
            query = query.where(Enrollment.status == status)
        else:
            query = query.where(Enrollment.status != EnrollmentStatus.CANCELLED)

        query = query.order_by(Enrollment.assigned_at.desc())
        result = await self.session.execute(query)

        return list(result.scalars().all())

    async def list_enrollments(
        self,
        learning_path_id: Optional[int] = None,
        user_id: Optional[int] = None,
        status: Optional[EnrollmentStatus] = None,
        store_id: Optional[int] = None,
        overdue_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[Enrollment], int]:
        """List enrollments with filters."""
        query = select(Enrollment)

        if learning_path_id:
            query = query.where(Enrollment.learning_path_id == learning_path_id)
        if user_id:
            query = query.where(Enrollment.user_id == user_id)
        if status:
            query = query.where(Enrollment.status == status)
        if overdue_only:
            query = query.where(
                Enrollment.deadline_at < utc_now(),
                Enrollment.status.in_(
                    [EnrollmentStatus.ASSIGNED, EnrollmentStatus.IN_PROGRESS]
                ),
            )
        if store_id:
            # Join with users
            query = query.join(User).where(User.store_id == store_id)

        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        query = query.order_by(Enrollment.assigned_at.desc())
        query = query.offset(offset).limit(limit)
        result = await self.session.execute(query)

        return list(result.scalars().all()), total

    async def cancel_enrollment(self, enrollment_id: int, cancelled_by: int) -> bool:
        """Cancel an enrollment."""
        enrollment = await self.get_enrollment(enrollment_id)
        if not enrollment:
            return False

        enrollment.status = EnrollmentStatus.CANCELLED
        enrollment.updated_at = utc_now()

        self.session.add(enrollment)
        await self.session.commit()

        return True

    async def extend_deadline(
        self, enrollment_id: int, extend_days: int, extended_by: int
    ) -> bool:
        """Extend enrollment deadline by specified days."""
        enrollment = await self.get_enrollment(enrollment_id)
        if not enrollment:
            return False

        if enrollment.status == EnrollmentStatus.CANCELLED:
            return False

        # Extend from current deadline or from now if no deadline
        from datetime import timedelta

        if enrollment.deadline_at:
            enrollment.deadline_at = enrollment.deadline_at + timedelta(
                days=extend_days
            )
        else:
            enrollment.deadline_at = utc_now() + timedelta(days=extend_days)

        enrollment.updated_at = utc_now()

        self.session.add(enrollment)
        await self.session.commit()

        return True

    async def update_enrollment_progress(self, enrollment_id: int) -> Enrollment:
        """Recalculate enrollment progress based on course progress."""
        enrollment = await self.get_enrollment(enrollment_id)
        if not enrollment:
            raise ValueError("Enrollment not found")

        items_result = await self.session.execute(
            select(LearningPathItem.course_id)
            .where(LearningPathItem.learning_path_id == enrollment.learning_path_id)
            .order_by(LearningPathItem.sort_order)
        )
        course_ids = [row[0] for row in items_result.all()]
        enrollment.total_courses = len(course_ids)

        completed = 0
        if course_ids:
            progress_result = await self.session.execute(
                select(CourseProgress.course_id, CourseProgress.status).where(
                    CourseProgress.user_id == enrollment.user_id,
                    CourseProgress.course_id.in_(list(set(course_ids))),
                )
            )
            completed_course_ids = {
                course_id
                for course_id, progress_status in progress_result.all()
                if progress_status == ProgressStatus.COMPLETED
            }
            completed = sum(1 for course_id in course_ids if course_id in completed_course_ids)

        enrollment.completed_courses = completed
        if enrollment.total_courses > 0:
            enrollment.progress_percent = int(
                (completed / enrollment.total_courses) * 100
            )
        else:
            enrollment.progress_percent = 0

        # Update status
        status_val = (
            enrollment.status.value
            if isinstance(enrollment.status, EnrollmentStatus)
            else enrollment.status
        )

        if completed > 0 and status_val == EnrollmentStatus.ASSIGNED.value:
            enrollment.status = EnrollmentStatus.IN_PROGRESS
            enrollment.started_at = utc_now()

        if completed >= enrollment.total_courses and enrollment.total_courses > 0:
            enrollment.status = EnrollmentStatus.COMPLETED
            enrollment.completed_at = utc_now()
        elif (
            status_val == EnrollmentStatus.COMPLETED.value
            and completed < enrollment.total_courses
        ):
            # Revert from COMPLETED if courses were un-completed (e.g. new module added)
            enrollment.status = EnrollmentStatus.IN_PROGRESS
            enrollment.completed_at = None

        # Check overdue
        status_val = (
            enrollment.status.value
            if isinstance(enrollment.status, EnrollmentStatus)
            else enrollment.status
        )
        if (
            enrollment.deadline_at
            and enrollment.deadline_at < utc_now()
            and status_val
            in [EnrollmentStatus.ASSIGNED.value, EnrollmentStatus.IN_PROGRESS.value]
        ):
            enrollment.status = EnrollmentStatus.OVERDUE

        enrollment.updated_at = utc_now()

        self.session.add(enrollment)
        await self.session.commit()
        await self.session.refresh(enrollment)

        return enrollment

    async def update_related_enrollments_for_course(
        self, user_id: int, course_id: int
    ) -> None:
        """Refresh all active enrollments containing the completed course."""
        result = await self.session.execute(
            select(Enrollment.id)
            .join(
                LearningPathItem,
                LearningPathItem.learning_path_id == Enrollment.learning_path_id,
            )
            .where(
                Enrollment.user_id == user_id,
                Enrollment.status != EnrollmentStatus.CANCELLED,
                LearningPathItem.course_id == course_id,
            )
        )
        enrollment_ids = list(dict.fromkeys(row[0] for row in result.all()))
        for enrollment_id in enrollment_ids:
            await self.update_enrollment_progress(enrollment_id)

    async def get_next_course(
        self, user_id: int, learning_path_id: int
    ) -> Optional[dict]:
        """
        Get the next incomplete course in a learning path for a user.

        Returns:
            Dict with course_id and title, or None if all completed
        """
        # Get learning path items ordered by sort_order
        items_result = await self.session.execute(
            select(LearningPathItem)
            .where(LearningPathItem.learning_path_id == learning_path_id)
            .order_by(LearningPathItem.sort_order)
        )
        items = list(items_result.scalars().all())

        if not items:
            return None

        # Check progress for each course
        for item in items:
            progress_result = await self.session.execute(
                select(CourseProgress).where(
                    CourseProgress.user_id == user_id,
                    CourseProgress.course_id == item.course_id,
                )
            )
            progress = progress_result.scalar_one_or_none()

            # If no progress or not completed, this is the next course
            if not progress or progress.status != ProgressStatus.COMPLETED:
                # Get course title
                course_result = await self.session.execute(
                    select(Course).where(Course.id == item.course_id)
                )
                course = course_result.scalar_one_or_none()

                return {
                    "course_id": item.course_id,
                    "title": course.title_ru if course else None,
                }

        return None

    async def _send_enrollment_notification(
        self, enrollment: Enrollment, path: LearningPath
    ):
        """Send enrollment notification via SMS."""
        try:
            user_result = await self.session.execute(
                select(User).where(User.id == enrollment.user_id)
            )
            user = user_result.scalar_one_or_none()
            if not user:
                return

            deadline_str = ""
            if enrollment.deadline_at:
                deadline_str = f" до {enrollment.deadline_at.strftime('%d.%m.%Y')}"

            message = f"Вам назначена траектория обучения '{path.title_ru}'{deadline_str}. Paykar ILM"
            await sms_service.send_sms(user.phone, message, "Enrollment")

        except Exception as e:
            logger.error(f"Failed to send enrollment notification: {e}")


class ProgressService:
    """Service for progress tracking."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def _get_course_completion_basis(
        self, course_id: int
    ) -> tuple[int, int, bool]:
        """Get threshold and module basis for course completion.

        Completion is based on active required modules. If a course has no
        required modules, all active modules are used as a fallback.
        """
        course_result = await self.session.execute(
            select(Course.completion_threshold).where(Course.id == course_id)
        )
        completion_threshold = course_result.scalar_one_or_none()
        if completion_threshold is None:
            completion_threshold = 100
        completion_threshold = max(0, min(100, int(completion_threshold)))

        required_total_result = await self.session.execute(
            select(func.count())
            .select_from(CourseModule)
            .where(
                CourseModule.course_id == course_id,
                CourseModule.is_active == True,
                CourseModule.is_required == True,
            )
        )
        required_total = required_total_result.scalar() or 0
        if required_total > 0:
            return completion_threshold, required_total, True

        active_total_result = await self.session.execute(
            select(func.count())
            .select_from(CourseModule)
            .where(
                CourseModule.course_id == course_id,
                CourseModule.is_active == True,
            )
        )
        active_total = active_total_result.scalar() or 0
        return completion_threshold, active_total, False

    async def sync_course_progress(
        self, course_progress_id: int
    ) -> Optional[CourseProgress]:
        """Recalculate and return a fresh course progress record."""
        await self._update_course_progress(course_progress_id)
        result = await self.session.execute(
            select(CourseProgress).where(CourseProgress.id == course_progress_id)
        )
        return result.scalar_one_or_none()

    async def get_or_create_course_progress(
        self, user_id: int, course_id: int, enrollment_id: Optional[int] = None
    ) -> CourseProgress:
        """Get or create course progress record."""
        result = await self.session.execute(
            select(CourseProgress).where(
                CourseProgress.user_id == user_id, CourseProgress.course_id == course_id
            )
        )
        progress = result.scalar_one_or_none()

        if not progress:
            _, total_modules, _ = await self._get_course_completion_basis(course_id)

            progress = CourseProgress(
                user_id=user_id,
                course_id=course_id,
                enrollment_id=enrollment_id,
                total_modules=total_modules,
                status=ProgressStatus.NOT_STARTED,
            )
            self.session.add(progress)
            await self.session.commit()
            await self.session.refresh(progress)
        elif enrollment_id and not progress.enrollment_id:
            progress.enrollment_id = enrollment_id
            progress.updated_at = utc_now()
            self.session.add(progress)
            await self.session.commit()
            await self.session.refresh(progress)

        return progress

    async def get_or_create_module_progress(
        self, user_id: int, module_id: int, course_progress_id: Optional[int] = None
    ) -> ModuleProgress:
        """Get or create module progress record."""
        result = await self.session.execute(
            select(ModuleProgress).where(
                ModuleProgress.user_id == user_id,
                ModuleProgress.course_module_id == module_id,
            )
        )
        progress = result.scalar_one_or_none()

        if not progress:
            progress = ModuleProgress(
                user_id=user_id,
                course_module_id=module_id,
                course_progress_id=course_progress_id,
                status=ProgressStatus.NOT_STARTED,
            )
            self.session.add(progress)
            await self.session.commit()
            await self.session.refresh(progress)

        return progress

    @staticmethod
    def _module_activity_key(module: CourseModule) -> Optional[str]:
        """Resolve canonical activity key for a module."""
        return normalize_activity_key(
            getattr(module, "activity_key", None),
            module.module_type,
        )

    @classmethod
    def _get_module_activity_definition(cls, module: CourseModule):
        """Return registry metadata for a module when available."""
        activity_key = cls._module_activity_key(module)
        if not activity_key:
            return None
        return get_activity_definition(activity_key)

    @staticmethod
    def _effective_module_passed(
        module: CourseModule,
        progress: ModuleProgress,
        score: Optional[int],
        passed: Optional[bool],
    ) -> Optional[bool]:
        if passed is not None:
            return passed

        effective_score = score if score is not None else progress.score
        if module.pass_score is not None and effective_score is not None:
            return effective_score >= module.pass_score

        return progress.passed

    @staticmethod
    def _video_completion_percent(progress: ModuleProgress) -> int:
        return max(progress.progress_percent or 0, progress.max_watch_percent or 0)

    def _can_complete_module(
        self,
        module: CourseModule,
        progress: ModuleProgress,
        *,
        completion_source: str,
        score: Optional[int],
        passed: Optional[bool],
    ) -> tuple[bool, Optional[str]]:
        definition = self._get_module_activity_definition(module)
        completion_handler = (
            definition.completion_handler if definition is not None else None
        )
        effective_passed = self._effective_module_passed(
            module,
            progress,
            score,
            passed,
        )

        if (
            completion_handler == RuntimeCompletionHandler.VIDEO
            and module.min_watch_percent
        ):
            watched_percent = self._video_completion_percent(progress)
            if watched_percent < module.min_watch_percent:
                return (
                    False,
                    f"Нужно просмотреть минимум {module.min_watch_percent}% видео",
                )

        if completion_handler == RuntimeCompletionHandler.QUIZ:
            if completion_source == "manual":
                return False, "Тест завершается только по результату прохождения"
            if effective_passed is False:
                return False, "Тест ещё не пройден"

        if (
            completion_handler == RuntimeCompletionHandler.ASSIGNMENT
            and effective_passed is False
        ):
            return False, "Задание ещё не зачтено"

        if completion_handler == RuntimeCompletionHandler.PACKAGE:
            if completion_source == "manual" and module.completion_type != "manual":
                return (
                    False,
                    "Этот модуль завершается автоматически по данным SCORM/H5P",
                )
            if completion_source != "manual" and module.completion_type == "manual":
                return False, None
            if module.pass_score is not None and effective_passed is not True:
                return False, "Недостаточно баллов для завершения модуля"

        if module.completion_type == "score" and module.pass_score is not None:
            if effective_passed is not True:
                return False, "Недостаточно баллов для завершения модуля"

        return True, None

    async def update_module_progress(
        self,
        user_id: int,
        module_id: int,
        progress_percent: Optional[int] = None,
        score: Optional[int] = None,
        passed: Optional[bool] = None,
        watch_time_seconds: Optional[int] = None,
        time_spent_seconds: Optional[int] = None,
        runtime_data: Optional[dict] = None,
        status: Optional[ProgressStatus] = None,
        completed: bool = False,
    ) -> ModuleProgress:
        """Update module progress."""
        progress = await self.get_or_create_module_progress(user_id, module_id)

        if progress.status == ProgressStatus.NOT_STARTED:
            progress.status = ProgressStatus.IN_PROGRESS
            progress.started_at = utc_now()

        if progress_percent is not None:
            progress.progress_percent = min(100, max(0, progress_percent))
        if score is not None:
            progress.score = score
        if passed is not None:
            progress.passed = passed
        if watch_time_seconds is not None:
            progress.watch_time_seconds = (
                progress.watch_time_seconds or 0
            ) + watch_time_seconds
            # Calculate max watch percent based on accumulated time
            module_result = await self.session.execute(
                select(CourseModule).where(CourseModule.id == module_id)
            )
            module = module_result.scalar_one_or_none()
            if module and module.estimated_minutes > 0:
                total_seconds = module.estimated_minutes * 60
                progress.max_watch_percent = min(
                    100, int((progress.watch_time_seconds / total_seconds) * 100)
                )
        if time_spent_seconds is not None:
            progress.time_spent_seconds += time_spent_seconds
        if runtime_data is not None:
            progress.runtime_data = json.dumps(runtime_data)

        progress.last_accessed_at = utc_now()
        progress.updated_at = utc_now()

        if status is not None:
            progress.status = status
            if status == ProgressStatus.COMPLETED and not progress.completed_at:
                progress.completed_at = utc_now()

        if completed:
            progress.status = ProgressStatus.COMPLETED
            progress.completed_at = utc_now()
            progress.progress_percent = 100

        self.session.add(progress)
        await self.session.commit()
        await self.session.refresh(progress)

        # Update course progress
        if progress.course_progress_id:
            await self._update_course_progress(progress.course_progress_id)

        return progress

    async def complete_module(
        self,
        user_id: int,
        module_id: int,
        score: Optional[int] = None,
        passed: Optional[bool] = None,
        completion_source: str = "manual",
    ) -> ModuleProgress:
        """Mark module as completed."""
        # Get the module to find its course_id
        module_result = await self.session.execute(
            select(CourseModule).where(CourseModule.id == module_id)
        )
        module = module_result.scalar_one_or_none()
        if not module:
            raise ValueError(f"Module {module_id} not found")

        # Ensure course progress exists
        course_progress = await self.get_or_create_course_progress(
            user_id=user_id, course_id=module.course_id
        )

        # Get or create module progress WITH course_progress_id
        progress = await self.get_or_create_module_progress(
            user_id, module_id, course_progress_id=course_progress.id
        )
        module_was_completed = progress.status == ProgressStatus.COMPLETED

        # If module progress existed but had no course_progress_id, fix it
        if not progress.course_progress_id:
            progress.course_progress_id = course_progress.id

        if score is not None:
            progress.score = score
        effective_passed = self._effective_module_passed(
            module,
            progress,
            score,
            passed,
        )
        if effective_passed is not None:
            progress.passed = effective_passed

        can_complete, failure_reason = self._can_complete_module(
            module,
            progress,
            completion_source=completion_source,
            score=score,
            passed=effective_passed,
        )
        if not can_complete:
            if completion_source == "manual" and not module_was_completed:
                raise ValueError(failure_reason or "Модуль ещё нельзя завершить")

            self.session.add(progress)
            await self.session.commit()
            await self.session.refresh(progress)
            await self._update_course_progress(course_progress.id)
            return progress

        progress.status = ProgressStatus.COMPLETED
        progress.progress_percent = 100
        if not progress.completed_at:
            progress.completed_at = utc_now()
        if not module_was_completed:
            progress.attempts += 1

        self.session.add(progress)
        await self.session.commit()
        await self.session.refresh(progress)

        if not module_was_completed:
            from app.services.gamification_service import GamificationService

            gamification_service = GamificationService(self.session)
            await gamification_service.record_module_completion(
                user_id=user_id, module_id=module_id
            )

        # Always update course progress
        await self._update_course_progress(course_progress.id)

        definition = self._get_module_activity_definition(module)
        if definition is not None and definition.module_grade_handler in {
            ModuleGradeHandler.SCORM,
            ModuleGradeHandler.H5P,
        }:
            from app.services.gradebook_service import GradebookService

            gradebook_service = GradebookService(self.session)
            await gradebook_service.upsert_module_grade(
                user_id=user_id,
                course_module_id=module_id,
            )

        return progress

    async def _update_course_progress(self, course_progress_id: int):
        """Recalculate course progress."""
        course_progress_result = await self.session.execute(
            select(CourseProgress).where(CourseProgress.id == course_progress_id)
        )
        course_progress = course_progress_result.scalar_one_or_none()
        if not course_progress:
            return
        course_was_completed = course_progress.status == ProgressStatus.COMPLETED

        (
            completion_threshold,
            total_modules,
            required_only,
        ) = await self._get_course_completion_basis(course_progress.course_id)
        course_progress.total_modules = total_modules

        completed_query = (
            select(func.count(func.distinct(ModuleProgress.course_module_id)))
            .select_from(ModuleProgress)
            .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
            .where(
                ModuleProgress.course_progress_id == course_progress_id,
                ModuleProgress.status == ProgressStatus.COMPLETED,
                CourseModule.course_id == course_progress.course_id,
                CourseModule.is_active == True,
            )
        )
        if required_only:
            completed_query = completed_query.where(CourseModule.is_required == True)

        completed_result = await self.session.execute(completed_query)
        completed = completed_result.scalar() or 0

        course_progress.completed_modules = completed
        if total_modules > 0:
            course_progress.progress_percent = min(
                100, int((completed / total_modules) * 100)
            )
        else:
            course_progress.progress_percent = 0

        status_val = (
            course_progress.status.value
            if isinstance(course_progress.status, ProgressStatus)
            else course_progress.status
        )

        if completed > 0 and status_val == ProgressStatus.NOT_STARTED.value:
            course_progress.status = ProgressStatus.IN_PROGRESS
            course_progress.started_at = utc_now()

        completion_met = (
            total_modules > 0
            and course_progress.progress_percent >= completion_threshold
        )

        if completion_met:
            course_progress.status = ProgressStatus.COMPLETED
            if (
                status_val != ProgressStatus.COMPLETED.value
                or not course_progress.completed_at
            ):
                course_progress.completed_at = utc_now()
            course_progress.passed = await self._is_course_progress_passed(
                course_progress_id=course_progress.id,
                course_id=course_progress.course_id,
            )
        elif status_val == ProgressStatus.COMPLETED.value:
            # Un-complete if course no longer matches completion rules.
            course_progress.status = (
                ProgressStatus.IN_PROGRESS
                if completed > 0
                else ProgressStatus.NOT_STARTED
            )
            course_progress.completed_at = None
            course_progress.passed = None

        course_progress.updated_at = utc_now()

        self.session.add(course_progress)
        await self.session.commit()

        await self._apply_course_progress_effects(
            course_progress,
            course_was_completed=course_was_completed,
            sync_related_enrollments=course_was_completed
            != (course_progress.status == ProgressStatus.COMPLETED),
        )

    async def _is_course_progress_passed(
        self,
        *,
        course_progress_id: int,
        course_id: int,
    ) -> bool:
        required_modules_result = await self.session.execute(
            select(CourseModule, ModuleProgress)
            .outerjoin(
                ModuleProgress,
                (
                    (ModuleProgress.course_module_id == CourseModule.id)
                    & (ModuleProgress.course_progress_id == course_progress_id)
                ),
            )
            .where(
                CourseModule.course_id == course_id,
                CourseModule.is_active == True,
                CourseModule.is_required == True,
            )
        )
        required_rows = required_modules_result.all()

        if not required_rows:
            return True

        for module, progress in required_rows:
            definition = self._get_module_activity_definition(module)
            requires_pass = (
                module.completion_type == "score"
                or module.pass_score is not None
                or (
                    definition.requires_pass_for_course_completion
                    if definition is not None
                    else False
                )
            )
            if requires_pass and (not progress or progress.passed is not True):
                return False

        return True

    async def _apply_course_progress_effects(
        self,
        course_progress: CourseProgress,
        course_was_completed: bool,
        sync_related_enrollments: bool = True,
    ) -> None:
        """Apply side effects after course progress status changes."""
        course_is_completed = course_progress.status == ProgressStatus.COMPLETED

        if course_is_completed:
            await self._issue_course_completion_certificate(course_progress)

        if course_is_completed and not course_was_completed:
            from app.services.gamification_service import GamificationService

            gamification_service = GamificationService(self.session)
            await gamification_service.record_course_completion(
                user_id=course_progress.user_id,
                course_id=course_progress.course_id,
            )
            await self._send_course_completion_notification(
                user_id=course_progress.user_id,
                course_id=course_progress.course_id,
            )

        if sync_related_enrollments:
            enrollment_service = EnrollmentService(self.session)
            await enrollment_service.update_related_enrollments_for_course(
                user_id=course_progress.user_id,
                course_id=course_progress.course_id,
            )

    async def complete_course_in_learning_path(
        self, user_id: int, learning_path_id: int, course_id: int
    ) -> dict:
        """Mark a course as completed for the current user within a learning path."""
        path_result = await self.session.execute(
            select(LearningPath).where(LearningPath.id == learning_path_id)
        )
        path = path_result.scalar_one_or_none()
        if not path:
            raise ValueError("Траектория не найдена")

        enrollment_result = await self.session.execute(
            select(Enrollment).where(
                Enrollment.user_id == user_id,
                Enrollment.learning_path_id == learning_path_id,
                Enrollment.status != EnrollmentStatus.CANCELLED,
            )
        )
        enrollment = enrollment_result.scalar_one_or_none()
        if not enrollment:
            raise ValueError("Сначала запишитесь на траекторию")

        item_result = await self.session.execute(
            select(LearningPathItem).where(
                LearningPathItem.learning_path_id == learning_path_id,
                LearningPathItem.course_id == course_id,
            )
        )
        if not item_result.scalar_one_or_none():
            raise ValueError("Курс не входит в эту траекторию")

        course_result = await self.session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = course_result.scalar_one_or_none()
        if not course:
            raise ValueError("Курс не найден")

        course_progress = await self.get_or_create_course_progress(
            user_id=user_id,
            course_id=course_id,
            enrollment_id=enrollment.id,
        )
        if course_progress.status == ProgressStatus.COMPLETED:
            enrollment_service = EnrollmentService(self.session)
            await enrollment_service.update_enrollment_progress(enrollment.id)
            return {
                "success": True,
                "message": f"Курс «{course.title_ru}» уже отмечен как выполненный",
            }

        if path.is_sequential:
            next_course = await EnrollmentService(self.session).get_next_course(
                user_id=user_id,
                learning_path_id=learning_path_id,
            )
            if next_course and next_course.get("course_id") != course_id:
                raise ValueError("Сначала завершите предыдущий курс в траектории")

        modules_result = await self.session.execute(
            select(CourseModule)
            .where(
                CourseModule.course_id == course_id,
                CourseModule.is_active == True,
            )
            .order_by(CourseModule.sort_order, CourseModule.id)
        )
        modules = list(modules_result.scalars().all())

        completion_moment = utc_now()
        course_was_completed = course_progress.status == ProgressStatus.COMPLETED

        if modules:
            for module in modules:
                module_progress = await self.get_or_create_module_progress(
                    user_id=user_id,
                    module_id=module.id,
                    course_progress_id=course_progress.id,
                )
                if not module_progress.course_progress_id:
                    module_progress.course_progress_id = course_progress.id
                if module_progress.status != ProgressStatus.COMPLETED:
                    module_progress.status = ProgressStatus.COMPLETED
                    module_progress.progress_percent = 100
                    module_progress.completed_at = completion_moment
                    module_progress.attempts += 1
                if not module_progress.started_at:
                    module_progress.started_at = completion_moment
                module_progress.last_accessed_at = completion_moment
                module_progress.updated_at = completion_moment
                self.session.add(module_progress)

            if not course_progress.started_at:
                course_progress.started_at = completion_moment
            course_progress.last_accessed_at = completion_moment
            course_progress.updated_at = completion_moment
            self.session.add(course_progress)
            await self.session.commit()
            await self._update_course_progress(course_progress.id)
        else:
            course_progress.status = ProgressStatus.COMPLETED
            course_progress.progress_percent = 100
            course_progress.total_modules = 0
            course_progress.completed_modules = 0
            course_progress.passed = True
            course_progress.completed_at = completion_moment
            course_progress.last_accessed_at = completion_moment
            course_progress.updated_at = completion_moment
            if not course_progress.started_at:
                course_progress.started_at = completion_moment
            self.session.add(course_progress)
            await self.session.commit()
            await self._apply_course_progress_effects(
                course_progress,
                course_was_completed=course_was_completed,
                sync_related_enrollments=True,
            )

        return {
            "success": True,
            "message": f"Курс «{course.title_ru}» отмечен как выполненный",
        }

    async def recalculate_all_course_progress(self, course_id: int):
        """Recalculate progress for ALL users who have progress in this course.

        Called when modules are added/deleted so that total_modules,
        progress_percent and completion status stay correct.
        """
        result = await self.session.execute(
            select(CourseProgress).where(CourseProgress.course_id == course_id)
        )
        progress_list = list(result.scalars().all())
        for cp in progress_list:
            await self._update_course_progress(cp.id)

    async def _send_course_completion_notification(
        self, user_id: int, course_id: int
    ) -> None:
        """Create an in-app/push notification when a user completes a course."""
        course_result = await self.session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = course_result.scalar_one_or_none()
        if not course:
            logger.warning(
                "Cannot send course completion notification: course %s not found",
                course_id,
            )
            return

        try:
            from app.services.notification_service import NotificationService

            notification_service = NotificationService(self.session)
            await notification_service.create_notification(
                user_id=user_id,
                notification_type=NotificationType.COURSE_COMPLETED,
                title_ru="Курс завершён",
                title_tj="Курс анҷом ёфт",
                message_ru=f"Поздравляем! Вы успешно завершили курс «{course.title_ru}».",
                message_tj=f"Табрик! Шумо курсро бомуваффақият анҷом додед: «{course.title_tj}».",
                action_url=f"/courses/{course.id}",
                reference_type="course",
                reference_id=course.id,
                priority=NotificationPriority.NORMAL,
                channels=[NotificationChannel.IN_APP, NotificationChannel.PUSH],
            )
        except Exception:
            logger.exception(
                "Failed to create course completion notification for user %s and course %s",
                user_id,
                course_id,
            )

    async def _issue_course_completion_certificate(
        self, course_progress: CourseProgress
    ) -> None:
        """Issue a certificate for a completed course when course settings allow it."""
        course_result = await self.session.execute(
            select(Course).where(Course.id == course_progress.course_id)
        )
        course = course_result.scalar_one_or_none()
        if not course or not course.certificate_enabled:
            return

        existing_result = await self.session.execute(
            select(Certificate).where(
                Certificate.user_id == course_progress.user_id,
                Certificate.reference_type == "course_progress",
                Certificate.reference_id == course_progress.id,
            )
        )
        if existing_result.scalar_one_or_none():
            return

        try:
            from app.schemas.certificate import (
                CertificateIssueRequest,
                CertificateType,
                ReferenceType,
            )
            from app.services.certificate_service import certificate_service

            await certificate_service.issue_certificate(
                db=self.session,
                request=CertificateIssueRequest(
                    user_id=course_progress.user_id,
                    certificate_type=CertificateType.COURSE,
                    reference_type=ReferenceType.COURSE_PROGRESS,
                    reference_id=course_progress.id,
                    title_ru=course.title_ru,
                    title_tj=course.title_tj,
                    generate_pdf=True,
                ),
                generate_pdf=True,
            )
        except Exception:
            logger.exception(
                "Failed to issue course completion certificate for user %s and course progress %s",
                course_progress.user_id,
                course_progress.id,
            )

    async def get_user_course_progress(
        self, user_id: int, course_id: int
    ) -> Optional[CourseProgress]:
        """Get user's progress for a course."""
        result = await self.session.execute(
            select(CourseProgress).where(
                CourseProgress.user_id == user_id, CourseProgress.course_id == course_id
            )
        )
        return result.scalar_one_or_none()

    async def get_course_module_progress(
        self, user_id: int, course_id: int
    ) -> List[ModuleProgress]:
        """Get user's progress for all modules in a course."""
        result = await self.session.execute(
            select(ModuleProgress)
            .join(CourseModule)
            .where(
                ModuleProgress.user_id == user_id, CourseModule.course_id == course_id
            )
        )
        return list(result.scalars().all())

    async def get_course_participants(self, course_id: int) -> List[dict]:
        """Get all users with progress in a specific course."""
        from app.models.store import Store
        from app.models.user import UserProfile

        result = await self.session.execute(
            select(CourseProgress, User, Store.name_ru, UserProfile.avatar_url)
            .join(User, User.id == CourseProgress.user_id)
            .outerjoin(Store, Store.id == User.store_id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id)
            .where(CourseProgress.course_id == course_id)
            .order_by(CourseProgress.last_accessed_at.desc())
        )
        rows = result.all()
        participants = []
        for cp, user, store_name, avatar_url in rows:
            participants.append(
                {
                    "progress_id": cp.id,
                    "user_id": user.id,
                    "user_name": user.get_display_name(),
                    "avatar_url": avatar_url,
                    "store_name": store_name,
                    "status": cp.status.value
                    if isinstance(cp.status, ProgressStatus)
                    else cp.status,
                    "progress_percent": cp.progress_percent,
                    "score": cp.score,
                    "started_at": cp.started_at,
                    "completed_at": cp.completed_at,
                    "last_accessed_at": cp.last_accessed_at,
                }
            )
        return participants

    async def reset_user_course_progress(
        self, course_id: int, user_id: int, admin_id: int
    ) -> dict:
        """Reset user's progress in a course, deduct points, send notification."""
        course_result = await self.session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = course_result.scalar_one_or_none()
        if not course:
            raise ValueError(f"Course {course_id} not found")

        user_result = await self.session.execute(select(User).where(User.id == user_id))
        user = user_result.scalar_one_or_none()
        if not user:
            raise ValueError(f"User {user_id} not found")

        cp_result = await self.session.execute(
            select(CourseProgress).where(
                CourseProgress.course_id == course_id, CourseProgress.user_id == user_id
            )
        )
        cp = cp_result.scalar_one_or_none()
        if not cp:
            raise ValueError(
                f"No progress found for user {user_id} in course {course_id}"
            )

        points_to_deduct = 0
        if cp.status == ProgressStatus.COMPLETED:
            points_to_deduct = course.completion_points or 100

        module_progresses_result = await self.session.execute(
            select(ModuleProgress)
            .join(CourseModule)
            .where(
                ModuleProgress.user_id == user_id,
                CourseModule.course_id == course_id,
                ModuleProgress.status == ProgressStatus.COMPLETED,
            )
        )
        module_progresses = list(module_progresses_result.scalars().all())
        for mp in module_progresses:
            self.session.delete(mp)

        if cp:
            self.session.delete(cp)

        await self.session.commit()

        if points_to_deduct > 0:
            from app.services.gamification_service import GamificationService

            gamification_service = GamificationService(self.session)
            try:
                await gamification_service.adjust_points(
                    user_id=user_id,
                    points=-points_to_deduct,
                    reason=f"Сброс прогресса курса «{course.title_ru}»",
                    adjusted_by=admin_id,
                )
            except Exception as e:
                logger.warning(f"Failed to deduct points for user {user_id}: {e}")

        try:
            from app.services.notification_service import NotificationService

            notification_service = NotificationService(self.session)
            await notification_service.create_notification(
                user_id=user_id,
                notification_type=NotificationType.COURSE_PROGRESS_RESET,
                title_ru="Прогресс сброшен",
                title_tj="Пешрафти кор карда шуд",
                message_ru=f"Администратор сбросил ваш прогресс по курсу «{course.title_ru}». Списано {points_to_deduct} баллов.",
                message_tj=f"Администратор пешрафти шуморо аз курси «{course.title_ru}» карда гирифт. {points_to_deduct} балллар хориҷ карда шуд.",
                action_url=f"/courses/{course.id}",
                reference_type="course",
                reference_id=course.id,
                priority=NotificationPriority.NORMAL,
                channels=[NotificationChannel.IN_APP, NotificationChannel.PUSH],
            )
        except Exception:
            logger.exception("Failed to send progress reset notification")

        return {"success": True, "points_deducted": points_to_deduct}

    async def force_complete_course(
        self, course_id: int, user_id: int, admin_id: int
    ) -> dict:
        """Force complete a course for a user, award points, send notification."""
        course_result = await self.session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = course_result.scalar_one_or_none()
        if not course:
            raise ValueError(f"Course {course_id} not found")

        user_result = await self.session.execute(select(User).where(User.id == user_id))
        user = user_result.scalar_one_or_none()
        if not user:
            raise ValueError(f"User {user_id} not found")

        cp = await self.get_or_create_course_progress(user_id, course_id)

        if cp.status != ProgressStatus.COMPLETED:
            (
                completion_threshold,
                total_modules,
                _,
            ) = await self._get_course_completion_basis(course_id)
            cp.total_modules = total_modules
            cp.completed_modules = total_modules
            cp.progress_percent = 100
            cp.status = ProgressStatus.COMPLETED
            cp.completed_at = utc_now()
            cp.passed = True
            self.session.add(cp)

            module_result = await self.session.execute(
                select(CourseModule).where(
                    CourseModule.course_id == course_id, CourseModule.is_active == True
                )
            )
            modules = list(module_result.scalars().all())
            for mod in modules:
                mp = await self.get_or_create_module_progress(user_id, mod.id, cp.id)
                if mp.status != ProgressStatus.COMPLETED:
                    mp.status = ProgressStatus.COMPLETED
                    mp.progress_percent = 100
                    mp.completed_at = utc_now()
                    self.session.add(mp)

            await self.session.commit()

            from app.services.gamification_service import GamificationService

            gamification_service = GamificationService(self.session)
            await gamification_service.record_course_completion(
                user_id=user_id, course_id=course_id
            )

        points_awarded = course.completion_points or 100
        try:
            from app.services.notification_service import NotificationService

            notification_service = NotificationService(self.session)
            await notification_service.create_notification(
                user_id=user_id,
                notification_type=NotificationType.COURSE_COMPLETED,
                title_ru="Курс завершён",
                title_tj="Курс анҷом ёфт",
                message_ru=f"Администратор завершил за вас курс «{course.title_ru}». Начислено {points_awarded} баллов.",
                message_tj=f"Администратор курси «{course.title_ru}»-ро барои шумо анҷом дод. {points_awarded} балл илова карда шуд.",
                action_url=f"/courses/{course.id}",
                reference_type="course",
                reference_id=course.id,
                priority=NotificationPriority.NORMAL,
                channels=[NotificationChannel.IN_APP, NotificationChannel.PUSH],
            )
        except Exception:
            logger.exception("Failed to send force completion notification")

        return {"success": True, "points_awarded": points_awarded}

    async def force_complete_module(
        self, module_id: int, user_id: int, admin_id: int
    ) -> dict:
        """Force complete a module for a user, award points, send notification."""
        module_result = await self.session.execute(
            select(CourseModule).where(CourseModule.id == module_id)
        )
        module = module_result.scalar_one_or_none()
        if not module:
            raise ValueError(f"Module {module_id} not found")

        user_result = await self.session.execute(select(User).where(User.id == user_id))
        user = user_result.scalar_one_or_none()
        if not user:
            raise ValueError(f"User {user_id} not found")

        course_progress = await self.get_or_create_course_progress(
            user_id, module.course_id
        )
        mp = await self.get_or_create_module_progress(
            user_id, module_id, course_progress.id
        )

        if mp.status != ProgressStatus.COMPLETED:
            mp.status = ProgressStatus.COMPLETED
            mp.progress_percent = 100
            mp.completed_at = utc_now()
            mp.attempts += 1
            self.session.add(mp)
            await self.session.commit()

            from app.services.gamification_service import GamificationService

            gamification_service = GamificationService(self.session)
            await gamification_service.record_module_completion(
                user_id=user_id, module_id=module_id
            )

        from app.services.gamification_service import POINT_VALUES, PointTransactionType

        points_awarded = POINT_VALUES.get(PointTransactionType.MODULE_COMPLETED, 10)

        try:
            from app.services.notification_service import NotificationService

            notification_service = NotificationService(self.session)
            await notification_service.create_notification(
                user_id=user_id,
                notification_type=NotificationType.MODULE_COMPLETED,
                title_ru="Модуль завершён",
                title_tj="Модул анҷом ёфт",
                message_ru=f"Администратор завершил за вас модуль «{module.title_ru}». Начислено {points_awarded} баллов.",
                message_tj=f"Администратор модули «{module.title_ru}»-ро барои шумо анҷом дод. {points_awarded} балл илова карда шуд.",
                action_url=f"/courses/{module.course_id}",
                reference_type="module",
                reference_id=module.id,
                priority=NotificationPriority.NORMAL,
                channels=[NotificationChannel.IN_APP, NotificationChannel.PUSH],
            )
        except Exception:
            logger.exception("Failed to send module force completion notification")

        return {"success": True, "points_awarded": points_awarded}
