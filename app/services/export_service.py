"""
Export Center service - templates, jobs, schedules.
"""

import json
import io
import csv
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple
from sqlmodel import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.export import (
    ExportTemplate, ExportJob, ExportSchedule, ExportRecipient, ExportColumnConfig,
    ExportType, ExportFormat, JobStatus, ScheduleFrequency
)
from app.models.user import User
from app.models.store import Store
from app.models.course import Course
from app.models.learning_path import Enrollment, CourseProgress
from app.models.quiz import QuizAttempt
from app.utils.datetime_utils import utc_now


# Export type metadata
EXPORT_TYPE_INFO = {
    ExportType.USER_LIST: {
        "name_ru": "Список пользователей",
        "name_tj": "Рӯйхати корбарон",
        "description_ru": "Полный список сотрудников с контактами",
        "description_tj": "Рӯйхати пурраи кормандон бо маълумоти тамос",
        "formats": [ExportFormat.XLSX, ExportFormat.CSV],
        "filters": ["store_id", "role_id", "is_active", "created_from", "created_to"]
    },
    ExportType.COURSE_COMPLETION: {
        "name_ru": "Завершение курсов",
        "name_tj": "Анҷоми курсҳо",
        "description_ru": "Отчёт о прохождении курсов сотрудниками",
        "description_tj": "Ҳисобот оид ба гузаронидани курсҳо аз ҷониби кормандон",
        "formats": [ExportFormat.XLSX, ExportFormat.CSV, ExportFormat.PDF],
        "filters": ["course_id", "store_id", "status", "date_from", "date_to"]
    },
    ExportType.LEARNING_PATH_PROGRESS: {
        "name_ru": "Прогресс по траекториям",
        "name_tj": "Пешрафт дар масирҳо",
        "description_ru": "Детальный прогресс по траекториям обучения",
        "description_tj": "Пешрафти муфассал дар масирҳои омӯзиш",
        "formats": [ExportFormat.XLSX, ExportFormat.CSV],
        "filters": ["path_id", "store_id", "status", "date_from", "date_to"]
    },
    ExportType.QUIZ_RESULTS: {
        "name_ru": "Результаты тестов",
        "name_tj": "Натиҷаҳои санҷишҳо",
        "description_ru": "Результаты прохождения тестов",
        "description_tj": "Натиҷаҳои гузаронидани санҷишҳо",
        "formats": [ExportFormat.XLSX, ExportFormat.CSV],
        "filters": ["quiz_id", "course_id", "store_id", "passed_only", "date_from", "date_to"]
    },
    ExportType.OVERDUE_REPORT: {
        "name_ru": "Просроченные назначения",
        "name_tj": "Таъинотҳои гузашта",
        "description_ru": "Список просроченных курсов и назначений",
        "description_tj": "Рӯйхати курсҳо ва таъинотҳои гузашта",
        "formats": [ExportFormat.XLSX, ExportFormat.CSV],
        "filters": ["store_id", "days_overdue"]
    },
    ExportType.ACTIVITY_REPORT: {
        "name_ru": "Активность пользователей",
        "name_tj": "Фаъолияти корбарон",
        "description_ru": "Отчёт об активности в системе",
        "description_tj": "Ҳисобот оид ба фаъолият дар система",
        "formats": [ExportFormat.XLSX, ExportFormat.CSV],
        "filters": ["store_id", "date_from", "date_to"]
    },
    ExportType.STORE_SUMMARY: {
        "name_ru": "Сводка по магазинам",
        "name_tj": "Хулосаи мағозаҳо",
        "description_ru": "Обобщённая статистика по магазинам",
        "description_tj": "Омори умумӣ оид ба мағозаҳо",
        "formats": [ExportFormat.XLSX, ExportFormat.PDF],
        "filters": ["store_ids", "date_from", "date_to"]
    },
    ExportType.TIME_SPENT: {
        "name_ru": "Затраченное время",
        "name_tj": "Вақти сарфшуда",
        "description_ru": "Время, затраченное на обучение",
        "description_tj": "Вақти сарфшуда барои омӯзиш",
        "formats": [ExportFormat.XLSX, ExportFormat.CSV],
        "filters": ["store_id", "course_id", "date_from", "date_to"]
    },
    ExportType.GAMIFICATION_REPORT: {
        "name_ru": "Отчёт по геймификации",
        "name_tj": "Ҳисобот оид ба геймификатсия",
        "description_ru": "Баллы, достижения, уровни",
        "description_tj": "Холҳо, дастовардҳо, сатҳҳо",
        "formats": [ExportFormat.XLSX, ExportFormat.CSV],
        "filters": ["store_id", "date_from", "date_to"]
    },
    ExportType.SUPPORT_TICKETS: {
        "name_ru": "Тикеты поддержки",
        "name_tj": "Тикетҳои дастгирӣ",
        "description_ru": "Отчёт по обращениям в поддержку",
        "description_tj": "Ҳисобот оид ба мурочиатҳо ба дастгирӣ",
        "formats": [ExportFormat.XLSX, ExportFormat.CSV],
        "filters": ["status", "category", "date_from", "date_to"]
    }
}


class ExportService:
    """Service for managing exports."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Export Types Info ============

    def get_export_types(self) -> List[Dict[str, Any]]:
        """Get all available export types with metadata."""
        result = []
        for export_type, info in EXPORT_TYPE_INFO.items():
            result.append({
                "export_type": export_type,
                "name_ru": info["name_ru"],
                "name_tj": info["name_tj"],
                "description_ru": info["description_ru"],
                "description_tj": info["description_tj"],
                "available_formats": info["formats"],
                "available_filters": info["filters"]
            })
        return result

    async def get_columns_for_type(self, export_type: ExportType) -> List[Dict[str, Any]]:
        """Get available columns for export type."""
        query = select(ExportColumnConfig).where(
            ExportColumnConfig.export_type == export_type
        ).order_by(ExportColumnConfig.sort_order)

        result = await self.session.execute(query)
        columns = result.scalars().all()

        return [
            {
                "column_key": c.column_key,
                "column_name_ru": c.column_name_ru,
                "column_name_tj": c.column_name_tj,
                "is_default": c.is_default,
                "is_required": c.is_required,
                "data_type": c.data_type
            }
            for c in columns
        ]

    # ============ Templates ============

    async def get_templates(
        self,
        user_id: int,
        export_type: Optional[ExportType] = None,
        include_public: bool = True
    ) -> List[ExportTemplate]:
        """Get user's export templates."""
        conditions = [ExportTemplate.is_active == True]

        if include_public:
            conditions.append(
                or_(
                    ExportTemplate.created_by == user_id,
                    ExportTemplate.is_public == True
                )
            )
        else:
            conditions.append(ExportTemplate.created_by == user_id)

        if export_type:
            conditions.append(ExportTemplate.export_type == export_type)

        query = select(ExportTemplate).where(and_(*conditions))
        query = query.order_by(ExportTemplate.name)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_template(self, template_id: int) -> Optional[ExportTemplate]:
        """Get template by ID."""
        query = select(ExportTemplate).where(ExportTemplate.id == template_id)
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def create_template(
        self,
        user_id: int,
        name: str,
        export_type: ExportType,
        default_format: ExportFormat = ExportFormat.XLSX,
        description: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None,
        columns: Optional[List[str]] = None,
        sort_by: Optional[str] = None,
        sort_desc: bool = False,
        is_public: bool = False
    ) -> ExportTemplate:
        """Create export template."""
        template = ExportTemplate(
            created_by=user_id,
            name=name,
            description=description,
            export_type=export_type,
            default_format=default_format,
            filters_json=json.dumps(filters) if filters else None,
            columns_json=json.dumps(columns) if columns else None,
            sort_by=sort_by,
            sort_desc=sort_desc,
            is_public=is_public
        )

        self.session.add(template)
        await self.session.commit()
        await self.session.refresh(template)

        return template

    async def update_template(
        self,
        template_id: int,
        user_id: int,
        **kwargs
    ) -> Optional[ExportTemplate]:
        """Update template (owner only)."""
        template = await self.get_template(template_id)
        if not template or template.created_by != user_id:
            return None

        for key, value in kwargs.items():
            if value is not None:
                if key == 'filters':
                    template.filters_json = json.dumps(value)
                elif key == 'columns':
                    template.columns_json = json.dumps(value)
                elif hasattr(template, key):
                    setattr(template, key, value)

        template.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(template)

        return template

    async def delete_template(self, template_id: int, user_id: int) -> bool:
        """Soft delete template."""
        template = await self.get_template(template_id)
        if not template or template.created_by != user_id:
            return False

        template.is_active = False
        await self.session.commit()
        return True

    # ============ Jobs ============

    async def create_job(
        self,
        user_id: int,
        export_type: ExportType,
        export_format: ExportFormat = ExportFormat.XLSX,
        template_id: Optional[int] = None,
        filters: Optional[Dict[str, Any]] = None,
        columns: Optional[List[str]] = None
    ) -> ExportJob:
        """Create export job."""
        # If template specified, use its settings
        if template_id:
            template = await self.get_template(template_id)
            if template:
                if not filters and template.filters_json:
                    filters = json.loads(template.filters_json)
                if not columns and template.columns_json:
                    columns = json.loads(template.columns_json)

        job = ExportJob(
            created_by=user_id,
            export_type=export_type,
            export_format=export_format,
            template_id=template_id,
            filters_json=json.dumps(filters) if filters else None,
            columns_json=json.dumps(columns) if columns else None,
            status=JobStatus.PENDING,
            expires_at=utc_now() + timedelta(days=7)  # Files expire in 7 days
        )

        self.session.add(job)
        await self.session.commit()
        await self.session.refresh(job)

        return job

    async def get_job(self, job_id: int) -> Optional[ExportJob]:
        """Get job by ID."""
        query = select(ExportJob).where(ExportJob.id == job_id)
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def get_user_jobs(
        self,
        user_id: int,
        status: Optional[JobStatus] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[ExportJob]:
        """Get user's export jobs."""
        query = select(ExportJob).where(ExportJob.created_by == user_id)

        if status:
            query = query.where(ExportJob.status == status)

        query = query.order_by(ExportJob.created_at.desc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_job_status(
        self,
        job_id: int,
        status: JobStatus,
        progress: Optional[int] = None,
        error_message: Optional[str] = None,
        file_url: Optional[str] = None,
        file_name: Optional[str] = None,
        file_size: Optional[int] = None,
        rows_count: Optional[int] = None
    ):
        """Update job status and result."""
        job = await self.get_job(job_id)
        if not job:
            return

        job.status = status

        if progress is not None:
            job.progress = progress

        if status == JobStatus.PROCESSING and not job.started_at:
            job.started_at = utc_now()

        if status == JobStatus.COMPLETED:
            job.completed_at = utc_now()
            job.progress = 100
            if file_url:
                job.file_url = file_url
            if file_name:
                job.file_name = file_name
            if file_size:
                job.file_size = file_size
            if rows_count is not None:
                job.rows_count = rows_count

        if status == JobStatus.FAILED:
            job.completed_at = utc_now()
            if error_message:
                job.error_message = error_message

        await self.session.commit()

    async def cancel_job(self, job_id: int, user_id: int) -> bool:
        """Cancel pending job."""
        job = await self.get_job(job_id)
        if not job or job.created_by != user_id:
            return False

        if job.status != JobStatus.PENDING:
            return False

        job.status = JobStatus.CANCELLED
        await self.session.commit()
        return True

    async def process_job(self, job_id: int) -> bool:
        """Process export job (generate file)."""
        job = await self.get_job(job_id)
        if not job or job.status != JobStatus.PENDING:
            return False

        await self.update_job_status(job_id, JobStatus.PROCESSING, progress=0)

        try:
            # Parse filters and columns
            filters = json.loads(job.filters_json) if job.filters_json else {}
            columns = json.loads(job.columns_json) if job.columns_json else None

            # Generate data based on export type
            data, total_rows = await self._generate_export_data(
                job.export_type, filters, columns, job_id
            )

            if not data:
                await self.update_job_status(
                    job_id, JobStatus.FAILED,
                    error_message="Нет данных для экспорта"
                )
                return False

            # Generate file
            file_content, file_name = await self._generate_file(
                data, job.export_type, job.export_format
            )

            await self.update_job_status(job_id, JobStatus.PROCESSING, progress=90)

            # Upload to MinIO storage
            try:
                from app.services.storage_service import StorageService

                storage = StorageService()
                storage_key = await storage.upload_file(
                    file_content=file_content,
                    folder="exports",
                    filename=file_name,
                    content_type=self._get_content_type(job.export_format)
                )

                # Generate download URL (valid for 7 days)
                file_url = storage.get_download_url(
                    storage_key,
                    expires_in=7 * 24 * 3600,
                    filename=file_name
                )
            except Exception as storage_error:
                # Fallback to local path if storage fails
                import logging
                logging.warning(f"Storage upload failed, using fallback: {storage_error}")
                file_url = f"/exports/{job_id}/{file_name}"

            await self.update_job_status(
                job_id, JobStatus.COMPLETED,
                file_url=file_url,
                file_name=file_name,
                file_size=len(file_content) if file_content else 0,
                rows_count=total_rows
            )

            return True

        except Exception as e:
            await self.update_job_status(
                job_id, JobStatus.FAILED,
                error_message=str(e)[:1000]
            )
            return False

    def _get_content_type(self, export_format: ExportFormat) -> str:
        """Get MIME type for export format."""
        content_types = {
            ExportFormat.CSV: "text/csv",
            ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ExportFormat.PDF: "application/pdf"
        }
        return content_types.get(export_format, "application/octet-stream")

    # ============ Schedules ============

    async def create_schedule(
        self,
        user_id: int,
        name: str,
        template_id: int,
        frequency: ScheduleFrequency = ScheduleFrequency.WEEKLY,
        export_format: ExportFormat = ExportFormat.XLSX,
        day_of_week: Optional[int] = None,
        day_of_month: Optional[int] = None,
        hour: int = 8,
        minute: int = 0,
        timezone: str = "Asia/Dushanbe",
        send_email: bool = True,
        email_subject: Optional[str] = None,
        recipients: List[Dict[str, Any]] = None
    ) -> ExportSchedule:
        """Create export schedule."""
        # Calculate next run
        next_run = self._calculate_next_run(
            frequency, day_of_week, day_of_month, hour, minute
        )

        schedule = ExportSchedule(
            created_by=user_id,
            name=name,
            template_id=template_id,
            export_format=export_format,
            frequency=frequency,
            day_of_week=day_of_week,
            day_of_month=day_of_month,
            hour=hour,
            minute=minute,
            timezone=timezone,
            send_email=send_email,
            email_subject=email_subject,
            next_run_at=next_run
        )

        self.session.add(schedule)
        await self.session.flush()

        # Add recipients
        if recipients:
            for r in recipients:
                recipient = ExportRecipient(
                    schedule_id=schedule.id,
                    user_id=r.get('user_id'),
                    email=r['email'],
                    name=r.get('name')
                )
                self.session.add(recipient)

        await self.session.commit()
        await self.session.refresh(schedule)

        return schedule

    async def get_schedule(self, schedule_id: int) -> Optional[Dict[str, Any]]:
        """Get schedule with recipients."""
        query = select(ExportSchedule).where(ExportSchedule.id == schedule_id)
        result = await self.session.execute(query)
        schedule = result.scalar_one_or_none()

        if not schedule:
            return None

        # Get template info
        template = await self.get_template(schedule.template_id)

        # Get recipients
        recipients_query = select(ExportRecipient).where(
            ExportRecipient.schedule_id == schedule_id,
            ExportRecipient.is_active == True
        )
        recipients_result = await self.session.execute(recipients_query)
        recipients = recipients_result.scalars().all()

        return {
            "id": schedule.id,
            "name": schedule.name,
            "template_id": schedule.template_id,
            "template_name": template.name if template else None,
            "export_type": template.export_type if template else None,
            "export_format": schedule.export_format,
            "frequency": schedule.frequency,
            "day_of_week": schedule.day_of_week,
            "day_of_month": schedule.day_of_month,
            "hour": schedule.hour,
            "minute": schedule.minute,
            "timezone": schedule.timezone,
            "send_email": schedule.send_email,
            "email_subject": schedule.email_subject,
            "is_active": schedule.is_active,
            "last_run_at": schedule.last_run_at,
            "next_run_at": schedule.next_run_at,
            "recipients": [
                {
                    "id": r.id,
                    "user_id": r.user_id,
                    "email": r.email,
                    "name": r.name,
                    "is_active": r.is_active
                }
                for r in recipients
            ],
            "created_by": schedule.created_by,
            "created_at": schedule.created_at
        }

    async def get_user_schedules(
        self,
        user_id: int,
        active_only: bool = True
    ) -> List[Dict[str, Any]]:
        """Get user's export schedules."""
        query = select(ExportSchedule).where(ExportSchedule.created_by == user_id)

        if active_only:
            query = query.where(ExportSchedule.is_active == True)

        query = query.order_by(ExportSchedule.name)

        result = await self.session.execute(query)
        schedules = result.scalars().all()

        schedule_list = []
        for s in schedules:
            schedule_data = await self.get_schedule(s.id)
            if schedule_data:
                schedule_list.append(schedule_data)

        return schedule_list

    async def update_schedule(
        self,
        schedule_id: int,
        user_id: int,
        **kwargs
    ) -> Optional[ExportSchedule]:
        """Update schedule."""
        query = select(ExportSchedule).where(
            ExportSchedule.id == schedule_id,
            ExportSchedule.created_by == user_id
        )
        result = await self.session.execute(query)
        schedule = result.scalar_one_or_none()

        if not schedule:
            return None

        recalc_next_run = False
        for key, value in kwargs.items():
            if value is not None and hasattr(schedule, key):
                setattr(schedule, key, value)
                if key in ('frequency', 'day_of_week', 'day_of_month', 'hour', 'minute'):
                    recalc_next_run = True

        if recalc_next_run:
            schedule.next_run_at = self._calculate_next_run(
                schedule.frequency,
                schedule.day_of_week,
                schedule.day_of_month,
                schedule.hour,
                schedule.minute
            )

        schedule.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(schedule)

        return schedule

    async def delete_schedule(self, schedule_id: int, user_id: int) -> bool:
        """Deactivate schedule."""
        query = select(ExportSchedule).where(
            ExportSchedule.id == schedule_id,
            ExportSchedule.created_by == user_id
        )
        result = await self.session.execute(query)
        schedule = result.scalar_one_or_none()

        if not schedule:
            return False

        schedule.is_active = False
        await self.session.commit()
        return True

    async def add_recipient(
        self,
        schedule_id: int,
        user_id: int,
        email: str,
        name: Optional[str] = None,
        recipient_user_id: Optional[int] = None
    ) -> Optional[ExportRecipient]:
        """Add recipient to schedule."""
        # Verify ownership
        query = select(ExportSchedule).where(
            ExportSchedule.id == schedule_id,
            ExportSchedule.created_by == user_id
        )
        result = await self.session.execute(query)
        schedule = result.scalar_one_or_none()

        if not schedule:
            return None

        recipient = ExportRecipient(
            schedule_id=schedule_id,
            user_id=recipient_user_id,
            email=email,
            name=name
        )

        self.session.add(recipient)
        await self.session.commit()
        await self.session.refresh(recipient)

        return recipient

    async def remove_recipient(
        self,
        schedule_id: int,
        recipient_id: int,
        user_id: int
    ) -> bool:
        """Remove recipient from schedule."""
        # Verify ownership
        query = select(ExportSchedule).where(
            ExportSchedule.id == schedule_id,
            ExportSchedule.created_by == user_id
        )
        result = await self.session.execute(query)
        schedule = result.scalar_one_or_none()

        if not schedule:
            return False

        recipient_query = select(ExportRecipient).where(
            ExportRecipient.id == recipient_id,
            ExportRecipient.schedule_id == schedule_id
        )
        recipient_result = await self.session.execute(recipient_query)
        recipient = recipient_result.scalar_one_or_none()

        if not recipient:
            return False

        recipient.is_active = False
        await self.session.commit()
        return True

    # ============ Stats ============

    async def get_stats(self, user_id: Optional[int] = None) -> Dict[str, Any]:
        """Get export statistics."""
        base_condition = []
        if user_id:
            base_condition.append(ExportJob.created_by == user_id)

        # Total jobs
        total_query = select(func.count(ExportJob.id))
        if base_condition:
            total_query = total_query.where(and_(*base_condition))
        total = (await self.session.execute(total_query)).scalar() or 0

        # By status
        status_counts = {}
        for status in JobStatus:
            status_query = select(func.count(ExportJob.id)).where(
                ExportJob.status == status
            )
            if base_condition:
                status_query = status_query.where(and_(*base_condition))
            status_counts[status.value] = (await self.session.execute(status_query)).scalar() or 0

        # Jobs today
        today = utc_now().date()
        today_query = select(func.count(ExportJob.id)).where(
            func.date(ExportJob.created_at) == today
        )
        if base_condition:
            today_query = today_query.where(and_(*base_condition))
        jobs_today = (await self.session.execute(today_query)).scalar() or 0

        # Active schedules
        schedule_query = select(func.count(ExportSchedule.id)).where(
            ExportSchedule.is_active == True
        )
        if user_id:
            schedule_query = schedule_query.where(ExportSchedule.created_by == user_id)
        active_schedules = (await self.session.execute(schedule_query)).scalar() or 0

        # Templates
        template_query = select(func.count(ExportTemplate.id)).where(
            ExportTemplate.is_active == True
        )
        if user_id:
            template_query = template_query.where(
                or_(
                    ExportTemplate.created_by == user_id,
                    ExportTemplate.is_public == True
                )
            )
        total_templates = (await self.session.execute(template_query)).scalar() or 0

        return {
            "total_jobs": total,
            "completed_jobs": status_counts.get("completed", 0),
            "failed_jobs": status_counts.get("failed", 0),
            "pending_jobs": status_counts.get("pending", 0),
            "active_schedules": active_schedules,
            "total_templates": total_templates,
            "jobs_today": jobs_today
        }

    # ============ Private Helpers ============

    def _calculate_next_run(
        self,
        frequency: ScheduleFrequency,
        day_of_week: Optional[int],
        day_of_month: Optional[int],
        hour: int,
        minute: int
    ) -> datetime:
        """Calculate next run datetime."""
        now = utc_now()
        next_run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)

        if frequency == ScheduleFrequency.DAILY:
            if next_run <= now:
                next_run += timedelta(days=1)

        elif frequency == ScheduleFrequency.WEEKLY:
            target_day = day_of_week or 0  # Monday default
            days_ahead = target_day - now.weekday()
            if days_ahead < 0 or (days_ahead == 0 and next_run <= now):
                days_ahead += 7
            next_run += timedelta(days=days_ahead)

        elif frequency == ScheduleFrequency.MONTHLY:
            target_day = day_of_month or 1
            next_run = next_run.replace(day=min(target_day, 28))
            if next_run <= now:
                # Move to next month
                if next_run.month == 12:
                    next_run = next_run.replace(year=next_run.year + 1, month=1)
                else:
                    next_run = next_run.replace(month=next_run.month + 1)

        return next_run

    async def _generate_export_data(
        self,
        export_type: ExportType,
        filters: Dict[str, Any],
        columns: Optional[List[str]],
        job_id: int
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Generate data for export."""
        # This is a simplified implementation
        # In production, each export type would have specific query logic

        if export_type == ExportType.USER_LIST:
            return await self._export_users(filters, columns, job_id)
        elif export_type == ExportType.COURSE_COMPLETION:
            return await self._export_course_completion(filters, columns, job_id)
        elif export_type == ExportType.STORE_SUMMARY:
            return await self._export_store_summary(filters, columns, job_id)
        else:
            # Generic placeholder for other export types
            return [], 0

    async def _export_users(
        self,
        filters: Dict[str, Any],
        columns: Optional[List[str]],
        job_id: int
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Export user list."""
        query = select(User).where(User.is_active == True)

        if filters.get('store_id'):
            query = query.where(User.store_id == filters['store_id'])
        if filters.get('role_id'):
            query = query.where(User.role_id == filters['role_id'])

        result = await self.session.execute(query)
        users = result.scalars().all()

        await self.update_job_status(job_id, JobStatus.PROCESSING, progress=50)

        data = []
        for user in users:
            data.append({
                "id": user.id,
                "full_name": user.full_name,
                "phone": user.phone,
                "store_id": user.store_id,
                "role_id": user.role_id,
                "is_active": user.is_active,
                "created_at": user.created_at.isoformat() if user.created_at else None
            })

        return data, len(data)

    async def _export_course_completion(
        self,
        filters: Dict[str, Any],
        columns: Optional[List[str]],
        job_id: int
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Export course completion report."""
        query = select(CourseProgress, User, Course).join(
            User, User.id == CourseProgress.user_id
        ).join(
            Course, Course.id == CourseProgress.course_id
        )

        if filters.get('course_id'):
            query = query.where(CourseProgress.course_id == filters['course_id'])
        if filters.get('store_id'):
            query = query.where(User.store_id == filters['store_id'])

        result = await self.session.execute(query)
        rows = result.all()

        await self.update_job_status(job_id, JobStatus.PROCESSING, progress=50)

        data = []
        for progress, user, course in rows:
            data.append({
                "user_id": user.id,
                "user_name": user.full_name,
                "course_id": course.id,
                "course_title": course.title_ru,
                "status": str(progress.status) if progress.status else None,
                "progress_percent": progress.progress_percent,
                "started_at": progress.started_at.isoformat() if progress.started_at else None,
                "completed_at": progress.completed_at.isoformat() if progress.completed_at else None
            })

        return data, len(data)

    async def _export_store_summary(
        self,
        filters: Dict[str, Any],
        columns: Optional[List[str]],
        job_id: int
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Export store summary."""
        query = select(Store).where(Store.is_active == True)

        if filters.get('store_ids'):
            query = query.where(Store.id.in_(filters['store_ids']))

        result = await self.session.execute(query)
        stores = result.scalars().all()

        await self.update_job_status(job_id, JobStatus.PROCESSING, progress=30)

        data = []
        for store in stores:
            # Count users
            user_count_query = select(func.count(User.id)).where(
                User.store_id == store.id,
                User.is_active == True
            )
            user_count = (await self.session.execute(user_count_query)).scalar() or 0

            data.append({
                "store_id": store.id,
                "store_name": store.name,
                "store_code": store.code,
                "city": store.city,
                "user_count": user_count,
                "is_active": store.is_active
            })

        await self.update_job_status(job_id, JobStatus.PROCESSING, progress=80)

        return data, len(data)

    async def _generate_file(
        self,
        data: List[Dict[str, Any]],
        export_type: ExportType,
        export_format: ExportFormat
    ) -> Tuple[bytes, str]:
        """Generate export file."""
        timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
        base_name = f"{export_type.value}_{timestamp}"

        # Get export type info for title
        type_info = EXPORT_TYPE_INFO.get(export_type, {})
        title = type_info.get("name_ru", export_type.value)

        if export_format == ExportFormat.CSV:
            return self._generate_csv(data, base_name)
        elif export_format == ExportFormat.XLSX:
            return self._generate_xlsx(data, base_name)
        elif export_format == ExportFormat.PDF:
            return self._generate_pdf(data, base_name, title=title)
        else:
            return self._generate_csv(data, base_name)

    def _generate_csv(
        self,
        data: List[Dict[str, Any]],
        base_name: str
    ) -> Tuple[bytes, str]:
        """Generate CSV file."""
        if not data:
            return b"", f"{base_name}.csv"

        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=data[0].keys())
        writer.writeheader()
        writer.writerows(data)

        content = output.getvalue().encode('utf-8-sig')
        return content, f"{base_name}.csv"

    def _generate_xlsx(
        self,
        data: List[Dict[str, Any]],
        base_name: str
    ) -> Tuple[bytes, str]:
        """Generate XLSX file using openpyxl."""
        from openpyxl import Workbook
        from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
        from openpyxl.utils import get_column_letter

        if not data:
            return b"", f"{base_name}.xlsx"

        wb = Workbook()
        ws = wb.active
        ws.title = "Export"

        # Header style
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        thin_border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )

        # Write headers
        headers = list(data[0].keys())
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=str(header))
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = thin_border

        # Write data
        for row_idx, row_data in enumerate(data, 2):
            for col_idx, header in enumerate(headers, 1):
                value = row_data.get(header, "")
                # Convert datetime to string
                if hasattr(value, 'isoformat'):
                    value = value.strftime("%d.%m.%Y %H:%M")
                elif isinstance(value, (list, dict)):
                    value = str(value)

                cell = ws.cell(row=row_idx, column=col_idx, value=value)
                cell.border = thin_border
                cell.alignment = Alignment(vertical="center")

        # Auto-adjust column widths
        for col_idx, header in enumerate(headers, 1):
            column_letter = get_column_letter(col_idx)
            max_length = len(str(header))
            for row_idx in range(2, min(len(data) + 2, 100)):  # Sample first 100 rows
                cell_value = ws.cell(row=row_idx, column=col_idx).value
                if cell_value:
                    max_length = max(max_length, len(str(cell_value)))
            adjusted_width = min(max_length + 2, 50)  # Max width 50
            ws.column_dimensions[column_letter].width = adjusted_width

        # Freeze header row
        ws.freeze_panes = "A2"

        # Save to bytes
        output = io.BytesIO()
        wb.save(output)
        content = output.getvalue()

        return content, f"{base_name}.xlsx"

    def _generate_pdf(
        self,
        data: List[Dict[str, Any]],
        base_name: str,
        title: str = "Export Report"
    ) -> Tuple[bytes, str]:
        """Generate PDF file using weasyprint."""
        from jinja2 import Template

        if not data:
            return b"", f"{base_name}.pdf"

        # HTML template for PDF
        html_template = """
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body { font-family: Arial, sans-serif; font-size: 10px; }
                h1 { color: #333; font-size: 16px; margin-bottom: 20px; }
                table { border-collapse: collapse; width: 100%; margin-top: 10px; }
                th { background-color: #4472C4; color: white; padding: 8px; text-align: left; font-weight: bold; }
                td { padding: 6px 8px; border-bottom: 1px solid #ddd; }
                tr:nth-child(even) { background-color: #f9f9f9; }
                .footer { margin-top: 20px; font-size: 8px; color: #666; }
            </style>
        </head>
        <body>
            <h1>{{ title }}</h1>
            <p>Дата создания: {{ date }}</p>
            <table>
                <thead>
                    <tr>
                        {% for header in headers %}
                        <th>{{ header }}</th>
                        {% endfor %}
                    </tr>
                </thead>
                <tbody>
                    {% for row in data %}
                    <tr>
                        {% for header in headers %}
                        <td>{{ row.get(header, '') }}</td>
                        {% endfor %}
                    </tr>
                    {% endfor %}
                </tbody>
            </table>
            <div class="footer">
                Всего записей: {{ data|length }}<br>
                Сгенерировано системой Paykar ILM
            </div>
        </body>
        </html>
        """

        try:
            from weasyprint import HTML

            template = Template(html_template)
            headers = list(data[0].keys()) if data else []

            # Format data for template
            formatted_data = []
            for row in data:
                formatted_row = {}
                for key, value in row.items():
                    if hasattr(value, 'isoformat'):
                        value = value.strftime("%d.%m.%Y %H:%M")
                    elif isinstance(value, (list, dict)):
                        value = str(value)
                    formatted_row[key] = value
                formatted_data.append(formatted_row)

            html_content = template.render(
                title=title,
                date=utc_now().strftime("%d.%m.%Y %H:%M"),
                headers=headers,
                data=formatted_data
            )

            pdf_content = HTML(string=html_content).write_pdf()
            return pdf_content, f"{base_name}.pdf"

        except ImportError:
            # Fallback to CSV if weasyprint not available
            return self._generate_csv(data, base_name)
