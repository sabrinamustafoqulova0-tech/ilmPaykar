"""
Gradebook service - stores academic grades and calculates course summaries.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy import and_, case, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func

from app.activities import ModuleGradeHandler, get_activity_definition, normalize_activity_key
from app.models.course import Course, CourseModule
from app.models.gradebook import (
    DailyGradeEntry,
    DailyGradeEntryHistory,
    GradebookEntry,
    GradeSourceType,
)
from app.models.learning_path import CourseProgress, ModuleProgress, ProgressStatus
from app.models.quiz import Assignment, AssignmentSubmission, Quiz, QuizAttempt
from app.models.user import User
from app.utils.datetime_utils import utc_now


class GradebookService:
    """Service for normalized academic grade storage."""

    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _module_activity_key(module: CourseModule) -> Optional[str]:
        """Resolve canonical activity key for a course module."""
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

    async def upsert_quiz_grade(self, attempt_id: int) -> Optional[GradebookEntry]:
        """Create or update a quiz gradebook entry for a finished graded attempt."""
        result = await self.session.execute(
            select(QuizAttempt, Quiz)
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .where(QuizAttempt.id == attempt_id)
        )
        row = result.one_or_none()
        if not row:
            raise ValueError("Quiz attempt not found")

        attempt, quiz = row
        if quiz.quiz_type != "graded":
            return None

        course_id = await self._get_course_id_for_module(quiz.course_module_id)
        now = attempt.finished_at or utc_now()

        existing = await self._get_existing_entry(
            source_type=GradeSourceType.QUIZ,
            attempt_id=attempt.id,
        )
        current_final = await self._get_current_final_entry(
            user_id=attempt.user_id,
            source_type=GradeSourceType.QUIZ,
            source_id=quiz.id,
            exclude_entry_id=existing.id if existing else None,
        )

        should_be_final = current_final is None or self._beats_final_grade(
            candidate_score=attempt.score_percent,
            candidate_graded_at=now,
            current_score=current_final.score_percent,
            current_graded_at=current_final.graded_at,
        )

        if should_be_final and current_final:
            current_final.is_final = False
            current_final.updated_at = utc_now()
            self.session.add(current_final)

        metadata = {
            "attempt_number": attempt.attempt_number,
            "total_questions": attempt.total_questions,
            "answered_questions": attempt.answered_questions,
            "correct_answers": attempt.correct_answers,
            "time_spent_seconds": attempt.time_spent_seconds,
            "status": attempt.status,
        }

        entry = existing or GradebookEntry(
            user_id=attempt.user_id,
            source_type=GradeSourceType.QUIZ.value,
            source_id=quiz.id,
            attempt_id=attempt.id,
        )
        entry.course_id = course_id
        entry.course_module_id = quiz.course_module_id
        entry.earned_points = attempt.earned_points
        entry.max_points = attempt.total_points
        entry.score_percent = self._normalize_score(
            attempt.score_percent,
            attempt.earned_points,
            attempt.total_points,
        )
        entry.weight = 1.0
        entry.passed = attempt.passed
        entry.is_final = should_be_final
        entry.graded_at = now
        entry.metadata_json = json.dumps(metadata, ensure_ascii=False)
        entry.updated_at = utc_now()
        self.session.add(entry)
        await self.session.flush()

        await self._ensure_course_progress(user_id=attempt.user_id, course_id=course_id)
        await self.recalculate_course_grade(
            user_id=attempt.user_id,
            course_id=course_id,
            commit=False,
        )

        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def upsert_assignment_grade(self, submission_id: int) -> Optional[GradebookEntry]:
        """Create or update an assignment gradebook entry for a graded submission."""
        result = await self.session.execute(
            select(AssignmentSubmission, Assignment)
            .join(Assignment, Assignment.id == AssignmentSubmission.assignment_id)
            .where(AssignmentSubmission.id == submission_id)
        )
        row = result.one_or_none()
        if not row:
            raise ValueError("Assignment submission not found")

        submission, assignment = row
        if submission.status != "graded" or submission.points_earned is None:
            return None

        course_id = await self._get_course_id_for_module(assignment.course_module_id)
        now = submission.graded_at or utc_now()

        existing = await self._get_existing_entry(
            source_type=GradeSourceType.ASSIGNMENT,
            submission_id=submission.id,
        )
        current_final = await self._get_current_final_entry(
            user_id=submission.user_id,
            source_type=GradeSourceType.ASSIGNMENT,
            source_id=assignment.id,
            exclude_entry_id=existing.id if existing else None,
        )

        should_be_final = True
        if current_final and current_final.submission_id:
            current_final_number = await self._get_submission_number(current_final.submission_id)
            should_be_final = (
                current_final_number is None
                or submission.submission_number >= current_final_number
            )

        if should_be_final and current_final:
            current_final.is_final = False
            current_final.updated_at = utc_now()
            self.session.add(current_final)

        metadata = {
            "submission_number": submission.submission_number,
            "assignment_type": assignment.assignment_type,
            "is_late": submission.is_late,
            "days_late": submission.days_late,
        }

        entry = existing or GradebookEntry(
            user_id=submission.user_id,
            source_type=GradeSourceType.ASSIGNMENT.value,
            source_id=assignment.id,
            submission_id=submission.id,
        )
        entry.course_id = course_id
        entry.course_module_id = assignment.course_module_id
        entry.earned_points = submission.points_earned
        entry.max_points = assignment.max_points
        entry.score_percent = self._calculate_percent(
            submission.points_earned,
            assignment.max_points,
        )
        entry.weight = 1.0
        entry.passed = submission.passed
        entry.is_final = should_be_final
        entry.graded_by = submission.graded_by
        entry.graded_at = now
        entry.metadata_json = json.dumps(metadata, ensure_ascii=False)
        entry.updated_at = utc_now()
        self.session.add(entry)
        await self.session.flush()

        await self._ensure_course_progress(user_id=submission.user_id, course_id=course_id)
        await self.recalculate_course_grade(
            user_id=submission.user_id,
            course_id=course_id,
            commit=False,
        )

        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def set_manual_grade(
        self,
        *,
        user_id: int,
        course_id: Optional[int],
        course_module_id: Optional[int],
        score_percent: int,
        graded_by: int,
        source_id: Optional[int] = None,
        passed: Optional[bool] = None,
        weight: float = 1.0,
        metadata: Optional[dict[str, Any]] = None,
    ) -> GradebookEntry:
        """Create a manual gradebook entry."""
        resolved_course_id = course_id
        if course_module_id is not None:
            module_course_id = await self._get_course_id_for_module(course_module_id)
            if module_course_id is None:
                raise ValueError("Course module not found")
            if resolved_course_id is not None and resolved_course_id != module_course_id:
                raise ValueError("course_module_id does not belong to course_id")
            resolved_course_id = module_course_id

        await self._clear_previous_manual_finals(
            user_id=user_id,
            course_id=resolved_course_id,
            course_module_id=course_module_id,
        )

        now = utc_now()
        entry = GradebookEntry(
            user_id=user_id,
            course_id=resolved_course_id,
            course_module_id=course_module_id,
            source_type=GradeSourceType.MANUAL.value,
            source_id=source_id,
            earned_points=score_percent,
            max_points=100,
            score_percent=max(0, min(100, score_percent)),
            weight=weight,
            passed=passed,
            is_final=True,
            graded_by=graded_by,
            graded_at=now,
            metadata_json=json.dumps(metadata or {}, ensure_ascii=False),
        )
        self.session.add(entry)
        await self.session.flush()

        await self._ensure_course_progress(user_id=user_id, course_id=resolved_course_id)
        await self.recalculate_course_grade(
            user_id=user_id,
            course_id=resolved_course_id,
            commit=False,
        )

        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def update_manual_grade(
        self,
        entry_id: int,
        *,
        course_id: Optional[int],
        course_module_id: Optional[int],
        score_percent: int,
        graded_by: int,
        source_id: Optional[int] = None,
        passed: Optional[bool] = None,
        weight: float = 1.0,
        metadata: Optional[dict[str, Any]] = None,
    ) -> GradebookEntry:
        """Update an existing manual gradebook entry."""
        result = await self.session.execute(
            select(GradebookEntry).where(GradebookEntry.id == entry_id)
        )
        entry = result.scalar_one_or_none()
        if entry is None or entry.source_type != GradeSourceType.MANUAL.value:
            raise ValueError("Manual grade not found")

        previous_course_id = entry.course_id
        resolved_course_id = course_id
        if course_module_id is not None:
            module_course_id = await self._get_course_id_for_module(course_module_id)
            if module_course_id is None:
                raise ValueError("Course module not found")
            if resolved_course_id is not None and resolved_course_id != module_course_id:
                raise ValueError("course_module_id does not belong to course_id")
            resolved_course_id = module_course_id

        await self._clear_previous_manual_finals(
            user_id=entry.user_id,
            course_id=resolved_course_id,
            course_module_id=course_module_id,
            exclude_entry_id=entry.id,
        )

        now = utc_now()
        entry.course_id = resolved_course_id
        entry.course_module_id = course_module_id
        entry.source_id = source_id
        entry.earned_points = score_percent
        entry.max_points = 100
        entry.score_percent = max(0, min(100, score_percent))
        entry.weight = weight
        entry.passed = passed
        entry.is_final = True
        entry.graded_by = graded_by
        entry.graded_at = now
        entry.metadata_json = json.dumps(metadata or {}, ensure_ascii=False)
        entry.updated_at = now
        self.session.add(entry)
        await self.session.flush()

        await self._ensure_course_progress(user_id=entry.user_id, course_id=resolved_course_id)
        await self.recalculate_course_grade(
            user_id=entry.user_id,
            course_id=resolved_course_id,
            commit=False,
        )
        if previous_course_id and previous_course_id != resolved_course_id:
            await self.recalculate_course_grade(
                user_id=entry.user_id,
                course_id=previous_course_id,
                commit=False,
            )

        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def set_daily_grade(
        self,
        *,
        user_id: int,
        course_id: int,
        grade_value: int,
        grade_date: date,
        graded_by: int,
        note: Optional[str] = None,
    ) -> DailyGradeEntry:
        """Create or update a learner's daily 1-5 grade for a course."""
        user_exists = await self.session.execute(
            select(User.id).where(User.id == user_id)
        )
        if user_exists.scalar_one_or_none() is None:
            raise ValueError("User not found")

        course_exists = await self.session.execute(
            select(Course.id).where(Course.id == course_id)
        )
        if course_exists.scalar_one_or_none() is None:
            raise ValueError("Course not found")

        result = await self.session.execute(
            select(DailyGradeEntry).where(
                DailyGradeEntry.user_id == user_id,
                DailyGradeEntry.course_id == course_id,
                DailyGradeEntry.grade_date == grade_date,
            )
        )
        entry = result.scalars().first()
        normalized_note = note.strip() if note and note.strip() else None
        now = utc_now()
        action = "created"
        previous_grade_value: Optional[int] = None
        previous_note: Optional[str] = None

        if entry is None:
            entry = DailyGradeEntry(
                user_id=user_id,
                course_id=course_id,
                grade_value=grade_value,
                grade_date=grade_date,
                note=normalized_note,
                graded_by=graded_by,
            )
            self.session.add(entry)
            await self.session.flush()
        else:
            if entry.grade_value == grade_value and entry.note == normalized_note:
                return entry

            action = "updated"
            previous_grade_value = entry.grade_value
            previous_note = entry.note
            entry.grade_value = grade_value
            entry.note = normalized_note
            entry.graded_by = graded_by
            entry.updated_at = now
            self.session.add(entry)
            await self.session.flush()

        history_entry = DailyGradeEntryHistory(
            daily_grade_entry_id=entry.id,
            user_id=user_id,
            course_id=course_id,
            grade_date=grade_date,
            action=action,
            previous_grade_value=previous_grade_value,
            new_grade_value=grade_value,
            previous_note=previous_note,
            new_note=normalized_note,
            changed_by=graded_by,
            changed_at=now,
        )
        self.session.add(history_entry)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def upsert_module_grade(
        self,
        *,
        user_id: int,
        course_module_id: int,
    ) -> Optional[GradebookEntry]:
        """Create or update a gradebook entry for a finalized registry-backed module."""
        result = await self.session.execute(
            select(ModuleProgress, CourseModule)
            .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
            .where(
                ModuleProgress.user_id == user_id,
                ModuleProgress.course_module_id == course_module_id,
            )
        )
        row = result.one_or_none()
        if not row:
            raise ValueError("Module progress not found")

        progress, module = row
        activity_key = self._module_activity_key(module)
        definition = self._get_module_activity_definition(module)
        if definition is None or definition.module_grade_handler is None:
            return None

        status_value = progress.status.value if isinstance(progress.status, ProgressStatus) else progress.status
        if status_value not in {
            ProgressStatus.COMPLETED.value,
            ProgressStatus.FAILED.value,
        }:
            return None

        grade_payload = self._extract_module_grade_payload(progress)
        if grade_payload is None:
            return None

        score_percent, earned_points, max_points, runtime_data = grade_payload
        source_type_map = {
            ModuleGradeHandler.SCORM: GradeSourceType.SCORM,
            ModuleGradeHandler.H5P: GradeSourceType.H5P,
        }
        source_type = source_type_map.get(definition.module_grade_handler)
        if source_type is None:
            return None

        existing = await self._get_existing_module_entry(
            user_id=user_id,
            source_type=source_type,
            course_module_id=course_module_id,
        )

        passed = progress.passed
        if passed is None and module.pass_score is not None:
            passed = score_percent >= module.pass_score
        elif passed is None and status_value == ProgressStatus.FAILED.value:
            passed = False

        metadata = {
            "progress_id": progress.id,
            "activity_key": activity_key,
            "module_type": (
                module.module_type.value
                if hasattr(module.module_type, "value")
                else module.module_type
            ),
            "runtime_status": status_value,
            "raw_score": self._extract_first_numeric(
                runtime_data.get("raw_score"),
                runtime_data.get("reported_score"),
                runtime_data.get("score"),
                runtime_data.get("scoreRaw"),
                self._get_nested_value(runtime_data, "core", "scoreRaw"),
                progress.score,
            ),
            "max_score": self._extract_first_numeric(
                runtime_data.get("max_score"),
                runtime_data.get("score_max"),
                runtime_data.get("scoreMax"),
                self._get_nested_value(runtime_data, "core", "scoreMax"),
            ),
            "progress_percent": progress.progress_percent,
            "attempts": progress.attempts,
        }

        entry = existing or GradebookEntry(
            user_id=user_id,
            course_id=module.course_id,
            course_module_id=module.id,
            source_type=source_type.value,
            source_id=module.id,
        )
        entry.course_id = module.course_id
        entry.course_module_id = module.id
        entry.source_id = module.id
        entry.earned_points = earned_points
        entry.max_points = max_points
        entry.score_percent = score_percent
        entry.weight = 1.0
        entry.passed = passed
        entry.is_final = True
        entry.graded_at = progress.completed_at or progress.updated_at or utc_now()
        entry.metadata_json = json.dumps(metadata, ensure_ascii=False)
        entry.updated_at = utc_now()
        self.session.add(entry)
        await self.session.flush()

        await self._ensure_course_progress(user_id=user_id, course_id=module.course_id)
        await self.recalculate_course_grade(
            user_id=user_id,
            course_id=module.course_id,
            commit=False,
        )

        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def recalculate_course_grade(
        self,
        *,
        user_id: int,
        course_id: Optional[int],
        commit: bool = True,
    ) -> Optional[int]:
        """Recalculate and sync the aggregated course score."""
        if course_id is None:
            return None

        stats_result = await self.session.execute(
            select(
                func.coalesce(func.sum(GradebookEntry.score_percent * GradebookEntry.weight), 0.0),
                func.coalesce(func.sum(GradebookEntry.weight), 0.0),
            )
            .where(
                GradebookEntry.user_id == user_id,
                GradebookEntry.course_id == course_id,
                GradebookEntry.is_final == True,
            )
        )
        weighted_sum, total_weight = stats_result.one()
        score = None
        if total_weight and total_weight > 0:
            score = int(round(float(weighted_sum) / float(total_weight)))

        progress_result = await self.session.execute(
            select(CourseProgress).where(
                CourseProgress.user_id == user_id,
                CourseProgress.course_id == course_id,
            )
        )
        course_progress_records = list(progress_result.scalars().all())
        for progress in course_progress_records:
            progress.score = score
            progress.updated_at = utc_now()
            self.session.add(progress)

        if commit:
            await self.session.commit()
        return score

    async def get_user_gradebook(
        self,
        *,
        user_id: int,
        course_id: Optional[int] = None,
        final_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[GradebookEntry]:
        """Get gradebook entries for a user."""
        query = select(GradebookEntry).where(GradebookEntry.user_id == user_id)
        if course_id is not None:
            query = query.where(GradebookEntry.course_id == course_id)
        if final_only:
            query = query.where(GradebookEntry.is_final == True)

        query = query.order_by(GradebookEntry.graded_at.desc()).offset(offset).limit(limit)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_user_grade_summary(
        self,
        *,
        user_id: int,
        course_id: Optional[int] = None,
    ) -> dict[str, Any]:
        """Get an aggregated learner grade summary."""
        summaries = await self.get_user_grade_summaries(
            user_ids=[user_id],
            course_id=course_id,
        )
        if summaries:
            summary = dict(summaries[0])
            summary.pop("user_id", None)
            return summary
        return {
            "average_score": None,
            "courses_with_grade": 0,
            "graded_items_count": 0,
            "final_entries_count": 0,
        }

    async def get_user_grade_summaries(
        self,
        *,
        user_ids: list[int],
        course_id: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """Get aggregated grade summaries for multiple learners."""
        ordered_user_ids = list(dict.fromkeys(user_id for user_id in user_ids if user_id))
        if not ordered_user_ids:
            return []

        summaries = {
            user_id: {
                "user_id": user_id,
                "average_score": None,
                "courses_with_grade": 0,
                "graded_items_count": 0,
                "final_entries_count": 0,
            }
            for user_id in ordered_user_ids
        }

        progress_query = (
            select(
                CourseProgress.user_id.label("user_id"),
                func.avg(CourseProgress.score).label("average_score"),
                func.count(func.distinct(CourseProgress.course_id)).label("courses_with_grade"),
            )
            .where(
                CourseProgress.user_id.in_(ordered_user_ids),
                CourseProgress.score.is_not(None),
            )
            .group_by(CourseProgress.user_id)
        )
        if course_id is not None:
            progress_query = progress_query.where(CourseProgress.course_id == course_id)

        progress_result = await self.session.execute(progress_query)
        for row in progress_result.all():
            summaries[row.user_id]["average_score"] = (
                round(float(row.average_score), 1) if row.average_score is not None else None
            )
            summaries[row.user_id]["courses_with_grade"] = int(row.courses_with_grade or 0)

        entries_query = (
            select(
                GradebookEntry.user_id.label("user_id"),
                func.count(GradebookEntry.id).label("graded_items_count"),
                func.count(GradebookEntry.id)
                .filter(GradebookEntry.is_final == True)
                .label("final_entries_count"),
            )
            .where(GradebookEntry.user_id.in_(ordered_user_ids))
            .group_by(GradebookEntry.user_id)
        )
        if course_id is not None:
            entries_query = entries_query.where(GradebookEntry.course_id == course_id)

        entries_result = await self.session.execute(entries_query)
        for row in entries_result.all():
            summaries[row.user_id]["graded_items_count"] = int(row.graded_items_count or 0)
            summaries[row.user_id]["final_entries_count"] = int(row.final_entries_count or 0)

        return [summaries[user_id] for user_id in ordered_user_ids]

    async def get_user_course_grades(
        self,
        *,
        user_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Get per-course academic grades for a learner."""
        from app.models.course import Course

        grade_stats = (
            select(
                GradebookEntry.course_id.label("course_id"),
                func.count(GradebookEntry.id)
                .filter(GradebookEntry.is_final == True)
                .label("graded_items_count"),
                func.max(GradebookEntry.graded_at).label("last_graded_at"),
            )
            .where(
                GradebookEntry.user_id == user_id,
                GradebookEntry.course_id.is_not(None),
            )
            .group_by(GradebookEntry.course_id)
            .subquery()
        )

        query = (
            select(CourseProgress, Course, grade_stats.c.graded_items_count, grade_stats.c.last_graded_at)
            .join(Course, Course.id == CourseProgress.course_id)
            .outerjoin(grade_stats, grade_stats.c.course_id == CourseProgress.course_id)
            .where(CourseProgress.user_id == user_id)
            .order_by(
                case((CourseProgress.score.is_(None), 1), else_=0),
                CourseProgress.score.desc(),
                CourseProgress.updated_at.desc(),
            )
            .offset(offset)
            .limit(limit)
        )

        result = await self.session.execute(query)
        rows = result.all()

        items: list[dict[str, Any]] = []
        for progress, course, graded_items_count, last_graded_at in rows:
            items.append(
                {
                    "course_id": progress.course_id,
                    "course_title_ru": course.title_ru,
                    "course_title_tj": course.title_tj,
                    "course_cover_url": course.cover_url,
                    "status": progress.status.value if hasattr(progress.status, "value") else progress.status,
                    "progress_percent": progress.progress_percent,
                    "completed_modules": progress.completed_modules,
                    "total_modules": progress.total_modules,
                    "score": progress.score,
                    "passed": progress.passed,
                    "started_at": progress.started_at,
                    "completed_at": progress.completed_at,
                    "graded_items_count": int(graded_items_count or 0),
                    "last_graded_at": last_graded_at,
                }
            )

        return items

    async def get_user_daily_grade_report(
        self,
        *,
        user_id: int,
        target_date: date,
        course_id: Optional[int] = None,
        only_days_with_activity: bool = False,
        only_days_with_grades: bool = False,
        available_dates_limit: int = 90,
    ) -> dict[str, Any]:
        """Get daily learner grades and course activity for one calendar day."""
        day_start = datetime.combine(target_date, datetime.min.time())
        day_end = day_start + timedelta(days=1)
        progress_by_course = await self._get_course_progress_map(
            user_id=user_id,
            course_id=course_id,
        )
        daily_grades = await self._get_daily_grades(
            user_id=user_id,
            target_date=target_date,
            course_id=course_id,
        )
        active_courses = await self._get_daily_course_activity(
            user_id=user_id,
            course_id=course_id,
            day_start=day_start,
            day_end=day_end,
            progress_by_course=progress_by_course,
        )
        available_dates = await self._get_available_daily_report_dates(
            user_id=user_id,
            course_id=course_id,
            only_days_with_activity=only_days_with_activity,
            only_days_with_grades=only_days_with_grades,
            limit=available_dates_limit,
        )

        return {
            "user_id": user_id,
            "date": target_date,
            "had_course_activity": bool(active_courses),
            "daily_grades": daily_grades,
            "active_courses": active_courses,
            "available_dates": available_dates,
        }

    async def _get_daily_grades(
        self,
        *,
        user_id: int,
        target_date: date,
        course_id: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        grades_query = (
            select(DailyGradeEntry, Course)
            .join(Course, Course.id == DailyGradeEntry.course_id)
            .where(
                DailyGradeEntry.user_id == user_id,
                DailyGradeEntry.grade_date == target_date,
            )
            .order_by(Course.title_ru.asc(), DailyGradeEntry.id.desc())
        )
        if course_id is not None:
            grades_query = grades_query.where(DailyGradeEntry.course_id == course_id)

        grades_result = await self.session.execute(grades_query)
        rows = grades_result.all()
        if not rows:
            return []

        entry_ids = [entry.id for entry, _course in rows]
        histories_result = await self.session.execute(
            select(DailyGradeEntryHistory)
            .where(DailyGradeEntryHistory.daily_grade_entry_id.in_(entry_ids))
            .order_by(
                DailyGradeEntryHistory.changed_at.desc(),
                DailyGradeEntryHistory.id.desc(),
            )
        )
        histories = list(histories_result.scalars().all())

        actor_ids = {
            entry.graded_by
            for entry, _course in rows
        }
        actor_ids.update(history.changed_by for history in histories)
        actor_names = await self._get_user_display_names(actor_ids)

        history_by_entry_id: dict[int, list[dict[str, Any]]] = {}
        for history in histories:
            history_by_entry_id.setdefault(history.daily_grade_entry_id, []).append(
                {
                    "id": history.id,
                    "daily_grade_entry_id": history.daily_grade_entry_id,
                    "action": history.action,
                    "previous_grade_value": history.previous_grade_value,
                    "new_grade_value": history.new_grade_value,
                    "previous_note": history.previous_note,
                    "new_note": history.new_note,
                    "changed_by": history.changed_by,
                    "changed_by_name": actor_names.get(history.changed_by),
                    "changed_at": history.changed_at,
                }
            )

        return [
            {
                "id": entry.id,
                "user_id": entry.user_id,
                "course_id": entry.course_id,
                "course_title_ru": course.title_ru,
                "course_title_tj": course.title_tj,
                "grade_value": entry.grade_value,
                "grade_date": entry.grade_date,
                "note": entry.note,
                "graded_by": entry.graded_by,
                "graded_by_name": actor_names.get(entry.graded_by),
                "created_at": entry.created_at,
                "updated_at": entry.updated_at,
                "history": history_by_entry_id.get(entry.id, []),
            }
            for entry, course in rows
        ]

    async def _get_course_progress_map(
        self,
        *,
        user_id: int,
        course_id: Optional[int] = None,
    ) -> dict[int, CourseProgress]:
        query = select(CourseProgress).where(CourseProgress.user_id == user_id)
        if course_id is not None:
            query = query.where(CourseProgress.course_id == course_id)

        result = await self.session.execute(query)
        return {
            progress.course_id: progress
            for progress in result.scalars().all()
        }

    async def _get_daily_course_activity(
        self,
        *,
        user_id: int,
        course_id: Optional[int],
        day_start: datetime,
        day_end: datetime,
        progress_by_course: dict[int, CourseProgress],
    ) -> list[dict[str, Any]]:
        activity_buckets: dict[int, dict[str, Any]] = {}

        course_activity_condition = or_(
            self._moment_between(CourseProgress.started_at, day_start, day_end),
            self._moment_between(CourseProgress.completed_at, day_start, day_end),
            self._moment_between(CourseProgress.last_accessed_at, day_start, day_end),
        )
        course_activity_query = (
            select(CourseProgress, Course)
            .join(Course, Course.id == CourseProgress.course_id)
            .where(
                CourseProgress.user_id == user_id,
                course_activity_condition,
            )
            .order_by(Course.title_ru.asc(), CourseProgress.id.desc())
        )
        if course_id is not None:
            course_activity_query = course_activity_query.where(CourseProgress.course_id == course_id)

        course_activity_result = await self.session.execute(course_activity_query)
        for progress, course in course_activity_result.all():
            bucket = self._ensure_daily_course_bucket(
                activity_buckets,
                course=course,
                progress=progress_by_course.get(course.id) or progress,
            )
            if self._is_moment_in_range(progress.started_at, day_start, day_end):
                self._append_daily_course_event(
                    bucket,
                    event_type="course_started",
                    title_ru="Начал курс",
                    title_tj="Курсро оғоз кард",
                    description_ru=course.title_ru,
                    description_tj=course.title_tj,
                    happened_at=progress.started_at,
                )
            if self._is_moment_in_range(progress.completed_at, day_start, day_end):
                self._append_daily_course_event(
                    bucket,
                    event_type="course_completed",
                    title_ru="Завершил курс",
                    title_tj="Курсро анҷом дод",
                    description_ru=course.title_ru,
                    description_tj=course.title_tj,
                    happened_at=progress.completed_at,
                )
            if (
                self._is_moment_in_range(progress.last_accessed_at, day_start, day_end)
                and progress.last_accessed_at not in {progress.started_at, progress.completed_at}
            ):
                self._append_daily_course_event(
                    bucket,
                    event_type="course_accessed",
                    title_ru="Открыл курс",
                    title_tj="Курсро кушод",
                    description_ru=course.title_ru,
                    description_tj=course.title_tj,
                    happened_at=progress.last_accessed_at,
                )

        module_activity_condition = or_(
            self._moment_between(ModuleProgress.started_at, day_start, day_end),
            self._moment_between(ModuleProgress.completed_at, day_start, day_end),
            self._moment_between(ModuleProgress.last_accessed_at, day_start, day_end),
        )
        module_activity_query = (
            select(ModuleProgress, CourseModule, Course)
            .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
            .join(Course, Course.id == CourseModule.course_id)
            .where(
                ModuleProgress.user_id == user_id,
                module_activity_condition,
            )
            .order_by(Course.title_ru.asc(), CourseModule.sort_order.asc(), ModuleProgress.id.desc())
        )
        if course_id is not None:
            module_activity_query = module_activity_query.where(Course.id == course_id)

        module_activity_result = await self.session.execute(module_activity_query)
        for progress, module, course in module_activity_result.all():
            bucket = self._ensure_daily_course_bucket(
                activity_buckets,
                course=course,
                progress=progress_by_course.get(course.id),
            )
            module_kind_ru, module_kind_tj = self._module_kind_labels(module.module_type)
            module_detail_ru = f"{module.title_ru} · {module_kind_ru}"
            module_detail_tj = f"{module.title_tj} · {module_kind_tj}"

            if self._is_moment_in_range(progress.started_at, day_start, day_end):
                self._append_daily_course_event(
                    bucket,
                    event_type="module_started",
                    title_ru="Начал модуль",
                    title_tj="Модулро оғоз кард",
                    description_ru=module_detail_ru,
                    description_tj=module_detail_tj,
                    happened_at=progress.started_at,
                    course_module_id=module.id,
                )
            if self._is_moment_in_range(progress.completed_at, day_start, day_end):
                self._append_daily_course_event(
                    bucket,
                    event_type="module_completed",
                    title_ru="Завершил модуль",
                    title_tj="Модулро анҷом дод",
                    description_ru=module_detail_ru,
                    description_tj=module_detail_tj,
                    happened_at=progress.completed_at,
                    course_module_id=module.id,
                )
            if (
                self._is_moment_in_range(progress.last_accessed_at, day_start, day_end)
                and progress.last_accessed_at not in {progress.started_at, progress.completed_at}
            ):
                self._append_daily_course_event(
                    bucket,
                    event_type="module_accessed",
                    title_ru="Продолжил модуль",
                    title_tj="Модулро идома дод",
                    description_ru=module_detail_ru,
                    description_tj=module_detail_tj,
                    happened_at=progress.last_accessed_at,
                    course_module_id=module.id,
                )

        quiz_activity_condition = or_(
            self._moment_between(QuizAttempt.started_at, day_start, day_end),
            self._moment_between(QuizAttempt.finished_at, day_start, day_end),
        )
        quiz_activity_query = (
            select(QuizAttempt, Quiz, CourseModule, Course)
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .join(Course, Course.id == CourseModule.course_id)
            .where(
                QuizAttempt.user_id == user_id,
                quiz_activity_condition,
            )
            .order_by(Course.title_ru.asc(), QuizAttempt.id.desc())
        )
        if course_id is not None:
            quiz_activity_query = quiz_activity_query.where(Course.id == course_id)

        quiz_activity_result = await self.session.execute(quiz_activity_query)
        for attempt, quiz, module, course in quiz_activity_result.all():
            bucket = self._ensure_daily_course_bucket(
                activity_buckets,
                course=course,
                progress=progress_by_course.get(course.id),
            )
            attempt_suffix_ru = f"{quiz.title_ru} · попытка №{attempt.attempt_number}"
            attempt_suffix_tj = f"{quiz.title_tj} · кӯшиши №{attempt.attempt_number}"

            if self._is_moment_in_range(attempt.finished_at, day_start, day_end):
                score_ru = f"{attempt_suffix_ru} · {attempt.score_percent}%"
                score_tj = f"{attempt_suffix_tj} · {attempt.score_percent}%"
                self._append_daily_course_event(
                    bucket,
                    event_type="quiz_attempt_finished",
                    title_ru="Завершил попытку теста",
                    title_tj="Кӯшиши тестро анҷом дод",
                    description_ru=score_ru,
                    description_tj=score_tj,
                    happened_at=attempt.finished_at,
                    course_module_id=module.id,
                )
            elif self._is_moment_in_range(attempt.started_at, day_start, day_end):
                self._append_daily_course_event(
                    bucket,
                    event_type="quiz_attempt_started",
                    title_ru="Начал попытку теста",
                    title_tj="Кӯшиши тестро оғоз кард",
                    description_ru=attempt_suffix_ru,
                    description_tj=attempt_suffix_tj,
                    happened_at=attempt.started_at,
                    course_module_id=module.id,
                )

        assignment_activity_query = (
            select(AssignmentSubmission, Assignment, CourseModule, Course)
            .join(Assignment, Assignment.id == AssignmentSubmission.assignment_id)
            .join(CourseModule, CourseModule.id == Assignment.course_module_id)
            .join(Course, Course.id == CourseModule.course_id)
            .where(
                AssignmentSubmission.user_id == user_id,
                self._moment_between(AssignmentSubmission.submitted_at, day_start, day_end),
            )
            .order_by(Course.title_ru.asc(), AssignmentSubmission.id.desc())
        )
        if course_id is not None:
            assignment_activity_query = assignment_activity_query.where(Course.id == course_id)

        assignment_activity_result = await self.session.execute(assignment_activity_query)
        for submission, assignment, module, course in assignment_activity_result.all():
            bucket = self._ensure_daily_course_bucket(
                activity_buckets,
                course=course,
                progress=progress_by_course.get(course.id),
            )
            description_ru = f"{assignment.title_ru} · отправка №{submission.submission_number}"
            description_tj = f"{assignment.title_tj} · ирсоли №{submission.submission_number}"
            self._append_daily_course_event(
                bucket,
                event_type="assignment_submitted",
                title_ru="Сдал задание",
                title_tj="Вазифаро супорид",
                description_ru=description_ru,
                description_tj=description_tj,
                happened_at=submission.submitted_at,
                course_module_id=module.id,
            )

        active_courses = list(activity_buckets.values())
        for item in active_courses:
            item["events"].sort(
                key=lambda event: (event["happened_at"], event["event_type"]),
                reverse=True,
            )
            item["activity_count"] = len(item["events"])

        active_courses.sort(
            key=lambda item: (
                item["events"][0]["happened_at"] if item["events"] else datetime.min,
                item["course_id"],
            ),
            reverse=True,
        )
        return active_courses

    async def _get_available_daily_report_dates(
        self,
        *,
        user_id: int,
        course_id: Optional[int],
        only_days_with_activity: bool,
        only_days_with_grades: bool,
        limit: int,
    ) -> list[dict[str, Any]]:
        activity_counts: dict[date, int] = {}
        grade_counts: dict[date, int] = {}

        grade_dates_query = select(DailyGradeEntry.grade_date).where(
            DailyGradeEntry.user_id == user_id
        )
        if course_id is not None:
            grade_dates_query = grade_dates_query.where(DailyGradeEntry.course_id == course_id)
        grade_dates_result = await self.session.execute(grade_dates_query)
        for grade_date in grade_dates_result.scalars().all():
            grade_counts[grade_date] = grade_counts.get(grade_date, 0) + 1

        course_progress_query = (
            select(
                CourseProgress.started_at,
                CourseProgress.completed_at,
                CourseProgress.last_accessed_at,
            )
            .where(CourseProgress.user_id == user_id)
        )
        if course_id is not None:
            course_progress_query = course_progress_query.where(CourseProgress.course_id == course_id)
        course_progress_result = await self.session.execute(course_progress_query)
        for started_at, completed_at, last_accessed_at in course_progress_result.all():
            self._increment_date_counter(activity_counts, started_at)
            self._increment_date_counter(activity_counts, completed_at)
            self._increment_date_counter(activity_counts, last_accessed_at)

        module_progress_query = (
            select(
                ModuleProgress.started_at,
                ModuleProgress.completed_at,
                ModuleProgress.last_accessed_at,
            )
            .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
            .where(ModuleProgress.user_id == user_id)
        )
        if course_id is not None:
            module_progress_query = module_progress_query.where(CourseModule.course_id == course_id)
        module_progress_result = await self.session.execute(module_progress_query)
        for started_at, completed_at, last_accessed_at in module_progress_result.all():
            self._increment_date_counter(activity_counts, started_at)
            self._increment_date_counter(activity_counts, completed_at)
            self._increment_date_counter(activity_counts, last_accessed_at)

        quiz_attempt_dates_query = (
            select(QuizAttempt.started_at, QuizAttempt.finished_at)
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .where(QuizAttempt.user_id == user_id)
        )
        if course_id is not None:
            quiz_attempt_dates_query = quiz_attempt_dates_query.where(CourseModule.course_id == course_id)
        quiz_attempt_dates_result = await self.session.execute(quiz_attempt_dates_query)
        for started_at, finished_at in quiz_attempt_dates_result.all():
            self._increment_date_counter(activity_counts, started_at)
            self._increment_date_counter(activity_counts, finished_at)

        assignment_dates_query = (
            select(AssignmentSubmission.submitted_at)
            .join(Assignment, Assignment.id == AssignmentSubmission.assignment_id)
            .join(CourseModule, CourseModule.id == Assignment.course_module_id)
            .where(AssignmentSubmission.user_id == user_id)
        )
        if course_id is not None:
            assignment_dates_query = assignment_dates_query.where(CourseModule.course_id == course_id)
        assignment_dates_result = await self.session.execute(assignment_dates_query)
        for submitted_at in assignment_dates_result.scalars().all():
            self._increment_date_counter(activity_counts, submitted_at)

        candidate_dates = sorted(
            set(activity_counts).union(grade_counts),
            reverse=True,
        )

        items: list[dict[str, Any]] = []
        for current_date in candidate_dates:
            has_course_activity = activity_counts.get(current_date, 0) > 0
            has_daily_grades = grade_counts.get(current_date, 0) > 0

            if only_days_with_activity and not has_course_activity:
                continue
            if only_days_with_grades and not has_daily_grades:
                continue

            items.append(
                {
                    "date": current_date,
                    "has_course_activity": has_course_activity,
                    "has_daily_grades": has_daily_grades,
                    "activity_count": int(activity_counts.get(current_date, 0)),
                    "grade_count": int(grade_counts.get(current_date, 0)),
                }
            )
            if len(items) >= limit:
                break

        return items

    async def _get_user_display_names(
        self,
        user_ids: set[int] | list[int],
    ) -> dict[int, str]:
        normalized_ids = [
            user_id
            for user_id in dict.fromkeys(user_ids)
            if user_id
        ]
        if not normalized_ids:
            return {}

        result = await self.session.execute(
            select(User).where(User.id.in_(normalized_ids))
        )
        return {
            user.id: user.get_display_name()
            for user in result.scalars().all()
        }

    def _ensure_daily_course_bucket(
        self,
        buckets: dict[int, dict[str, Any]],
        *,
        course: Course,
        progress: Optional[CourseProgress],
    ) -> dict[str, Any]:
        existing = buckets.get(course.id)
        if existing is not None:
            return existing

        bucket = {
            "course_id": course.id,
            "course_title_ru": course.title_ru,
            "course_title_tj": course.title_tj,
            "status": (
                progress.status.value
                if progress is not None and hasattr(progress.status, "value")
                else progress.status
                if progress is not None
                else ProgressStatus.NOT_STARTED.value
            ),
            "progress_percent": progress.progress_percent if progress is not None else 0,
            "started_at": progress.started_at if progress is not None else None,
            "completed_at": progress.completed_at if progress is not None else None,
            "last_accessed_at": progress.last_accessed_at if progress is not None else None,
            "activity_count": 0,
            "events": [],
        }
        buckets[course.id] = bucket
        return bucket

    def _append_daily_course_event(
        self,
        bucket: dict[str, Any],
        *,
        event_type: str,
        title_ru: str,
        title_tj: str,
        description_ru: Optional[str],
        description_tj: Optional[str],
        happened_at: Optional[datetime],
        course_module_id: Optional[int] = None,
    ) -> None:
        if happened_at is None:
            return

        bucket["events"].append(
            {
                "event_type": event_type,
                "title_ru": title_ru,
                "title_tj": title_tj,
                "description_ru": description_ru,
                "description_tj": description_tj,
                "happened_at": happened_at,
                "course_id": bucket["course_id"],
                "course_module_id": course_module_id,
            }
        )

    @staticmethod
    def _moment_between(column: Any, day_start: datetime, day_end: datetime):
        return and_(
            column.is_not(None),
            column >= day_start,
            column < day_end,
        )

    @staticmethod
    def _is_moment_in_range(
        moment: Optional[datetime],
        day_start: datetime,
        day_end: datetime,
    ) -> bool:
        return bool(moment and day_start <= moment < day_end)

    @staticmethod
    def _increment_date_counter(
        counter: dict[date, int],
        moment: Optional[datetime],
    ) -> None:
        if moment is None:
            return
        moment_date = moment.date()
        counter[moment_date] = counter.get(moment_date, 0) + 1

    @staticmethod
    def _module_kind_labels(module_type: Any) -> tuple[str, str]:
        value = module_type.value if hasattr(module_type, "value") else str(module_type)
        labels = {
            "video": ("видео", "видео"),
            "scorm": ("SCORM", "SCORM"),
            "h5p": ("H5P", "H5P"),
            "quiz": ("тест", "тест"),
            "survey": ("опрос", "пурсиш"),
            "assignment": ("задание", "вазифа"),
            "text": ("текст", "матн"),
            "file": ("файл", "файл"),
        }
        return labels.get(value, ("модуль", "модул"))

    async def get_course_gradebook(
        self,
        *,
        course_id: int,
        limit: int = 100,
        offset: int = 0,
        sort_by: str = "recent",
    ) -> list[dict[str, Any]]:
        """Get per-user gradebook summary for a course."""
        from app.models.store import Store
        from app.models.user import UserProfile

        grade_stats = (
            select(
                GradebookEntry.user_id.label("user_id"),
                func.count(GradebookEntry.id)
                .filter(GradebookEntry.is_final == True)
                .label("graded_items_count"),
                func.max(GradebookEntry.graded_at).label("last_graded_at"),
            )
            .where(GradebookEntry.course_id == course_id)
            .group_by(GradebookEntry.user_id)
            .subquery()
        )

        query = (
            select(
                CourseProgress,
                User,
                Store.name_ru,
                UserProfile.avatar_url,
                grade_stats.c.graded_items_count,
                grade_stats.c.last_graded_at,
            )
            .join(User, User.id == CourseProgress.user_id)
            .outerjoin(Store, Store.id == User.store_id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id)
            .outerjoin(grade_stats, grade_stats.c.user_id == CourseProgress.user_id)
            .where(CourseProgress.course_id == course_id)
        )

        if sort_by == "score":
            query = query.order_by(
                case((CourseProgress.score.is_(None), 1), else_=0),
                CourseProgress.score.desc(),
                CourseProgress.progress_percent.desc(),
                grade_stats.c.graded_items_count.desc(),
                grade_stats.c.last_graded_at.asc(),
                User.id.asc(),
            )
        else:
            query = query.order_by(
                CourseProgress.last_accessed_at.desc(),
                CourseProgress.updated_at.desc(),
                User.id.asc(),
            )

        query = query.offset(offset).limit(limit)
        result = await self.session.execute(query)
        rows = result.all()

        items: list[dict[str, Any]] = []
        for progress, user, store_name, avatar_url, graded_items_count, last_graded_at in rows:
            items.append(
                {
                    "progress_id": progress.id,
                    "user_id": user.id,
                    "user_name": user.get_display_name(),
                    "avatar_url": avatar_url,
                    "store_id": user.store_id,
                    "store_name": store_name,
                    "status": progress.status.value if hasattr(progress.status, "value") else progress.status,
                    "progress_percent": progress.progress_percent,
                    "score": progress.score,
                    "passed": progress.passed,
                    "graded_items_count": int(graded_items_count or 0),
                    "last_graded_at": last_graded_at,
                    "started_at": progress.started_at,
                    "completed_at": progress.completed_at,
                    "last_accessed_at": progress.last_accessed_at,
                }
            )
        return items

    async def get_academic_leaderboard(
        self,
        *,
        scope: str = "global",
        scope_id: Optional[int] = None,
        period: str = "all_time",
        course_id: Optional[int] = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Build a leaderboard based on synced course scores."""
        start_date = self._resolve_period_start(period)
        grade_stats = (
            select(
                GradebookEntry.user_id.label("user_id"),
                func.count(GradebookEntry.id)
                .filter(GradebookEntry.is_final == True)
                .label("graded_items_count"),
                func.max(GradebookEntry.graded_at).label("last_graded_at"),
            )
            .where(GradebookEntry.is_final == True)
        )
        if course_id is not None:
            grade_stats = grade_stats.where(GradebookEntry.course_id == course_id)
        if start_date:
            grade_stats = grade_stats.where(GradebookEntry.graded_at >= start_date)
        grade_stats = grade_stats.group_by(GradebookEntry.user_id).subquery()

        average_score_expr = (
            func.max(CourseProgress.score)
            if course_id is not None
            else func.avg(CourseProgress.score)
        )
        completed_courses_expr = func.count(func.distinct(CourseProgress.course_id))
        graded_items_count_expr = func.coalesce(grade_stats.c.graded_items_count, 0)
        last_graded_at_expr = func.coalesce(
            grade_stats.c.last_graded_at,
            func.max(CourseProgress.updated_at),
        )

        query = (
            select(
                CourseProgress.user_id,
                average_score_expr.label("average_score"),
                completed_courses_expr.label("completed_courses"),
                graded_items_count_expr.label("graded_items_count"),
                last_graded_at_expr.label("last_graded_at"),
            )
            .outerjoin(grade_stats, grade_stats.c.user_id == CourseProgress.user_id)
            .where(CourseProgress.score.is_not(None))
        )

        if course_id is not None:
            query = query.where(CourseProgress.course_id == course_id)
        if start_date:
            query = query.where(CourseProgress.updated_at >= start_date)

        if scope == "store" and scope_id:
            query = query.join(User, User.id == CourseProgress.user_id)
            query = query.where(User.store_id == scope_id)

        query = (
            query.group_by(
                CourseProgress.user_id,
                grade_stats.c.graded_items_count,
                grade_stats.c.last_graded_at,
            )
            .order_by(
                average_score_expr.desc(),
                completed_courses_expr.desc(),
                graded_items_count_expr.desc(),
                last_graded_at_expr.asc(),
                CourseProgress.user_id.asc(),
            )
            .limit(limit)
        )

        result = await self.session.execute(query)
        rows = result.all()
        if not rows:
            return []

        user_ids = [row.user_id for row in rows]
        users_result = await self.session.execute(
            select(User).where(User.id.in_(user_ids))
        )
        users = {user.id: user for user in users_result.scalars().all()}

        stores: dict[int, str] = {}
        store_ids = {user.store_id for user in users.values() if user.store_id}
        if store_ids:
            from app.models.store import Store

            stores_result = await self.session.execute(
                select(Store).where(Store.id.in_(store_ids))
            )
            stores = {store.id: store.name_ru for store in stores_result.scalars().all()}

        leaderboard: list[dict[str, Any]] = []
        for rank, row in enumerate(rows, start=1):
            user = users.get(row.user_id)
            leaderboard.append(
                {
                    "rank": rank,
                    "user_id": row.user_id,
                    "user_name": user.full_name if user else "Unknown",
                    "store_id": user.store_id if user else None,
                    "store_name": stores.get(user.store_id) if user and user.store_id else None,
                    "average_score": round(float(row.average_score or 0), 1),
                    "completed_courses": int(row.completed_courses or 0),
                    "graded_items_count": int(row.graded_items_count or 0),
                    "last_graded_at": row.last_graded_at,
                }
            )
        return leaderboard

    async def _get_course_id_for_module(self, course_module_id: Optional[int]) -> Optional[int]:
        if course_module_id is None:
            return None

        result = await self.session.execute(
            select(CourseModule.course_id).where(CourseModule.id == course_module_id)
        )
        return result.scalar_one_or_none()

    async def _get_existing_entry(
        self,
        *,
        source_type: GradeSourceType,
        attempt_id: Optional[int] = None,
        submission_id: Optional[int] = None,
    ) -> Optional[GradebookEntry]:
        query = select(GradebookEntry).where(GradebookEntry.source_type == source_type.value)
        if attempt_id is not None:
            query = query.where(GradebookEntry.attempt_id == attempt_id)
        if submission_id is not None:
            query = query.where(GradebookEntry.submission_id == submission_id)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def _get_current_final_entry(
        self,
        *,
        user_id: int,
        source_type: GradeSourceType,
        source_id: Optional[int],
        exclude_entry_id: Optional[int] = None,
    ) -> Optional[GradebookEntry]:
        query = (
            select(GradebookEntry)
            .where(
                GradebookEntry.user_id == user_id,
                GradebookEntry.source_type == source_type.value,
                GradebookEntry.source_id == source_id,
                GradebookEntry.is_final == True,
            )
            .order_by(GradebookEntry.graded_at.desc(), GradebookEntry.id.desc())
        )
        if exclude_entry_id is not None:
            query = query.where(GradebookEntry.id != exclude_entry_id)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def _clear_previous_manual_finals(
        self,
        *,
        user_id: int,
        course_id: Optional[int],
        course_module_id: Optional[int],
        exclude_entry_id: Optional[int] = None,
    ) -> None:
        query = select(GradebookEntry).where(
            GradebookEntry.user_id == user_id,
            GradebookEntry.source_type == GradeSourceType.MANUAL.value,
            GradebookEntry.is_final == True,
        )
        if course_id is None:
            query = query.where(GradebookEntry.course_id.is_(None))
        else:
            query = query.where(GradebookEntry.course_id == course_id)

        if course_module_id is None:
            query = query.where(GradebookEntry.course_module_id.is_(None))
        else:
            query = query.where(GradebookEntry.course_module_id == course_module_id)

        if exclude_entry_id is not None:
            query = query.where(GradebookEntry.id != exclude_entry_id)

        result = await self.session.execute(query)
        for entry in result.scalars().all():
            entry.is_final = False
            entry.updated_at = utc_now()
            self.session.add(entry)

    async def _get_existing_module_entry(
        self,
        *,
        user_id: int,
        source_type: GradeSourceType,
        course_module_id: int,
    ) -> Optional[GradebookEntry]:
        result = await self.session.execute(
            select(GradebookEntry).where(
                GradebookEntry.user_id == user_id,
                GradebookEntry.source_type == source_type.value,
                GradebookEntry.course_module_id == course_module_id,
            )
        )
        return result.scalars().first()

    async def _get_submission_number(self, submission_id: int) -> Optional[int]:
        result = await self.session.execute(
            select(AssignmentSubmission.submission_number).where(
                AssignmentSubmission.id == submission_id
            )
        )
        return result.scalar_one_or_none()

    @staticmethod
    def _beats_final_grade(
        *,
        candidate_score: int,
        candidate_graded_at: datetime,
        current_score: int,
        current_graded_at: datetime,
    ) -> bool:
        if candidate_score != current_score:
            return candidate_score > current_score
        return candidate_graded_at >= current_graded_at

    @staticmethod
    def _calculate_percent(earned_points: Optional[int], max_points: Optional[int]) -> int:
        if earned_points is None or not max_points or max_points <= 0:
            return 0
        score = round((earned_points / max_points) * 100)
        return max(0, min(100, int(score)))

    @classmethod
    def _normalize_score(
        cls,
        score_percent: Optional[int],
        earned_points: Optional[int],
        max_points: Optional[int],
    ) -> int:
        if score_percent is not None:
            return max(0, min(100, int(score_percent)))
        return cls._calculate_percent(earned_points, max_points)

    @classmethod
    def _extract_module_grade_payload(
        cls,
        progress: ModuleProgress,
    ) -> Optional[tuple[int, int, int, dict[str, Any]]]:
        runtime_data = cls._parse_runtime_data(progress.runtime_data)

        score_percent = cls._extract_first_numeric(
            runtime_data.get("score_percent"),
            runtime_data.get("normalized_score_percent"),
            runtime_data.get("reported_score_percent"),
            runtime_data.get("normalizedScorePercent"),
        )
        raw_score = cls._extract_first_numeric(
            runtime_data.get("raw_score"),
            runtime_data.get("reported_score"),
            runtime_data.get("score"),
            runtime_data.get("scoreRaw"),
            cls._get_nested_value(runtime_data, "core", "scoreRaw"),
            progress.score,
        )
        max_score = cls._extract_first_numeric(
            runtime_data.get("max_score"),
            runtime_data.get("score_max"),
            runtime_data.get("scoreMax"),
            cls._get_nested_value(runtime_data, "core", "scoreMax"),
        )

        if score_percent is not None:
            normalized_score = max(0, min(100, int(round(score_percent))))
        elif raw_score is not None and max_score is not None and max_score > 0:
            normalized_score = cls._calculate_percent(raw_score, max_score)
        elif raw_score is not None:
            normalized_score = max(0, min(100, int(round(raw_score))))
        else:
            return None

        resolved_max_points = int(round(max_score)) if max_score is not None and max_score > 0 else 100
        if raw_score is not None:
            resolved_earned_points = int(round(raw_score))
        elif resolved_max_points == 100:
            resolved_earned_points = normalized_score
        else:
            resolved_earned_points = round((normalized_score / 100) * resolved_max_points)

        resolved_earned_points = max(0, min(resolved_max_points, resolved_earned_points))
        return normalized_score, resolved_earned_points, resolved_max_points, runtime_data

    @staticmethod
    def _parse_runtime_data(payload: Optional[str]) -> dict[str, Any]:
        if not payload:
            return {}
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    @classmethod
    def _extract_first_numeric(cls, *values: Any) -> Optional[float]:
        for value in values:
            if value is None or value == "":
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        return None

    @staticmethod
    def _get_nested_value(data: dict[str, Any], *path: str) -> Any:
        current: Any = data
        for key in path:
            if not isinstance(current, dict):
                return None
            current = current.get(key)
        return current

    @staticmethod
    def _resolve_period_start(period: str) -> Optional[datetime]:
        now = utc_now()
        if period == "daily":
            return now.replace(hour=0, minute=0, second=0, microsecond=0)
        if period == "weekly":
            return now - timedelta(days=7)
        if period == "monthly":
            return now - timedelta(days=30)
        return None

    async def _ensure_course_progress(self, *, user_id: int, course_id: Optional[int]) -> None:
        if course_id is None:
            return

        result = await self.session.execute(
            select(CourseProgress.id).where(
                CourseProgress.user_id == user_id,
                CourseProgress.course_id == course_id,
            )
        )
        progress_id = result.scalar_one_or_none()
        if progress_id is not None:
            return

        from app.services.learning_path_service import ProgressService

        progress_service = ProgressService(self.session)
        await progress_service.get_or_create_course_progress(user_id=user_id, course_id=course_id)
