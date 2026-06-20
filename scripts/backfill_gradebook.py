#!/usr/bin/env python3
"""
Backfill gradebook entries from existing learning data.

Run examples:
  python -m scripts.backfill_gradebook --dry-run
  python -m scripts.backfill_gradebook --source quiz
  python -m scripts.backfill_gradebook --user-id 42
  python -m scripts.backfill_gradebook --course-id 10 --source module
"""

import argparse
import asyncio
import sys
from dataclasses import dataclass
from typing import Iterable

from sqlalchemy import or_
from sqlmodel import select

sys.path.insert(0, ".")

from app.core.database import async_session_maker
from app.models.course import CourseModule, ModuleType
from app.models.learning_path import ModuleProgress, ProgressStatus
from app.models.quiz import Assignment, AssignmentSubmission, Quiz, QuizAttempt
from app.services.gradebook_service import GradebookService


@dataclass
class BackfillStats:
    discovered: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Backfill gradebook entries")
    parser.add_argument(
        "--source",
        choices=["all", "quiz", "assignment", "module"],
        default="all",
        help="What source to backfill",
    )
    parser.add_argument("--user-id", type=int, default=None, help="Restrict to one learner")
    parser.add_argument("--course-id", type=int, default=None, help="Restrict to one course")
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional per-source limit for one run",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only show how many records would be processed",
    )
    return parser


async def load_quiz_attempt_ids(
    *,
    session,
    user_id: int | None,
    course_id: int | None,
    limit: int | None,
) -> list[int]:
    query = (
        select(QuizAttempt.id)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .outerjoin(CourseModule, CourseModule.id == Quiz.course_module_id)
        .where(
            Quiz.quiz_type == "graded",
            QuizAttempt.finished_at.is_not(None),
            QuizAttempt.status.in_(["completed", "timed_out"]),
        )
        .order_by(QuizAttempt.finished_at.asc(), QuizAttempt.id.asc())
    )
    if user_id is not None:
        query = query.where(QuizAttempt.user_id == user_id)
    if course_id is not None:
        query = query.where(CourseModule.course_id == course_id)
    if limit is not None:
        query = query.limit(limit)

    result = await session.execute(query)
    return list(result.scalars().all())


async def load_assignment_submission_ids(
    *,
    session,
    user_id: int | None,
    course_id: int | None,
    limit: int | None,
) -> list[int]:
    query = (
        select(AssignmentSubmission.id)
        .join(Assignment, Assignment.id == AssignmentSubmission.assignment_id)
        .outerjoin(CourseModule, CourseModule.id == Assignment.course_module_id)
        .where(
            AssignmentSubmission.status == "graded",
            AssignmentSubmission.points_earned.is_not(None),
        )
        .order_by(
            AssignmentSubmission.graded_at.asc(),
            AssignmentSubmission.id.asc(),
        )
    )
    if user_id is not None:
        query = query.where(AssignmentSubmission.user_id == user_id)
    if course_id is not None:
        query = query.where(CourseModule.course_id == course_id)
    if limit is not None:
        query = query.limit(limit)

    result = await session.execute(query)
    return list(result.scalars().all())


async def load_module_targets(
    *,
    session,
    user_id: int | None,
    course_id: int | None,
    limit: int | None,
) -> list[tuple[int, int]]:
    query = (
        select(ModuleProgress.user_id, ModuleProgress.course_module_id)
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(
            CourseModule.module_type.in_([ModuleType.SCORM.value, ModuleType.H5P.value]),
            ModuleProgress.status.in_(
                [ProgressStatus.COMPLETED.value, ProgressStatus.FAILED.value]
            ),
            or_(
                ModuleProgress.score.is_not(None),
                ModuleProgress.runtime_data.is_not(None),
            ),
        )
        .order_by(ModuleProgress.updated_at.asc(), ModuleProgress.id.asc())
    )
    if user_id is not None:
        query = query.where(ModuleProgress.user_id == user_id)
    if course_id is not None:
        query = query.where(CourseModule.course_id == course_id)
    if limit is not None:
        query = query.limit(limit)

    result = await session.execute(query)
    return [(row[0], row[1]) for row in result.all()]


async def process_quiz_attempts(
    *,
    session,
    ids: Iterable[int],
    stats: BackfillStats,
) -> None:
    service = GradebookService(session)
    for index, attempt_id in enumerate(ids, start=1):
        try:
            entry = await service.upsert_quiz_grade(attempt_id)
            if entry is None:
                stats.skipped += 1
            else:
                stats.updated += 1
        except Exception as exc:
            await session.rollback()
            stats.failed += 1
            print(f"[quiz] failed for attempt_id={attempt_id}: {exc}")
        if index % 50 == 0:
            print(f"[quiz] processed {index}")


async def process_assignment_submissions(
    *,
    session,
    ids: Iterable[int],
    stats: BackfillStats,
) -> None:
    service = GradebookService(session)
    for index, submission_id in enumerate(ids, start=1):
        try:
            entry = await service.upsert_assignment_grade(submission_id)
            if entry is None:
                stats.skipped += 1
            else:
                stats.updated += 1
        except Exception as exc:
            await session.rollback()
            stats.failed += 1
            print(f"[assignment] failed for submission_id={submission_id}: {exc}")
        if index % 50 == 0:
            print(f"[assignment] processed {index}")


async def process_modules(
    *,
    session,
    targets: Iterable[tuple[int, int]],
    stats: BackfillStats,
) -> None:
    service = GradebookService(session)
    for index, (user_id, course_module_id) in enumerate(targets, start=1):
        try:
            entry = await service.upsert_module_grade(
                user_id=user_id,
                course_module_id=course_module_id,
            )
            if entry is None:
                stats.skipped += 1
            else:
                stats.updated += 1
        except Exception as exc:
            await session.rollback()
            stats.failed += 1
            print(
                "[module] failed for "
                f"user_id={user_id}, course_module_id={course_module_id}: {exc}"
            )
        if index % 50 == 0:
            print(f"[module] processed {index}")


async def main() -> int:
    args = build_parser().parse_args()

    async with async_session_maker() as session:
        if args.source in {"all", "quiz"}:
            quiz_ids = await load_quiz_attempt_ids(
                session=session,
                user_id=args.user_id,
                course_id=args.course_id,
                limit=args.limit,
            )
        else:
            quiz_ids = []

        if args.source in {"all", "assignment"}:
            assignment_ids = await load_assignment_submission_ids(
                session=session,
                user_id=args.user_id,
                course_id=args.course_id,
                limit=args.limit,
            )
        else:
            assignment_ids = []

        if args.source in {"all", "module"}:
            module_targets = await load_module_targets(
                session=session,
                user_id=args.user_id,
                course_id=args.course_id,
                limit=args.limit,
            )
        else:
            module_targets = []

        stats = BackfillStats(
            discovered=len(quiz_ids) + len(assignment_ids) + len(module_targets)
        )

        print("Backfill scope:")
        print(f"  quiz attempts: {len(quiz_ids)}")
        print(f"  assignment submissions: {len(assignment_ids)}")
        print(f"  module grades: {len(module_targets)}")
        print(f"  total candidates: {stats.discovered}")

        if args.dry_run:
            print("Dry run complete. No records were changed.")
            return 0

        await process_quiz_attempts(session=session, ids=quiz_ids, stats=stats)
        await process_assignment_submissions(
            session=session,
            ids=assignment_ids,
            stats=stats,
        )
        await process_modules(
            session=session,
            targets=module_targets,
            stats=stats,
        )

    print("Backfill finished:")
    print(f"  discovered: {stats.discovered}")
    print(f"  updated: {stats.updated}")
    print(f"  skipped: {stats.skipped}")
    print(f"  failed: {stats.failed}")
    return 0 if stats.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
