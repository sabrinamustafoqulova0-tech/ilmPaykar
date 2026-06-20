"""
Email-related Celery tasks.
"""

import asyncio
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from celery import shared_task
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.celery_app import celery_app
from app.core.database import async_session_maker
from app.core.email import email_service
from app.core.config import settings

logger = logging.getLogger(__name__)


def run_async(coro):
    """Helper to run async code in sync context."""
    loop = asyncio.get_event_loop()
    if loop.is_running():
        import nest_asyncio
        nest_asyncio.apply()
    return loop.run_until_complete(coro)


@celery_app.task(name="tasks.send_email")
def send_email_task(
    to: str | list[str],
    subject: str,
    template: Optional[str] = None,
    context: Optional[dict] = None,
    html_content: Optional[str] = None,
    text_content: Optional[str] = None,
):
    """
    Send email asynchronously via Celery.

    Args:
        to: Recipient email(s)
        subject: Email subject
        template: Template name
        context: Template context
        html_content: Raw HTML content
        text_content: Plain text content
    """
    async def _send():
        return await email_service.send_email(
            to=to,
            subject=subject,
            template=template,
            context=context,
            html_content=html_content,
            text_content=text_content,
        )

    try:
        result = run_async(_send())
        logger.info(f"Email task completed: to={to}, success={result}")
        return result
    except Exception as e:
        logger.error(f"Email task failed: {e}")
        raise


@celery_app.task(name="tasks.send_welcome_email")
def send_welcome_email_task(to: str, name: str):
    """Send welcome email to new user."""
    async def _send():
        login_url = f"{settings.FRONTEND_URL}/login"
        return await email_service.send_welcome_email(to, name, login_url)

    try:
        return run_async(_send())
    except Exception as e:
        logger.error(f"Welcome email task failed: {e}")
        raise


@celery_app.task(name="tasks.send_course_assigned_email")
def send_course_assigned_email_task(
    to: str,
    name: str,
    course_title: str,
    course_id: int,
    deadline: Optional[str] = None,
):
    """Send course assignment notification email."""
    async def _send():
        course_url = f"{settings.FRONTEND_URL}/courses/{course_id}"
        return await email_service.send_course_assigned(
            to, name, course_title, course_url, deadline
        )

    try:
        return run_async(_send())
    except Exception as e:
        logger.error(f"Course assigned email task failed: {e}")
        raise


@celery_app.task(name="tasks.send_deadline_reminder_email")
def send_deadline_reminder_email_task(
    to: str,
    name: str,
    course_title: str,
    course_id: int,
    days_left: int,
):
    """Send deadline reminder email."""
    async def _send():
        course_url = f"{settings.FRONTEND_URL}/courses/{course_id}"
        return await email_service.send_deadline_reminder(
            to, name, course_title, course_url, days_left
        )

    try:
        return run_async(_send())
    except Exception as e:
        logger.error(f"Deadline reminder email task failed: {e}")
        raise


@celery_app.task(name="tasks.send_certificate_email")
def send_certificate_email_task(
    to: str,
    name: str,
    course_title: str,
    certificate_id: int,
):
    """Send certificate completion email."""
    async def _send():
        download_url = f"{settings.FRONTEND_URL}/certificates/{certificate_id}/download"
        # Note: PDF attachment would be fetched from storage in real implementation
        return await email_service.send_email(
            to=to,
            subject=f"Поздравляем! Сертификат: {course_title}",
            template="certificate.html",
            context={
                "name": name,
                "course_title": course_title,
                "download_url": download_url,
            }
        )

    try:
        return run_async(_send())
    except Exception as e:
        logger.error(f"Certificate email task failed: {e}")
        raise


@celery_app.task(name="tasks.check_deadlines")
def check_deadlines_task():
    """
    Check for upcoming deadlines and send reminders.
    Should be scheduled to run daily.
    """
    from app.models.enrollment import Enrollment
    from app.models.user import User
    from app.models.learning_path import LearningPath

    async def _check():
        async with async_session_maker() as session:
            now = datetime.now(timezone.utc)

            # Check deadlines for 7, 3, 1, 0 days
            reminder_days = [7, 3, 1, 0]

            for days in reminder_days:
                target_date = now + timedelta(days=days)
                start_of_day = target_date.replace(hour=0, minute=0, second=0, microsecond=0)
                end_of_day = target_date.replace(hour=23, minute=59, second=59, microsecond=999999)

                # Find enrollments with deadline on target day
                stmt = (
                    select(Enrollment)
                    .join(User, Enrollment.user_id == User.id)
                    .join(LearningPath, Enrollment.learning_path_id == LearningPath.id)
                    .where(
                        and_(
                            Enrollment.deadline >= start_of_day,
                            Enrollment.deadline <= end_of_day,
                            Enrollment.status.in_(["assigned", "in_progress"]),
                        )
                    )
                )

                result = await session.execute(stmt)
                enrollments = result.scalars().all()

                for enrollment in enrollments:
                    # Get user and path details
                    user_stmt = select(User).where(User.id == enrollment.user_id)
                    user_result = await session.execute(user_stmt)
                    user = user_result.scalar_one_or_none()

                    path_stmt = select(LearningPath).where(LearningPath.id == enrollment.learning_path_id)
                    path_result = await session.execute(path_stmt)
                    path = path_result.scalar_one_or_none()

                    if user and path and user.email:
                        # Queue the reminder email
                        send_deadline_reminder_email_task.delay(
                            to=user.email,
                            name=user.first_name or user.phone,
                            course_title=path.title_ru,
                            course_id=path.id,
                            days_left=days,
                        )
                        logger.info(
                            f"Queued deadline reminder: user={user.id}, "
                            f"path={path.id}, days_left={days}"
                        )

            return f"Deadline check completed at {now.isoformat()}"

    try:
        return run_async(_check())
    except Exception as e:
        logger.error(f"Deadline check task failed: {e}")
        raise


@celery_app.task(name="tasks.send_export_ready_email")
def send_export_ready_email_task(
    to: str,
    name: str,
    export_type: str,
    download_url: str,
    expires_at: str,
):
    """Send export ready notification email."""
    async def _send():
        return await email_service.send_export_ready(
            to, name, export_type, download_url, expires_at
        )

    try:
        return run_async(_send())
    except Exception as e:
        logger.error(f"Export ready email task failed: {e}")
        raise
