"""
Dashboard and Analytics services.
"""

import logging
import json
import hashlib
import secrets
from datetime import datetime, timedelta, date
from typing import Optional, List, Dict, Any

from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func, and_, or_, desc, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dashboard import (
    Dashboard, DashboardWidget, DashboardFilter, DashboardType,
    ReportTemplate, ReportField, ReportExecution,
    BIConnection, BIDataset, BIRequestLog
)
from app.models.user import User
from app.models.store import Store
from app.models.learning_path import Enrollment, EnrollmentStatus, CourseProgress
from app.models.course import Course
from app.models.gamification import UserPoints, PointTransaction

logger = logging.getLogger(__name__)


class StoreManagerDashboardService:
    """Service for Store Manager Dashboard metrics."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_store_overview(
        self,
        store_id: int,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None
    ) -> Dict[str, Any]:
        """Get store overview metrics."""
        if not date_from:
            date_from = date.today() - timedelta(days=30)
        if not date_to:
            date_to = date.today()

        # Get store info
        result = await self.session.execute(
            select(Store).where(Store.id == store_id)
        )
        store = result.scalar_one_or_none()
        if not store:
            return {}

        # Get employee count
        result = await self.session.execute(
            select(func.count(User.id)).where(User.store_id == store_id)
        )
        employee_count = result.scalar() or 0

        # Get active learners (with enrollments in progress)
        result = await self.session.execute(
            select(func.count(func.distinct(Enrollment.user_id)))
            .join(User, Enrollment.user_id == User.id)
            .where(
                and_(
                    User.store_id == store_id,
                    Enrollment.status == EnrollmentStatus.IN_PROGRESS
                )
            )
        )
        active_learners = result.scalar() or 0

        # Get completions in period
        result = await self.session.execute(
            select(func.count(Enrollment.id))
            .join(User, Enrollment.user_id == User.id)
            .where(
                and_(
                    User.store_id == store_id,
                    Enrollment.status == EnrollmentStatus.COMPLETED,
                    Enrollment.completed_at >= datetime.combine(date_from, datetime.min.time()),
                    Enrollment.completed_at <= datetime.combine(date_to, datetime.max.time())
                )
            )
        )
        completions = result.scalar() or 0

        # Get average progress
        result = await self.session.execute(
            select(func.avg(Enrollment.progress_percent))
            .join(User, Enrollment.user_id == User.id)
            .where(
                and_(
                    User.store_id == store_id,
                    Enrollment.status == EnrollmentStatus.IN_PROGRESS
                )
            )
        )
        avg_progress = result.scalar() or 0

        # Get overdue enrollments
        result = await self.session.execute(
            select(func.count(Enrollment.id))
            .join(User, Enrollment.user_id == User.id)
            .where(
                and_(
                    User.store_id == store_id,
                    Enrollment.status == EnrollmentStatus.IN_PROGRESS,
                    Enrollment.deadline < utc_now()
                )
            )
        )
        overdue_count = result.scalar() or 0

        return {
            "store_id": store_id,
            "store_name": store.name,
            "period": {"from": date_from.isoformat(), "to": date_to.isoformat()},
            "metrics": {
                "employee_count": employee_count,
                "active_learners": active_learners,
                "active_learners_percent": round(active_learners / employee_count * 100, 1) if employee_count > 0 else 0,
                "completions": completions,
                "avg_progress": round(avg_progress, 1),
                "overdue_count": overdue_count,
            }
        }

    async def get_top_employees(
        self,
        store_id: int,
        limit: int = 10,
        metric: str = "points"
    ) -> List[Dict[str, Any]]:
        """Get top performing employees."""
        if metric == "points":
            result = await self.session.execute(
                select(User, UserPoints)
                .join(UserPoints, User.id == UserPoints.user_id, isouter=True)
                .where(User.store_id == store_id)
                .order_by(desc(UserPoints.total_points))
                .limit(limit)
            )
        elif metric == "completions":
            # Count completions per user
            subq = (
                select(
                    Enrollment.user_id,
                    func.count(Enrollment.id).label("completion_count")
                )
                .where(Enrollment.status == EnrollmentStatus.COMPLETED)
                .group_by(Enrollment.user_id)
                .subquery()
            )
            result = await self.session.execute(
                select(User, subq.c.completion_count)
                .join(subq, User.id == subq.c.user_id, isouter=True)
                .where(User.store_id == store_id)
                .order_by(desc(subq.c.completion_count))
                .limit(limit)
            )
        else:
            return []

        employees = []
        for row in result.all():
            user = row[0]
            value = row[1]
            if metric == "points":
                value = value.total_points if value else 0
            else:
                value = value or 0

            employees.append({
                "user_id": user.id,
                "name": f"{user.first_name} {user.last_name}",
                "position": user.position,
                "value": value
            })

        return employees

    async def get_problem_areas(self, store_id: int) -> List[Dict[str, Any]]:
        """Get areas that need attention."""
        problems = []

        # Check overdue enrollments
        result = await self.session.execute(
            select(Enrollment, User, Course)
            .join(User, Enrollment.user_id == User.id)
            .join(Course, Enrollment.course_id == Course.id)
            .where(
                and_(
                    User.store_id == store_id,
                    Enrollment.status == EnrollmentStatus.IN_PROGRESS,
                    Enrollment.deadline < utc_now()
                )
            )
            .order_by(Enrollment.deadline)
            .limit(10)
        )
        overdue = result.all()
        if overdue:
            problems.append({
                "type": "overdue_enrollments",
                "severity": "high",
                "count": len(overdue),
                "title_ru": "Просроченные курсы",
                "items": [
                    {
                        "user": f"{e[1].first_name} {e[1].last_name}",
                        "course": e[2].title_ru,
                        "days_overdue": (utc_now() - e[0].deadline).days
                    }
                    for e in overdue
                ]
            })

        # Check inactive users (no activity in 14 days)
        two_weeks_ago = utc_now() - timedelta(days=14)
        result = await self.session.execute(
            select(func.count(User.id))
            .where(
                and_(
                    User.store_id == store_id,
                    or_(
                        User.last_login_at < two_weeks_ago,
                        User.last_login_at == None
                    )
                )
            )
        )
        inactive_count = result.scalar() or 0
        if inactive_count > 0:
            problems.append({
                "type": "inactive_users",
                "severity": "low",
                "count": inactive_count,
                "title_ru": "Неактивные сотрудники",
                "description": f"{inactive_count} сотрудников не заходили более 14 дней"
            })

        return problems

    async def compare_with_other_stores(
        self,
        store_id: int,
        metric: str = "completion_rate"
    ) -> Dict[str, Any]:
        """Compare store performance with others."""
        # Get all stores with their metrics
        if metric == "completion_rate":
            result = await self.session.execute(
                select(
                    Store.id,
                    Store.name,
                    func.count(Enrollment.id).filter(
                        Enrollment.status == EnrollmentStatus.COMPLETED
                    ).label("completed"),
                    func.count(Enrollment.id).label("total")
                )
                .join(User, User.store_id == Store.id)
                .join(Enrollment, Enrollment.user_id == User.id)
                .group_by(Store.id, Store.name)
            )
        elif metric == "avg_points":
            result = await self.session.execute(
                select(
                    Store.id,
                    Store.name,
                    func.avg(UserPoints.total_points).label("avg_points")
                )
                .join(User, User.store_id == Store.id)
                .join(UserPoints, UserPoints.user_id == User.id)
                .group_by(Store.id, Store.name)
            )
        else:
            return {}

        stores_data = []
        current_store_rank = 0
        current_store_value = 0

        for i, row in enumerate(result.all(), 1):
            if metric == "completion_rate":
                value = (row.completed / row.total * 100) if row.total > 0 else 0
            else:
                value = row.avg_points or 0

            stores_data.append({
                "store_id": row.id,
                "store_name": row.name,
                "value": round(value, 1),
                "rank": i
            })

            if row.id == store_id:
                current_store_rank = i
                current_store_value = round(value, 1)

        # Sort by value descending
        stores_data.sort(key=lambda x: x["value"], reverse=True)

        # Update ranks
        for i, s in enumerate(stores_data, 1):
            s["rank"] = i
            if s["store_id"] == store_id:
                current_store_rank = i

        return {
            "metric": metric,
            "current_store": {
                "store_id": store_id,
                "value": current_store_value,
                "rank": current_store_rank,
                "total_stores": len(stores_data)
            },
            "all_stores": stores_data[:10]  # Top 10
        }


class ReportBuilderService:
    """Service for custom report builder."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_available_entities(self) -> List[Dict[str, Any]]:
        """Get available entities for report building."""
        return [
            {"key": "users", "label_ru": "Пользователи", "label_tj": "Корбарон"},
            {"key": "enrollments", "label_ru": "Назначения", "label_tj": "Таъинот"},
            {"key": "courses", "label_ru": "Курсы", "label_tj": "Курсҳо"},
            {"key": "progress", "label_ru": "Прогресс", "label_tj": "Пешрафт"},
            {"key": "gamification", "label_ru": "Геймификация", "label_tj": "Геймификатсия"},
        ]

    async def get_entity_fields(self, entity: str) -> List[Dict[str, Any]]:
        """Get available fields for an entity."""
        # Try to get from database first
        result = await self.session.execute(
            select(ReportField)
            .where(ReportField.entity == entity)
            .order_by(ReportField.sort_order)
        )
        fields = result.scalars().all()

        if fields:
            return [
                {
                    "key": f.field_key,
                    "label_ru": f.field_label_ru,
                    "label_tj": f.field_label_tj,
                    "type": f.field_type,
                    "filterable": f.is_filterable,
                    "sortable": f.is_sortable,
                    "groupable": f.is_groupable,
                    "aggregatable": f.is_aggregatable,
                    "category": f.category
                }
                for f in fields
            ]

        # Return default fields
        default_fields = {
            "users": [
                {"key": "id", "label_ru": "ID", "type": "number"},
                {"key": "full_name", "label_ru": "ФИО", "type": "string"},
                {"key": "phone", "label_ru": "Телефон", "type": "string"},
                {"key": "position", "label_ru": "Должность", "type": "string"},
                {"key": "store_name", "label_ru": "Магазин", "type": "string", "groupable": True},
                {"key": "role_name", "label_ru": "Роль", "type": "string", "groupable": True},
                {"key": "status", "label_ru": "Статус", "type": "string", "groupable": True},
                {"key": "created_at", "label_ru": "Дата создания", "type": "date"},
                {"key": "last_login_at", "label_ru": "Последний вход", "type": "datetime"},
            ],
            "enrollments": [
                {"key": "user_name", "label_ru": "Сотрудник", "type": "string"},
                {"key": "course_name", "label_ru": "Курс", "type": "string"},
                {"key": "status", "label_ru": "Статус", "type": "string", "groupable": True},
                {"key": "progress_percent", "label_ru": "Прогресс %", "type": "percentage", "aggregatable": True},
                {"key": "assigned_at", "label_ru": "Дата назначения", "type": "date"},
                {"key": "deadline", "label_ru": "Дедлайн", "type": "date"},
                {"key": "completed_at", "label_ru": "Дата завершения", "type": "date"},
                {"key": "score", "label_ru": "Оценка", "type": "number", "aggregatable": True},
            ],
            "courses": [
                {"key": "id", "label_ru": "ID", "type": "number"},
                {"key": "title", "label_ru": "Название", "type": "string"},
                {"key": "category", "label_ru": "Категория", "type": "string", "groupable": True},
                {"key": "duration_minutes", "label_ru": "Длительность (мин)", "type": "number", "aggregatable": True},
                {"key": "enrollment_count", "label_ru": "Назначений", "type": "number", "aggregatable": True},
                {"key": "completion_count", "label_ru": "Завершений", "type": "number", "aggregatable": True},
                {"key": "avg_score", "label_ru": "Средний балл", "type": "number", "aggregatable": True},
            ],
        }

        return default_fields.get(entity, [])

    async def create_template(
        self,
        user_id: int,
        name_ru: str,
        base_entity: str,
        columns: List[str],
        filters: Optional[Dict] = None,
        grouping: Optional[List[str]] = None,
        sorting: Optional[List[Dict]] = None,
        aggregations: Optional[Dict] = None
    ) -> ReportTemplate:
        """Create a report template."""
        template = ReportTemplate(
            name_ru=name_ru,
            created_by=user_id,
            base_entity=base_entity,
            columns_json=json.dumps(columns),
            filters_json=json.dumps(filters) if filters else None,
            grouping_json=json.dumps(grouping) if grouping else None,
            sorting_json=json.dumps(sorting) if sorting else None,
            aggregations_json=json.dumps(aggregations) if aggregations else None
        )
        self.session.add(template)
        await self.session.commit()
        await self.session.refresh(template)
        return template

    async def execute_report(
        self,
        template_id: int,
        user_id: int,
        filters: Optional[Dict] = None,
        skip: int = 0,
        limit: int = 100
    ) -> Dict[str, Any]:
        """Execute a report and return results."""
        start_time = utc_now()

        # Get template
        result = await self.session.execute(
            select(ReportTemplate).where(ReportTemplate.id == template_id)
        )
        template = result.scalar_one_or_none()
        if not template:
            return {"error": "Template not found"}

        columns = json.loads(template.columns_json)
        base_filters = json.loads(template.filters_json) if template.filters_json else {}
        grouping = json.loads(template.grouping_json) if template.grouping_json else []

        # Merge filters
        all_filters = {**base_filters, **(filters or {})}

        # Build and execute query based on entity
        data = await self._execute_entity_query(
            template.base_entity,
            columns,
            all_filters,
            grouping,
            skip,
            limit
        )

        # Log execution
        execution_time = int((utc_now() - start_time).total_seconds() * 1000)
        log = ReportExecution(
            template_id=template_id,
            executed_by=user_id,
            params_json=json.dumps({"skip": skip, "limit": limit}),
            filters_applied_json=json.dumps(all_filters),
            row_count=len(data["rows"]),
            execution_time_ms=execution_time
        )
        self.session.add(log)
        await self.session.commit()

        return {
            "template_id": template_id,
            "columns": columns,
            "rows": data["rows"],
            "total": data["total"],
            "execution_time_ms": execution_time
        }

    async def _execute_entity_query(
        self,
        entity: str,
        columns: List[str],
        filters: Dict,
        grouping: List[str],
        skip: int,
        limit: int
    ) -> Dict[str, Any]:
        """Execute query for specific entity."""
        # This is a simplified implementation
        # In production, you'd use a proper query builder

        if entity == "users":
            query = select(User).offset(skip).limit(limit)

            if "store_id" in filters:
                query = query.where(User.store_id == filters["store_id"])
            if "status" in filters:
                query = query.where(User.status == filters["status"])

            result = await self.session.execute(query)
            users = result.scalars().all()

            rows = []
            for user in users:
                row = {}
                for col in columns:
                    if col == "id":
                        row[col] = user.id
                    elif col == "full_name":
                        row[col] = f"{user.first_name} {user.last_name}"
                    elif col == "phone":
                        row[col] = user.phone
                    elif col == "position":
                        row[col] = user.position
                    elif col == "status":
                        row[col] = user.status
                    elif col == "created_at":
                        row[col] = user.created_at.isoformat() if user.created_at else None
                rows.append(row)

            # Get total count
            count_result = await self.session.execute(select(func.count(User.id)))
            total = count_result.scalar()

            return {"rows": rows, "total": total}

        elif entity == "enrollments":
            query = (
                select(Enrollment, User, Course)
                .join(User, Enrollment.user_id == User.id)
                .join(Course, Enrollment.course_id == Course.id)
                .offset(skip)
                .limit(limit)
            )

            if "store_id" in filters:
                query = query.where(User.store_id == filters["store_id"])
            if "status" in filters:
                query = query.where(Enrollment.status == filters["status"])

            result = await self.session.execute(query)

            rows = []
            for enrollment, user, course in result.all():
                row = {}
                for col in columns:
                    if col == "user_name":
                        row[col] = f"{user.first_name} {user.last_name}"
                    elif col == "course_name":
                        row[col] = course.title_ru
                    elif col == "status":
                        row[col] = enrollment.status
                    elif col == "progress_percent":
                        row[col] = enrollment.progress_percent
                    elif col == "assigned_at":
                        row[col] = enrollment.assigned_at.isoformat() if enrollment.assigned_at else None
                    elif col == "deadline":
                        row[col] = enrollment.deadline.isoformat() if enrollment.deadline else None
                    elif col == "completed_at":
                        row[col] = enrollment.completed_at.isoformat() if enrollment.completed_at else None
                rows.append(row)

            count_result = await self.session.execute(select(func.count(Enrollment.id)))
            total = count_result.scalar()

            return {"rows": rows, "total": total}

        return {"rows": [], "total": 0}


class BIIntegrationService:
    """Service for BI tool integration."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_connection(
        self,
        user_id: int,
        name: str,
        bi_tool: str,
        allowed_datasets: Optional[List[str]] = None,
        rate_limit_per_minute: int = 60
    ) -> Dict[str, Any]:
        """Create a new BI connection with API key."""
        # Generate API key
        api_key = secrets.token_urlsafe(32)
        api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()

        connection = BIConnection(
            name=name,
            bi_tool=bi_tool,
            api_key=api_key_hash,
            api_key_prefix=api_key[:8],
            allowed_datasets_json=json.dumps(allowed_datasets) if allowed_datasets else None,
            rate_limit_per_minute=rate_limit_per_minute,
            created_by=user_id
        )
        self.session.add(connection)
        await self.session.commit()
        await self.session.refresh(connection)

        return {
            "connection_id": connection.id,
            "api_key": api_key,  # Only shown once!
            "api_key_prefix": connection.api_key_prefix,
            "name": connection.name
        }

    async def validate_api_key(self, api_key: str) -> Optional[BIConnection]:
        """Validate API key and return connection."""
        api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()

        result = await self.session.execute(
            select(BIConnection).where(
                and_(
                    BIConnection.api_key == api_key_hash,
                    BIConnection.is_active == True
                )
            )
        )
        return result.scalar_one_or_none()

    async def get_datasets(self) -> List[Dict[str, Any]]:
        """Get available datasets for BI tools."""
        result = await self.session.execute(
            select(BIDataset).where(BIDataset.is_active == True)
        )
        datasets = result.scalars().all()

        return [
            {
                "name": ds.name,
                "description": ds.description_en or ds.description_ru,
                "schema": json.loads(ds.columns_schema),
                "cache_ttl": ds.cache_ttl_seconds
            }
            for ds in datasets
        ]

    async def query_dataset(
        self,
        connection: BIConnection,
        dataset_name: str,
        params: Optional[Dict] = None,
        client_ip: Optional[str] = None
    ) -> Dict[str, Any]:
        """Query a dataset for BI tools."""
        start_time = utc_now()

        # Check if dataset is allowed
        allowed = json.loads(connection.allowed_datasets_json) if connection.allowed_datasets_json else None
        if allowed and dataset_name not in allowed:
            return {"error": "Dataset not allowed for this connection"}

        # Get dataset
        result = await self.session.execute(
            select(BIDataset).where(
                and_(
                    BIDataset.name == dataset_name,
                    BIDataset.is_active == True
                )
            )
        )
        dataset = result.scalar_one_or_none()
        if not dataset:
            return {"error": "Dataset not found"}

        # Execute query based on dataset
        data = await self._execute_dataset_query(dataset, params)

        # Log request
        response_time = int((utc_now() - start_time).total_seconds() * 1000)
        log = BIRequestLog(
            connection_id=connection.id,
            dataset_name=dataset_name,
            request_params_json=json.dumps(params) if params else None,
            row_count=len(data.get("rows", [])),
            response_time_ms=response_time,
            client_ip=client_ip
        )
        self.session.add(log)

        # Update connection stats
        connection.total_requests += 1
        connection.last_request_at = utc_now()

        await self.session.commit()

        return data

    async def _execute_dataset_query(
        self,
        dataset: BIDataset,
        params: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """Execute query for a dataset."""
        # This is a simplified implementation
        # In production, you'd cache results and use proper query execution

        if dataset.name == "users_overview":
            result = await self.session.execute(
                select(
                    User.id,
                    User.first_name,
                    User.last_name,
                    User.position,
                    User.store_id,
                    Store.name.label("store_name"),
                    User.status,
                    User.created_at
                )
                .join(Store, User.store_id == Store.id, isouter=True)
            )
            rows = [
                {
                    "user_id": r.id,
                    "first_name": r.first_name,
                    "last_name": r.last_name,
                    "position": r.position,
                    "store_id": r.store_id,
                    "store_name": r.store_name,
                    "status": r.status,
                    "created_at": r.created_at.isoformat() if r.created_at else None
                }
                for r in result.all()
            ]
            return {"rows": rows, "schema": json.loads(dataset.columns_schema)}

        elif dataset.name == "learning_metrics":
            result = await self.session.execute(
                select(
                    Store.id.label("store_id"),
                    Store.name.label("store_name"),
                    func.count(Enrollment.id).label("total_enrollments"),
                    func.count(Enrollment.id).filter(
                        Enrollment.status == EnrollmentStatus.COMPLETED
                    ).label("completed"),
                    func.avg(Enrollment.progress_percent).label("avg_progress")
                )
                .join(User, User.store_id == Store.id)
                .join(Enrollment, Enrollment.user_id == User.id)
                .group_by(Store.id, Store.name)
            )
            rows = [
                {
                    "store_id": r.store_id,
                    "store_name": r.store_name,
                    "total_enrollments": r.total_enrollments,
                    "completed": r.completed,
                    "completion_rate": round(r.completed / r.total_enrollments * 100, 1) if r.total_enrollments > 0 else 0,
                    "avg_progress": round(r.avg_progress, 1) if r.avg_progress else 0
                }
                for r in result.all()
            ]
            return {"rows": rows, "schema": json.loads(dataset.columns_schema)}

        return {"rows": [], "schema": {}}

    async def get_connection_stats(self, connection_id: int) -> Dict[str, Any]:
        """Get usage statistics for a connection."""
        # Get connection
        result = await self.session.execute(
            select(BIConnection).where(BIConnection.id == connection_id)
        )
        connection = result.scalar_one_or_none()
        if not connection:
            return {}

        # Get request stats
        today = date.today()
        week_ago = today - timedelta(days=7)

        result = await self.session.execute(
            select(
                func.count(BIRequestLog.id),
                func.avg(BIRequestLog.response_time_ms)
            )
            .where(
                and_(
                    BIRequestLog.connection_id == connection_id,
                    BIRequestLog.created_at >= datetime.combine(week_ago, datetime.min.time())
                )
            )
        )
        row = result.one()

        return {
            "connection_id": connection_id,
            "name": connection.name,
            "total_requests": connection.total_requests,
            "last_request_at": connection.last_request_at.isoformat() if connection.last_request_at else None,
            "requests_last_7_days": row[0] or 0,
            "avg_response_time_ms": round(row[1], 1) if row[1] else 0
        }
