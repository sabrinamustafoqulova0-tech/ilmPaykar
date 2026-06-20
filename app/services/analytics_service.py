"""
Analytics and reporting service.
"""

from datetime import datetime, date, timedelta
from typing import Optional, List, Dict, Any
import json
import io

from app.utils.datetime_utils import utc_now
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, and_, or_

from app.models.user import User, UserStatus
from app.models.store import Store
from app.models.course import Course, CourseStatus
from app.models.learning_path import (
    LearningPath, Enrollment, CourseProgress, ModuleProgress,
    EnrollmentStatus, ProgressStatus
)
from app.models.quiz import Quiz, QuizAttempt
from app.models.analytics import (
    ReportRequest, DailyStats, UserActivityLog,
    ReportType, ReportFormat, ReportStatus
)
from app.schemas.analytics import (
    DashboardStats, DashboardTrends, TrendData, StoreStats,
    LeaderboardEntry, CourseAnalytics, LearningPathAnalytics,
    ReportRequestCreate
)


class AnalyticsService:
    """Analytics and dashboard service."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_dashboard_stats(self) -> DashboardStats:
        """Get main dashboard statistics."""
        today = date.today()
        week_ago = today - timedelta(days=7)
        month_ago = today - timedelta(days=30)

        # Users
        total_users = await self._count(User, User.status == UserStatus.ACTIVE)

        # For active users, we'd need to check activity logs
        # Simplified: users with recent course progress
        active_today_result = await self.session.execute(
            select(func.count(func.distinct(CourseProgress.user_id)))
            .where(func.date(CourseProgress.last_accessed_at) == today)
        )
        active_today = active_today_result.scalar() or 0

        active_week_result = await self.session.execute(
            select(func.count(func.distinct(CourseProgress.user_id)))
            .where(CourseProgress.last_accessed_at >= datetime.combine(week_ago, datetime.min.time()))
        )
        active_week = active_week_result.scalar() or 0

        active_month_result = await self.session.execute(
            select(func.count(func.distinct(CourseProgress.user_id)))
            .where(CourseProgress.last_accessed_at >= datetime.combine(month_ago, datetime.min.time()))
        )
        active_month = active_month_result.scalar() or 0

        new_users_result = await self.session.execute(
            select(func.count(User.id))
            .where(User.created_at >= datetime.combine(week_ago, datetime.min.time()))
        )
        new_users = new_users_result.scalar() or 0

        # Courses
        total_courses = await self._count(Course)
        published_courses = await self._count(Course, Course.status == CourseStatus.PUBLISHED)
        total_paths = await self._count(LearningPath)

        active_enrollments = await self._count(
            Enrollment,
            Enrollment.status.in_([EnrollmentStatus.ASSIGNED, EnrollmentStatus.IN_PROGRESS])
        )

        # Progress
        completed_today = await self._count(
            CourseProgress,
            and_(
                CourseProgress.status == ProgressStatus.COMPLETED,
                func.date(CourseProgress.completed_at) == today
            )
        )

        completed_week = await self._count(
            CourseProgress,
            and_(
                CourseProgress.status == ProgressStatus.COMPLETED,
                CourseProgress.completed_at >= datetime.combine(week_ago, datetime.min.time())
            )
        )

        # Completion rate
        total_started = await self._count(
            CourseProgress,
            CourseProgress.status != ProgressStatus.NOT_STARTED
        )
        total_completed = await self._count(
            CourseProgress,
            CourseProgress.status == ProgressStatus.COMPLETED
        )
        avg_completion_rate = (total_completed / total_started * 100) if total_started > 0 else 0

        # Quiz stats
        quiz_today = await self._count(
            QuizAttempt,
            func.date(QuizAttempt.started_at) == today
        )

        quiz_passed = await self._count(QuizAttempt, QuizAttempt.passed == True)
        quiz_total = await self._count(QuizAttempt, QuizAttempt.status == "completed")
        quiz_pass_rate = (quiz_passed / quiz_total * 100) if quiz_total > 0 else 0

        # Learning time
        time_result = await self.session.execute(
            select(func.sum(ModuleProgress.time_spent_seconds))
            .where(ModuleProgress.updated_at >= datetime.combine(week_ago, datetime.min.time()))
        )
        total_seconds = time_result.scalar() or 0
        total_hours = total_seconds / 3600

        return DashboardStats(
            total_users=total_users,
            active_users_today=active_today,
            active_users_week=active_week,
            active_users_month=active_month,
            new_users_week=new_users,
            total_courses=total_courses,
            published_courses=published_courses,
            total_learning_paths=total_paths,
            active_enrollments=active_enrollments,
            courses_completed_today=completed_today,
            courses_completed_week=completed_week,
            avg_completion_rate=round(avg_completion_rate, 1),
            quiz_attempts_today=quiz_today,
            quiz_pass_rate=round(quiz_pass_rate, 1),
            total_learning_hours_week=round(total_hours, 1),
        )

    async def _count(self, model, *conditions) -> int:
        """Helper to count records."""
        query = select(func.count(model.id))
        for cond in conditions:
            query = query.where(cond)
        result = await self.session.execute(query)
        return result.scalar() or 0

    async def get_dashboard_trends(self, days: int = 30) -> DashboardTrends:
        """Get trend data for charts."""
        today = date.today()
        start_date = today - timedelta(days=days)

        labels = []
        completions = []
        active_users = []
        quiz_attempts = []
        learning_time = []

        current = start_date
        while current <= today:
            labels.append(current.strftime("%d.%m"))

            # Course completions
            comp_count = await self._count(
                CourseProgress,
                func.date(CourseProgress.completed_at) == current
            )
            completions.append(comp_count)

            # Active users
            active_result = await self.session.execute(
                select(func.count(func.distinct(CourseProgress.user_id)))
                .where(func.date(CourseProgress.last_accessed_at) == current)
            )
            active_users.append(active_result.scalar() or 0)

            # Quiz attempts
            quiz_count = await self._count(
                QuizAttempt,
                func.date(QuizAttempt.started_at) == current
            )
            quiz_attempts.append(quiz_count)

            # Learning time (minutes)
            time_result = await self.session.execute(
                select(func.sum(ModuleProgress.time_spent_seconds))
                .where(func.date(ModuleProgress.updated_at) == current)
            )
            seconds = time_result.scalar() or 0
            learning_time.append(int(seconds / 60))

            current += timedelta(days=1)

        return DashboardTrends(
            course_completions=TrendData(labels=labels, values=completions),
            active_users=TrendData(labels=labels, values=active_users),
            quiz_attempts=TrendData(labels=labels, values=quiz_attempts),
            learning_time=TrendData(labels=labels, values=learning_time),
        )

    async def get_store_stats(self) -> List[StoreStats]:
        """Get statistics per store."""
        result = await self.session.execute(
            select(Store).where(Store.is_active == True)
        )
        stores = result.scalars().all()

        stats = []
        for store in stores:
            # Users in store
            users_result = await self.session.execute(
                select(func.count(User.id))
                .where(User.store_id == store.id, User.status == UserStatus.ACTIVE)
            )
            total_users = users_result.scalar() or 0

            # Active users (last 7 days)
            week_ago = utc_now() - timedelta(days=7)
            active_result = await self.session.execute(
                select(func.count(func.distinct(CourseProgress.user_id)))
                .join(User, User.id == CourseProgress.user_id)
                .where(
                    User.store_id == store.id,
                    CourseProgress.last_accessed_at >= week_ago
                )
            )
            active_users = active_result.scalar() or 0

            # Completed courses
            completed_result = await self.session.execute(
                select(func.count(CourseProgress.id))
                .join(User, User.id == CourseProgress.user_id)
                .where(
                    User.store_id == store.id,
                    CourseProgress.status == ProgressStatus.COMPLETED
                )
            )
            completed = completed_result.scalar() or 0

            # Average progress
            avg_progress_result = await self.session.execute(
                select(func.avg(CourseProgress.progress_percent))
                .join(User, User.id == CourseProgress.user_id)
                .where(User.store_id == store.id)
            )
            avg_progress = avg_progress_result.scalar() or 0

            # Average score
            avg_score_result = await self.session.execute(
                select(func.avg(CourseProgress.score))
                .join(User, User.id == CourseProgress.user_id)
                .where(
                    User.store_id == store.id,
                    CourseProgress.score.isnot(None)
                )
            )
            avg_score = avg_score_result.scalar() or 0

            # Overdue
            today = date.today()
            overdue_result = await self.session.execute(
                select(func.count(Enrollment.id))
                .join(User, User.id == Enrollment.user_id)
                .where(
                    User.store_id == store.id,
                    Enrollment.status == EnrollmentStatus.IN_PROGRESS,
                    Enrollment.deadline_at < datetime.combine(today, datetime.min.time())
                )
            )
            overdue = overdue_result.scalar() or 0

            stats.append(StoreStats(
                store_id=store.id,
                store_name=store.name_ru,
                total_users=total_users,
                active_users=active_users,
                courses_completed=completed,
                avg_progress=round(avg_progress, 1),
                avg_score=round(avg_score, 1),
                overdue_count=overdue,
            ))

        return stats

    async def get_leaderboard(
        self,
        store_id: Optional[int] = None,
        limit: int = 10,
    ) -> List[LeaderboardEntry]:
        """Get user leaderboard."""
        query = (
            select(
                User.id,
                User.first_name,
                User.last_name,
                Store.name_ru.label("store_name"),
                func.count(CourseProgress.id).filter(
                    CourseProgress.status == ProgressStatus.COMPLETED
                ).label("completed"),
                func.avg(CourseProgress.score).label("avg_score"),
                func.sum(CourseProgress.time_spent_seconds).label("total_time"),
            )
            .join(CourseProgress, CourseProgress.user_id == User.id)
            .outerjoin(Store, Store.id == User.store_id)
            .group_by(User.id, Store.name_ru)
            .order_by(func.count(CourseProgress.id).filter(
                CourseProgress.status == ProgressStatus.COMPLETED
            ).desc())
            .limit(limit)
        )

        if store_id:
            query = query.where(User.store_id == store_id)

        result = await self.session.execute(query)
        rows = result.all()

        leaderboard = []
        for i, row in enumerate(rows):
            leaderboard.append(LeaderboardEntry(
                user_id=row.id,
                user_name=f"{row.first_name} {row.last_name}",
                store_name=row.store_name,
                courses_completed=row.completed or 0,
                avg_score=round(row.avg_score or 0, 1),
                total_time_hours=round((row.total_time or 0) / 3600, 1),
                rank=i + 1,
            ))

        return leaderboard

    async def get_course_analytics(self, course_id: int, store_id: Optional[int] = None) -> CourseAnalytics:
        """Get analytics for a specific course."""
        result = await self.session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()
        if not course:
            raise ValueError("Course not found")

        scoped_user_ids = select(User.id)
        if store_id is not None:
            scoped_user_ids = scoped_user_ids.where(User.store_id == store_id)

        progress_conditions = [CourseProgress.course_id == course_id]
        if store_id is not None:
            progress_conditions.append(CourseProgress.user_id.in_(scoped_user_ids))

        total_result = await self.session.execute(
            select(func.count(func.distinct(CourseProgress.user_id)))
            .where(*progress_conditions)
        )
        total = total_result.scalar() or 0

        started_result = await self.session.execute(
            select(func.count(func.distinct(CourseProgress.user_id)))
            .where(
                *progress_conditions,
                CourseProgress.status != ProgressStatus.NOT_STARTED,
            )
        )
        started = started_result.scalar() or 0

        completed_result = await self.session.execute(
            select(func.count(func.distinct(CourseProgress.user_id)))
            .where(
                *progress_conditions,
                CourseProgress.status == ProgressStatus.COMPLETED,
            )
        )
        completed = completed_result.scalar() or 0

        completion_rate = (completed / started * 100) if started > 0 else 0

        # Average score
        avg_score_result = await self.session.execute(
            select(func.avg(CourseProgress.score))
            .where(
                *progress_conditions,
                CourseProgress.score.isnot(None),
            )
        )
        avg_score = avg_score_result.scalar() or 0

        # Average time
        avg_time_result = await self.session.execute(
            select(func.avg(CourseProgress.time_spent_seconds))
            .where(*progress_conditions)
        )
        avg_time = (avg_time_result.scalar() or 0) / 3600

        drop_off_summary = await self.get_module_drop_off_analysis(course_id, store_id)
        highest_drop_off = drop_off_summary["summary"]["highest_drop_off"]

        return CourseAnalytics(
            course_id=course_id,
            course_title=course.title_ru,
            total_enrollments=total,
            started_count=started,
            completed_count=completed,
            completion_rate=round(completion_rate, 1),
            avg_score=round(avg_score, 1),
            avg_time_hours=round(avg_time, 1),
            drop_off_module=highest_drop_off["module_title"] if highest_drop_off else None,
        )

    async def log_activity(
        self,
        user_id: int,
        activity_type: str,
        course_id: Optional[int] = None,
        module_id: Optional[int] = None,
        quiz_id: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
        duration_seconds: Optional[int] = None,
        device_type: Optional[str] = None,
        browser: Optional[str] = None,
    ):
        """Log user activity."""
        log = UserActivityLog(
            user_id=user_id,
            activity_type=activity_type,
            activity_date=date.today(),
            course_id=course_id,
            module_id=module_id,
            quiz_id=quiz_id,
            details_json=json.dumps(details, ensure_ascii=False) if details else None,
            duration_seconds=duration_seconds,
            device_type=device_type,
            browser=browser,
        )
        self.session.add(log)
        await self.session.commit()

    # ============ Funnel Analysis ============

    async def get_course_funnel(self, course_id: int, store_id: Optional[int] = None) -> dict:
        """
        Get learning funnel for a specific course.
        Shows drop-off at each stage: enrolled -> started -> modules -> completed
        """
        from app.models.course import CourseModule

        # Get course modules
        modules_result = await self.session.execute(
            select(CourseModule)
            .where(CourseModule.course_id == course_id)
            .order_by(CourseModule.sort_order)
        )
        modules = list(modules_result.scalars().all())

        scoped_user_ids = select(User.id)
        if store_id is not None:
            scoped_user_ids = scoped_user_ids.where(User.store_id == store_id)

        progress_conditions = [CourseProgress.course_id == course_id]
        if store_id is not None:
            progress_conditions.append(CourseProgress.user_id.in_(scoped_user_ids))

        # Total enrolled
        enrolled_result = await self.session.execute(
            select(func.count(func.distinct(CourseProgress.user_id)))
            .where(*progress_conditions)
        )
        enrolled = enrolled_result.scalar() or 0

        # Started (any progress)
        started_result = await self.session.execute(
            select(func.count(func.distinct(CourseProgress.user_id)))
            .where(
                *progress_conditions,
                CourseProgress.progress_percent > 0,
            )
        )
        started = started_result.scalar() or 0

        # Completed
        completed_result = await self.session.execute(
            select(func.count(func.distinct(CourseProgress.user_id)))
            .where(
                *progress_conditions,
                CourseProgress.status == ProgressStatus.COMPLETED,
            )
        )
        completed = completed_result.scalar() or 0

        # Module-level funnel
        module_funnel = []
        for module in modules:
            module_conditions = [ModuleProgress.course_module_id == module.id]
            if store_id is not None:
                module_conditions.append(ModuleProgress.user_id.in_(scoped_user_ids))

            # Users who completed this module
            module_completed = await self.session.execute(
                select(func.count(func.distinct(ModuleProgress.user_id)))
                .where(
                    *module_conditions,
                    ModuleProgress.status == ProgressStatus.COMPLETED,
                )
            )
            count = module_completed.scalar() or 0

            # Users who started this module
            module_started = await self.session.execute(
                select(func.count(func.distinct(ModuleProgress.user_id)))
                .where(
                    *module_conditions,
                    ModuleProgress.status != ProgressStatus.NOT_STARTED,
                )
            )
            started_count = module_started.scalar() or 0

            module_funnel.append({
                "module_id": module.id,
                "module_title": module.title_ru,
                "sort_order": module.sort_order,
                "started_count": started_count,
                "completed_count": count,
                "completion_rate": round((count / started_count * 100) if started_count > 0 else 0, 1)
            })

        # Calculate drop-off points
        drop_off_module = None
        max_drop = 0
        for i, m in enumerate(module_funnel):
            if i > 0:
                prev_completed = module_funnel[i - 1]["completed_count"]
                current_started = m["started_count"]
                if prev_completed > 0:
                    drop_rate = (prev_completed - current_started) / prev_completed * 100
                    if drop_rate > max_drop:
                        max_drop = drop_rate
                        drop_off_module = {
                            "module_id": m["module_id"],
                            "module_title": m["module_title"],
                            "drop_rate": round(drop_rate, 1)
                        }

        return {
            "course_id": course_id,
            "funnel_stages": [
                {"stage": "enrolled", "count": enrolled, "percent": 100.0},
                {"stage": "started", "count": started, "percent": round((started / enrolled * 100) if enrolled > 0 else 0, 1)},
                {"stage": "completed", "count": completed, "percent": round((completed / enrolled * 100) if enrolled > 0 else 0, 1)}
            ],
            "module_funnel": module_funnel,
            "drop_off_point": drop_off_module,
            "overall_completion_rate": round((completed / enrolled * 100) if enrolled > 0 else 0, 1)
        }

    async def get_global_learning_funnel(
        self,
        store_id: Optional[int] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None
    ) -> dict:
        """
        Get global learning funnel across all courses.
        """
        conditions = []

        if store_id:
            conditions.append(User.store_id == store_id)
        if date_from:
            conditions.append(CourseProgress.started_at >= date_from)
        if date_to:
            conditions.append(CourseProgress.started_at <= date_to)

        # Total active users
        users_query = select(func.count(User.id)).where(User.status == UserStatus.ACTIVE)
        if store_id:
            users_query = users_query.where(User.store_id == store_id)
        total_users = (await self.session.execute(users_query)).scalar() or 0

        # Users with any enrollment
        enrolled_query = select(func.count(func.distinct(CourseProgress.user_id)))
        if conditions:
            enrolled_query = enrolled_query.join(User, User.id == CourseProgress.user_id).where(and_(*conditions))
        enrolled_users = (await self.session.execute(enrolled_query)).scalar() or 0

        # Users who started at least one course
        started_query = select(func.count(func.distinct(CourseProgress.user_id))).where(
            CourseProgress.progress_percent > 0
        )
        if conditions:
            started_query = started_query.join(User, User.id == CourseProgress.user_id).where(and_(*conditions))
        started_users = (await self.session.execute(started_query)).scalar() or 0

        # Users who completed at least one course
        completed_query = select(func.count(func.distinct(CourseProgress.user_id))).where(
            CourseProgress.status == ProgressStatus.COMPLETED
        )
        if conditions:
            completed_query = completed_query.join(User, User.id == CourseProgress.user_id).where(and_(*conditions))
        completed_users = (await self.session.execute(completed_query)).scalar() or 0

        # Users who completed all assigned courses
        # This is more complex - users where all enrollments are completed
        fully_completed_query = """
            SELECT COUNT(DISTINCT user_id) FROM (
                SELECT user_id,
                       COUNT(*) as total,
                       SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) as completed
                FROM course_progress
                GROUP BY user_id
                HAVING COUNT(*) = SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END)
            ) as subq
        """
        # Simplified: use completed_users as proxy

        return {
            "funnel_stages": [
                {
                    "stage": "total_users",
                    "label_ru": "Всего пользователей",
                    "label_tj": "Ҳамаи корбарон",
                    "count": total_users,
                    "percent": 100.0
                },
                {
                    "stage": "enrolled",
                    "label_ru": "Записаны на курсы",
                    "label_tj": "Ба курсҳо сабтном шуданд",
                    "count": enrolled_users,
                    "percent": round((enrolled_users / total_users * 100) if total_users > 0 else 0, 1)
                },
                {
                    "stage": "started",
                    "label_ru": "Начали обучение",
                    "label_tj": "Омӯзишро оғоз карданд",
                    "count": started_users,
                    "percent": round((started_users / total_users * 100) if total_users > 0 else 0, 1)
                },
                {
                    "stage": "completed_any",
                    "label_ru": "Завершили хотя бы 1 курс",
                    "label_tj": "Ҳадди ақал 1 курсро анҷом доданд",
                    "count": completed_users,
                    "percent": round((completed_users / total_users * 100) if total_users > 0 else 0, 1)
                }
            ],
            "conversion_rates": {
                "enrollment_rate": round((enrolled_users / total_users * 100) if total_users > 0 else 0, 1),
                "start_rate": round((started_users / enrolled_users * 100) if enrolled_users > 0 else 0, 1),
                "completion_rate": round((completed_users / started_users * 100) if started_users > 0 else 0, 1)
            },
            "filters": {
                "store_id": store_id,
                "date_from": date_from.isoformat() if date_from else None,
                "date_to": date_to.isoformat() if date_to else None
            }
        }

    async def get_module_drop_off_analysis(self, course_id: int, store_id: Optional[int] = None) -> List[dict]:
        """
        Detailed analysis of where users drop off in a course.
        Returns modules sorted by drop-off rate.
        """
        from app.models.course import CourseModule

        modules_result = await self.session.execute(
            select(CourseModule)
            .where(CourseModule.course_id == course_id)
            .order_by(CourseModule.sort_order)
        )
        modules = list(modules_result.scalars().all())

        if not modules:
            return []

        scoped_user_ids = select(User.id)
        if store_id is not None:
            scoped_user_ids = scoped_user_ids.where(User.store_id == store_id)

        analysis = []
        prev_completed = None

        for i, module in enumerate(modules):
            module_conditions = [ModuleProgress.course_module_id == module.id]
            if store_id is not None:
                module_conditions.append(ModuleProgress.user_id.in_(scoped_user_ids))

            # Users who reached (started) this module
            reached = await self.session.execute(
                select(func.count(func.distinct(ModuleProgress.user_id)))
                .where(
                    *module_conditions,
                    ModuleProgress.status != ProgressStatus.NOT_STARTED,
                )
            )
            reached_count = reached.scalar() or 0

            # Users who completed this module
            completed = await self.session.execute(
                select(func.count(func.distinct(ModuleProgress.user_id)))
                .where(
                    *module_conditions,
                    ModuleProgress.status == ProgressStatus.COMPLETED,
                )
            )
            completed_count = completed.scalar() or 0

            # Average time spent
            avg_time = await self.session.execute(
                select(func.avg(ModuleProgress.time_spent_seconds))
                .where(*module_conditions)
            )
            avg_time_seconds = avg_time.scalar() or 0

            # Average attempts (for quizzes)
            avg_attempts = await self.session.execute(
                select(func.avg(ModuleProgress.attempts))
                .where(*module_conditions)
            )
            attempts = avg_attempts.scalar() or 0

            # Calculate drop-off from previous module
            drop_off_rate = 0
            if prev_completed is not None and prev_completed > 0:
                drop_off_rate = round(max(0, (prev_completed - reached_count) / prev_completed * 100), 1)

            # Internal completion rate
            internal_completion_rate = round(
                (completed_count / reached_count * 100) if reached_count > 0 else 0, 1
            )

            analysis.append({
                "module_id": module.id,
                "module_title": module.title_ru,
                "module_type": module.module_type,
                "sort_order": module.sort_order,
                "reached_count": reached_count,
                "completed_count": completed_count,
                "drop_off_rate": drop_off_rate,
                "internal_completion_rate": internal_completion_rate,
                "avg_time_minutes": round(avg_time_seconds / 60, 1),
                "avg_attempts": round(attempts, 1),
                "is_problem_area": drop_off_rate > 20 or internal_completion_rate < 70
            })

            prev_completed = completed_count

        # Sort by drop-off rate descending to highlight problem areas
        problem_modules = sorted(
            [m for m in analysis if m["is_problem_area"]],
            key=lambda x: x["drop_off_rate"],
            reverse=True
        )

        return {
            "course_id": course_id,
            "modules": analysis,
            "problem_modules": problem_modules,
            "summary": {
                "total_modules": len(modules),
                "problem_modules_count": len(problem_modules),
                "highest_drop_off": problem_modules[0] if problem_modules else None
            }
        }

    async def get_cohort_analysis(
        self,
        cohort_type: str = "enrollment_month",  # enrollment_month, enrollment_week, hire_date
        course_id: Optional[int] = None,
        months_back: int = 6,
        store_id: Optional[int] = None,
    ) -> dict:
        """
        Cohort analysis showing retention over time.
        Groups users by when they enrolled and tracks their progress.
        """
        from dateutil.relativedelta import relativedelta

        now = utc_now()
        cohorts = []
        scoped_user_ids = select(User.id)
        if store_id is not None:
            scoped_user_ids = scoped_user_ids.where(User.store_id == store_id)

        for i in range(months_back):
            cohort_start = (now - relativedelta(months=i)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            cohort_end = (cohort_start + relativedelta(months=1))

            cohort_label = cohort_start.strftime("%Y-%m")

            # Users who enrolled in this period
            enrolled_query = select(func.count(func.distinct(CourseProgress.user_id))).where(
                and_(
                    CourseProgress.started_at >= cohort_start,
                    CourseProgress.started_at < cohort_end,
                    CourseProgress.user_id.in_(scoped_user_ids),
                )
            )
            if course_id:
                enrolled_query = enrolled_query.where(CourseProgress.course_id == course_id)

            enrolled = (await self.session.execute(enrolled_query)).scalar() or 0

            if enrolled == 0:
                continue

            # Retention at different points
            retention = {}

            for weeks in [1, 2, 4, 8, 12]:
                check_date = cohort_start + timedelta(weeks=weeks)
                if check_date > now:
                    break

                # Users from cohort who were active after N weeks
                active_query = select(func.count(func.distinct(CourseProgress.user_id))).where(
                    and_(
                        CourseProgress.started_at >= cohort_start,
                        CourseProgress.started_at < cohort_end,
                        CourseProgress.last_accessed_at >= check_date,
                        CourseProgress.user_id.in_(scoped_user_ids),
                    )
                )
                if course_id:
                    active_query = active_query.where(CourseProgress.course_id == course_id)

                active = (await self.session.execute(active_query)).scalar() or 0
                retention[f"week_{weeks}"] = round((active / enrolled * 100) if enrolled > 0 else 0, 1)

            # Completion rate for cohort
            completed_query = select(func.count(func.distinct(CourseProgress.user_id))).where(
                and_(
                    CourseProgress.started_at >= cohort_start,
                    CourseProgress.started_at < cohort_end,
                    CourseProgress.status == ProgressStatus.COMPLETED,
                    CourseProgress.user_id.in_(scoped_user_ids),
                )
            )
            if course_id:
                completed_query = completed_query.where(CourseProgress.course_id == course_id)

            completed = (await self.session.execute(completed_query)).scalar() or 0

            cohorts.append({
                "cohort": cohort_label,
                "cohort_start": cohort_start.isoformat(),
                "enrolled_count": enrolled,
                "completed_count": completed,
                "completion_rate": round((completed / enrolled * 100) if enrolled > 0 else 0, 1),
                "retention": retention
            })

        return {
            "cohort_type": cohort_type,
            "course_id": course_id,
            "store_id": store_id,
            "cohorts": cohorts,
            "summary": {
                "total_cohorts": len(cohorts),
                "avg_completion_rate": round(
                    sum(c["completion_rate"] for c in cohorts) / len(cohorts) if cohorts else 0, 1
                )
            }
        }


class ReportService:
    """Report generation service."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_report_request(
        self,
        data: ReportRequestCreate,
        requested_by: int,
    ) -> ReportRequest:
        """Create report generation request."""
        request = ReportRequest(
            report_type=data.report_type,
            report_format=data.report_format,
            date_from=data.date_from,
            date_to=data.date_to,
            store_id=data.store_id,
            role_id=data.role_id,
            course_id=data.course_id,
            learning_path_id=data.learning_path_id,
            filters_json=json.dumps(data.filters, ensure_ascii=False) if data.filters else None,
            requested_by=requested_by,
        )
        self.session.add(request)
        await self.session.commit()
        await self.session.refresh(request)
        return request

    async def get_report_request(self, request_id: int) -> Optional[ReportRequest]:
        """Get report request by ID."""
        result = await self.session.execute(
            select(ReportRequest).where(ReportRequest.id == request_id)
        )
        return result.scalar_one_or_none()

    async def get_user_reports(
        self,
        user_id: int,
        skip: int = 0,
        limit: int = 20,
    ) -> List[ReportRequest]:
        """Get user's report requests."""
        result = await self.session.execute(
            select(ReportRequest)
            .where(ReportRequest.requested_by == user_id)
            .order_by(ReportRequest.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def generate_report(self, request_id: int) -> ReportRequest:
        """Generate report (background task)."""
        request = await self.get_report_request(request_id)
        if not request:
            raise ValueError("Report request not found")

        request.status = ReportStatus.processing
        request.started_at = utc_now()
        await self.session.commit()

        try:
            # Generate based on type
            if request.report_type == ReportType.course_completion:
                data = await self._generate_course_completion_report(request)
            elif request.report_type == ReportType.user_progress:
                data = await self._generate_user_progress_report(request)
            elif request.report_type == ReportType.overdue:
                data = await self._generate_overdue_report(request)
            else:
                data = []

            # Export to file
            file_url, file_name, file_size = await self._export_to_file(
                data, request.report_format, request.report_type.value
            )

            request.status = ReportStatus.completed
            request.completed_at = utc_now()
            request.file_url = file_url
            request.file_name = file_name
            request.file_size = file_size
            request.row_count = len(data)

        except Exception as e:
            request.status = ReportStatus.failed
            request.error_message = str(e)
            request.completed_at = utc_now()

        await self.session.commit()
        await self.session.refresh(request)
        return request

    async def _generate_course_completion_report(
        self,
        request: ReportRequest,
    ) -> List[Dict[str, Any]]:
        """Generate course completion report."""
        query = (
            select(
                User.id,
                User.employee_code.label("employee_number"),
                User.first_name,
                User.last_name,
                User.phone,
                Store.name_ru.label("store_name"),
                Course.title_ru.label("course_title"),
                CourseProgress.status,
                CourseProgress.progress_percent,
                CourseProgress.score,
                CourseProgress.started_at,
                CourseProgress.completed_at,
            )
            .join(CourseProgress, CourseProgress.user_id == User.id)
            .join(Course, Course.id == CourseProgress.course_id)
            .outerjoin(Store, Store.id == User.store_id)
        )

        if request.store_id:
            query = query.where(User.store_id == request.store_id)
        if request.course_id:
            query = query.where(CourseProgress.course_id == request.course_id)
        if request.date_from:
            query = query.where(CourseProgress.started_at >= datetime.combine(request.date_from, datetime.min.time()))
        if request.date_to:
            query = query.where(CourseProgress.started_at <= datetime.combine(request.date_to, datetime.max.time()))

        result = await self.session.execute(query)
        rows = result.all()

        return [
            {
                "ID сотрудника": row.id,
                "Табельный номер": row.employee_number or "",
                "Имя": row.first_name,
                "Фамилия": row.last_name,
                "Телефон": row.phone,
                "Магазин": row.store_name or "",
                "Курс": row.course_title,
                "Статус": str(row.status) if row.status else "",
                "Прогресс %": row.progress_percent,
                "Оценка": row.score or "",
                "Начат": row.started_at.strftime("%d.%m.%Y %H:%M") if row.started_at else "",
                "Завершен": row.completed_at.strftime("%d.%m.%Y %H:%M") if row.completed_at else "",
            }
            for row in rows
        ]

    async def _generate_user_progress_report(
        self,
        request: ReportRequest,
    ) -> List[Dict[str, Any]]:
        """Generate user progress report."""
        # Similar structure to course completion
        return await self._generate_course_completion_report(request)

    async def _generate_overdue_report(
        self,
        request: ReportRequest,
    ) -> List[Dict[str, Any]]:
        """Generate overdue enrollments report."""
        today = datetime.combine(date.today(), datetime.min.time())

        query = (
            select(
                User.id,
                User.employee_code.label("employee_number"),
                User.first_name,
                User.last_name,
                User.phone,
                Store.name_ru.label("store_name"),
                LearningPath.title_ru.label("path_title"),
                Enrollment.deadline_at,
                Enrollment.progress_percent,
            )
            .join(Enrollment, Enrollment.user_id == User.id)
            .join(LearningPath, LearningPath.id == Enrollment.learning_path_id)
            .outerjoin(Store, Store.id == User.store_id)
            .where(
                Enrollment.status == EnrollmentStatus.IN_PROGRESS,
                Enrollment.deadline_at < today
            )
        )

        if request.store_id:
            query = query.where(User.store_id == request.store_id)

        result = await self.session.execute(query)
        rows = result.all()

        return [
            {
                "ID сотрудника": row.id,
                "Табельный номер": row.employee_number or "",
                "Имя": row.first_name,
                "Фамилия": row.last_name,
                "Телефон": row.phone,
                "Магазин": row.store_name or "",
                "Траектория": row.path_title,
                "Дедлайн": row.deadline_at.strftime("%d.%m.%Y") if row.deadline_at else "",
                "Прогресс %": row.progress_percent,
                "Просрочено дней": (today - row.deadline_at).days if row.deadline_at else 0,
            }
            for row in rows
        ]

    async def _export_to_file(
        self,
        data: List[Dict[str, Any]],
        format: ReportFormat,
        report_name: str,
    ) -> tuple[str, str, int]:
        """Export data to file."""
        # For now, return a placeholder - actual implementation would use
        # openpyxl for XLSX, csv module for CSV, reportlab for PDF
        # and upload to S3/MinIO

        timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
        file_name = f"{report_name}_{timestamp}.{format.value}"

        # TODO: Implement actual file generation and S3 upload
        # For now, return placeholder
        file_url = f"/reports/{file_name}"
        file_size = len(str(data))

        return file_url, file_name, file_size
