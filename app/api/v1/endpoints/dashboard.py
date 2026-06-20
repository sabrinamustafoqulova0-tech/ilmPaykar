"""
Dashboard and Advanced Analytics API endpoints.
"""

from datetime import date, datetime, timedelta
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, status, Query, Request, Header
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field
import json

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.dashboard import DashboardType
from app.utils.datetime_utils import utc_now
from app.services.dashboard_service import (
    StoreManagerDashboardService, ReportBuilderService, BIIntegrationService
)
from app.schemas.common import MessageResponse

router = APIRouter()


def get_store_dashboard_service(session: AsyncSession = Depends(get_session)) -> StoreManagerDashboardService:
    return StoreManagerDashboardService(session)


def get_report_service(session: AsyncSession = Depends(get_session)) -> ReportBuilderService:
    return ReportBuilderService(session)


def get_bi_service(session: AsyncSession = Depends(get_session)) -> BIIntegrationService:
    return BIIntegrationService(session)


# ============ Schemas ============

class ReportTemplateCreate(BaseModel):
    name_ru: str = Field(max_length=200)
    base_entity: str = Field(max_length=50)
    columns: List[str]
    filters: Optional[dict] = None
    grouping: Optional[List[str]] = None
    sorting: Optional[List[dict]] = None
    aggregations: Optional[dict] = None


class ReportExecuteRequest(BaseModel):
    filters: Optional[dict] = None
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=1000)


class BIConnectionCreate(BaseModel):
    name: str = Field(max_length=200)
    bi_tool: str = Field(max_length=50)
    allowed_datasets: Optional[List[str]] = None
    rate_limit_per_minute: int = Field(default=60, ge=1, le=1000)


# ============ Store Manager Dashboard ============

@router.get("/store-manager/overview")
async def get_store_overview(
    store_id: Optional[int] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    current_user: User = Depends(get_current_user_required),
    service: StoreManagerDashboardService = Depends(get_store_dashboard_service)
):
    """Get store overview metrics."""
    # Use user's store if not specified
    if store_id is None:
        store_id = current_user.store_id

    if not store_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Store ID required"
        )

    # Check access (user must be from this store or admin)
    if current_user.store_id != store_id:
        if current_user.system_role not in [
            SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN
        ]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to this store"
            )

    return await service.get_store_overview(store_id, date_from, date_to)


@router.get("/store-manager/top-employees")
async def get_top_employees(
    store_id: Optional[int] = None,
    metric: str = Query("points", pattern="^(points|completions)$"),
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user_required),
    service: StoreManagerDashboardService = Depends(get_store_dashboard_service)
):
    """Get top performing employees in store."""
    if store_id is None:
        store_id = current_user.store_id

    if not store_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Store ID required")

    return await service.get_top_employees(store_id, limit, metric)


@router.get("/store-manager/problems")
async def get_problem_areas(
    store_id: Optional[int] = None,
    current_user: User = Depends(get_current_user_required),
    service: StoreManagerDashboardService = Depends(get_store_dashboard_service)
):
    """Get areas that need attention in store."""
    if store_id is None:
        store_id = current_user.store_id

    if not store_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Store ID required")

    return await service.get_problem_areas(store_id)


@router.get("/store-manager/comparison")
async def compare_stores(
    store_id: Optional[int] = None,
    metric: str = Query("completion_rate", pattern="^(completion_rate|avg_points)$"),
    current_user: User = Depends(get_current_user_required),
    service: StoreManagerDashboardService = Depends(get_store_dashboard_service)
):
    """Compare store with others."""
    if store_id is None:
        store_id = current_user.store_id

    if not store_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Store ID required")

    return await service.compare_with_other_stores(store_id, metric)


# ============ Report Builder ============

@router.get("/reports/entities")
async def get_report_entities(
    current_user: User = Depends(get_current_user_required),
    service: ReportBuilderService = Depends(get_report_service)
):
    """Get available entities for report building."""
    return await service.get_available_entities()


@router.get("/reports/entities/{entity}/fields")
async def get_entity_fields(
    entity: str,
    current_user: User = Depends(get_current_user_required),
    service: ReportBuilderService = Depends(get_report_service)
):
    """Get available fields for an entity."""
    fields = await service.get_entity_fields(entity)
    if not fields:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entity not found")
    return fields


@router.get("/reports/templates")
async def list_report_templates(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session)
):
    """List available report templates."""
    from sqlalchemy import select, func, or_
    from app.models.dashboard import ReportTemplate

    # User can see their own templates, public templates, and system templates
    conditions = or_(
        ReportTemplate.created_by == current_user.id,
        ReportTemplate.is_public == True,
        ReportTemplate.is_system == True
    )

    count_result = await session.execute(
        select(func.count(ReportTemplate.id)).where(conditions)
    )
    total = count_result.scalar()

    result = await session.execute(
        select(ReportTemplate)
        .where(conditions)
        .order_by(ReportTemplate.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    templates = result.scalars().all()

    return {
        "items": [
            {
                "id": t.id,
                "name_ru": t.name_ru,
                "base_entity": t.base_entity,
                "is_system": t.is_system,
                "is_public": t.is_public,
                "created_by": t.created_by,
                "created_at": t.created_at
            }
            for t in templates
        ],
        "total": total
    }


@router.post("/reports/templates")
async def create_report_template(
    data: ReportTemplateCreate,
    current_user: User = Depends(get_current_user_required),
    service: ReportBuilderService = Depends(get_report_service)
):
    """Create a custom report template."""
    template = await service.create_template(
        user_id=current_user.id,
        name_ru=data.name_ru,
        base_entity=data.base_entity,
        columns=data.columns,
        filters=data.filters,
        grouping=data.grouping,
        sorting=data.sorting,
        aggregations=data.aggregations
    )
    return template


@router.get("/reports/templates/{template_id}")
async def get_report_template(
    template_id: int,
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session)
):
    """Get report template details."""
    from sqlalchemy import select
    from app.models.dashboard import ReportTemplate

    result = await session.execute(
        select(ReportTemplate).where(ReportTemplate.id == template_id)
    )
    template = result.scalar_one_or_none()

    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")

    # Check access
    if template.created_by != current_user.id and not template.is_public and not template.is_system:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    return {
        "id": template.id,
        "name_ru": template.name_ru,
        "description_ru": template.description_ru,
        "base_entity": template.base_entity,
        "columns": json.loads(template.columns_json),
        "filters": json.loads(template.filters_json) if template.filters_json else None,
        "grouping": json.loads(template.grouping_json) if template.grouping_json else None,
        "sorting": json.loads(template.sorting_json) if template.sorting_json else None,
        "aggregations": json.loads(template.aggregations_json) if template.aggregations_json else None,
        "is_system": template.is_system,
        "is_public": template.is_public,
        "created_at": template.created_at
    }


@router.post("/reports/templates/{template_id}/execute")
async def execute_report(
    template_id: int,
    data: ReportExecuteRequest,
    current_user: User = Depends(get_current_user_required),
    service: ReportBuilderService = Depends(get_report_service)
):
    """Execute a report template."""
    result = await service.execute_report(
        template_id=template_id,
        user_id=current_user.id,
        filters=data.filters,
        skip=data.skip,
        limit=data.limit
    )

    if "error" in result:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["error"])

    return result


@router.delete("/reports/templates/{template_id}")
async def delete_report_template(
    template_id: int,
    current_user: User = Depends(get_current_user_required),
    session: AsyncSession = Depends(get_session)
):
    """Delete a report template."""
    from sqlalchemy import select
    from app.models.dashboard import ReportTemplate

    result = await session.execute(
        select(ReportTemplate).where(ReportTemplate.id == template_id)
    )
    template = result.scalar_one_or_none()

    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")

    if template.is_system:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete system templates")

    if template.created_by != current_user.id:
        # Check if admin
        if current_user.system_role not in [SystemRoles.SYS_ADMIN]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    await session.delete(template)
    await session.commit()

    return MessageResponse(success=True, message="Template deleted")


# ============ BI Integration ============

@router.post(
    "/bi/connections",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN]))]
)
async def create_bi_connection(
    data: BIConnectionCreate,
    current_user: User = Depends(get_current_user_required),
    service: BIIntegrationService = Depends(get_bi_service)
):
    """Create a BI connection (admin only). Returns API key once."""
    result = await service.create_connection(
        user_id=current_user.id,
        name=data.name,
        bi_tool=data.bi_tool,
        allowed_datasets=data.allowed_datasets,
        rate_limit_per_minute=data.rate_limit_per_minute
    )
    return result


@router.get(
    "/bi/connections",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN]))]
)
async def list_bi_connections(
    session: AsyncSession = Depends(get_session)
):
    """List BI connections (admin only)."""
    from sqlalchemy import select
    from app.models.dashboard import BIConnection

    result = await session.execute(
        select(BIConnection).order_by(BIConnection.created_at.desc())
    )
    connections = result.scalars().all()

    return [
        {
            "id": c.id,
            "name": c.name,
            "bi_tool": c.bi_tool,
            "api_key_prefix": c.api_key_prefix,
            "is_active": c.is_active,
            "total_requests": c.total_requests,
            "last_request_at": c.last_request_at,
            "created_at": c.created_at
        }
        for c in connections
    ]


@router.get(
    "/bi/connections/{connection_id}/stats",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN]))]
)
async def get_bi_connection_stats(
    connection_id: int,
    service: BIIntegrationService = Depends(get_bi_service)
):
    """Get BI connection usage stats (admin only)."""
    stats = await service.get_connection_stats(connection_id)
    if not stats:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection not found")
    return stats


@router.delete(
    "/bi/connections/{connection_id}",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN]))]
)
async def deactivate_bi_connection(
    connection_id: int,
    session: AsyncSession = Depends(get_session)
):
    """Deactivate a BI connection (admin only)."""
    from sqlalchemy import select
    from app.models.dashboard import BIConnection

    result = await session.execute(
        select(BIConnection).where(BIConnection.id == connection_id)
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection not found")

    from app.utils.datetime_utils import utc_now
    connection.is_active = False
    connection.updated_at = utc_now()
    await session.commit()

    return MessageResponse(success=True, message="Connection deactivated")


# ============ BI Public API (authenticated via API key) ============

@router.get("/bi/datasets")
async def list_bi_datasets(
    request: Request,
    x_api_key: str = Header(..., alias="X-API-Key"),
    service: BIIntegrationService = Depends(get_bi_service)
):
    """List available datasets (BI API key auth)."""
    connection = await service.validate_api_key(x_api_key)
    if not connection:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    return await service.get_datasets()


@router.get("/bi/datasets/{dataset_name}")
async def query_bi_dataset(
    request: Request,
    dataset_name: str,
    x_api_key: str = Header(..., alias="X-API-Key"),
    service: BIIntegrationService = Depends(get_bi_service)
):
    """Query a dataset (BI API key auth)."""
    connection = await service.validate_api_key(x_api_key)
    if not connection:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    # Get client IP
    client_ip = request.client.host if request.client else None

    result = await service.query_dataset(
        connection=connection,
        dataset_name=dataset_name,
        params=dict(request.query_params),
        client_ip=client_ip
    )

    if "error" in result:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["error"])

    return result


# ============ Executive Dashboard ============

@router.get(
    "/executive/overview",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN]))]
)
async def get_executive_overview(
    store_id: Optional[int] = Query(None, ge=1),
    session: AsyncSession = Depends(get_session)
):
    """Get executive-level overview metrics."""
    from sqlalchemy import select, func, and_
    from app.models.store import Store
    from app.models.course import Course, CourseStatus
    from app.models.learning_path import Enrollment, EnrollmentStatus
    from app.models.gamification import PointTransaction

    user_conditions = []
    if store_id is not None:
        user_conditions.append(User.store_id == store_id)

    # Total users
    result = await session.execute(
        select(func.count(User.id)).where(*user_conditions)
    )
    total_users = result.scalar() or 0

    # Active users (users with at least one enrollment)
    result = await session.execute(
        select(func.count(func.distinct(Enrollment.user_id)))
        .where(
            Enrollment.user_id.in_(
                select(User.id).where(*user_conditions)
            )
        )
    )
    active_users = result.scalar() or 0

    # Total courses
    result = await session.execute(select(func.count(Course.id)))
    total_courses = result.scalar() or 0

    # Published courses
    result = await session.execute(
        select(func.count(Course.id)).where(Course.status == CourseStatus.PUBLISHED)
    )
    published_courses = result.scalar() or 0

    # Average completion rate
    result = await session.execute(
        select(
            func.count(Enrollment.id).filter(Enrollment.status == EnrollmentStatus.COMPLETED),
            func.count(Enrollment.id)
        )
        .where(
            Enrollment.user_id.in_(
                select(User.id).where(*user_conditions)
            )
        )
    )
    row = result.one()
    avg_completion_rate = round((row[0] / row[1] * 100) if row[1] > 0 else 0, 1)

    # Total points issued
    result = await session.execute(
        select(func.sum(PointTransaction.points)).where(
            PointTransaction.points > 0,
            PointTransaction.user_id.in_(
                select(User.id).where(*user_conditions)
            )
        )
    )
    total_points_issued = result.scalar() or 0

    # Store stats
    # Get all stores
    store_query = select(Store)
    if store_id is not None:
        store_query = store_query.where(Store.id == store_id)
    result = await session.execute(store_query.order_by(Store.name_ru))
    stores = result.scalars().all()

    store_stats = []
    for store in stores:
        # Users count per store
        r = await session.execute(
            select(func.count(User.id)).where(User.store_id == store.id)
        )
        users_count = r.scalar() or 0

        if users_count == 0:
            continue

        # Avg completion per store
        r = await session.execute(
            select(
                func.count(Enrollment.id).filter(Enrollment.status == EnrollmentStatus.COMPLETED),
                func.count(Enrollment.id)
            ).where(Enrollment.user_id.in_(
                select(User.id).where(User.store_id == store.id)
            ))
        )
        row = r.one()
        avg_completion = round((row[0] / row[1] * 100) if row[1] > 0 else 0, 1)

        # Total points per store
        r = await session.execute(
            select(func.coalesce(func.sum(PointTransaction.points), 0)).where(
                and_(
                    PointTransaction.points > 0,
                    PointTransaction.user_id.in_(
                        select(User.id).where(User.store_id == store.id)
                    )
                )
            )
        )
        total_points = r.scalar() or 0

        store_stats.append({
            "store_id": store.id,
            "store_name": store.name_ru,
            "users_count": users_count,
            "avg_completion": avg_completion,
            "total_points": total_points,
        })

    return {
        "total_users": total_users,
        "active_users": active_users,
        "total_courses": total_courses,
        "published_courses": published_courses,
        "avg_completion_rate": avg_completion_rate,
        "total_points_issued": total_points_issued,
        "store_stats": store_stats,
    }


@router.get(
    "/executive/trends",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN]))]
)
async def get_trends(
    metric: str = Query("completions", pattern="^(completions|enrollments|users|points)$"),
    period: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
    days: int = Query(30, ge=7, le=365),
    store_id: Optional[int] = Query(None, ge=1),
    session: AsyncSession = Depends(get_session)
):
    """Get trend data for charts."""
    from sqlalchemy import select, func, and_
    from app.models.learning_path import Enrollment, EnrollmentStatus
    from app.models.gamification import PointTransaction

    end_date = date.today()
    start_date = end_date - timedelta(days=days)
    start_dt = datetime.combine(start_date, datetime.min.time())
    scoped_user_ids = select(User.id)
    if store_id is not None:
        scoped_user_ids = scoped_user_ids.where(User.store_id == store_id)

    data_points = []

    def bucket_expr(field):
        if period == "weekly":
            return func.date_trunc("week", field)
        if period == "monthly":
            return func.date_trunc("month", field)
        return func.date(field)

    def serialize_bucket(value):
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.date().isoformat()
        return value.isoformat()

    if metric == "completions":
        bucket = bucket_expr(Enrollment.completed_at)
        result = await session.execute(
            select(
                bucket.label("date"),
                func.count(Enrollment.id).label("count")
            )
            .where(
                and_(
                    Enrollment.status == EnrollmentStatus.COMPLETED,
                    Enrollment.completed_at >= start_dt,
                    Enrollment.user_id.in_(scoped_user_ids),
                )
            )
            .group_by(bucket)
            .order_by(bucket)
        )
        for row in result.all():
            data_points.append({"date": serialize_bucket(row.date), "value": row.count})

    elif metric == "enrollments":
        bucket = bucket_expr(Enrollment.assigned_at)
        result = await session.execute(
            select(
                bucket.label("date"),
                func.count(Enrollment.id).label("count")
            )
            .where(
                Enrollment.assigned_at >= start_dt,
                Enrollment.user_id.in_(scoped_user_ids),
            )
            .group_by(bucket)
            .order_by(bucket)
        )
        for row in result.all():
            data_points.append({"date": serialize_bucket(row.date), "value": row.count})

    elif metric == "users":
        bucket = bucket_expr(User.created_at)
        user_conditions = [User.created_at >= start_dt]
        if store_id is not None:
            user_conditions.append(User.store_id == store_id)
        result = await session.execute(
            select(
                bucket.label("date"),
                func.count(User.id).label("count")
            )
            .where(*user_conditions)
            .group_by(bucket)
            .order_by(bucket)
        )
        for row in result.all():
            data_points.append({"date": serialize_bucket(row.date), "value": row.count})

    elif metric == "points":
        bucket = bucket_expr(PointTransaction.created_at)
        result = await session.execute(
            select(
                bucket.label("date"),
                func.sum(PointTransaction.points).label("total")
            )
            .where(
                PointTransaction.created_at >= start_dt,
                PointTransaction.points > 0,
                PointTransaction.user_id.in_(scoped_user_ids),
            )
            .group_by(bucket)
            .order_by(bucket)
        )
        for row in result.all():
            data_points.append({"date": serialize_bucket(row.date), "value": row.total or 0})

    return {
        "metric": metric,
        "period": period,
        "data": data_points
    }


@router.get(
    "/executive/learning-stats",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN]))]
)
async def get_learning_stats(
    days: int = Query(30, ge=7, le=365),
    store_id: Optional[int] = Query(None, ge=1),
    course_id: Optional[int] = Query(None, ge=1),
    activity_key: Optional[str] = Query(None),
    module_type: Optional[str] = Query(None),
    top_courses_limit: int = Query(30, ge=5, le=100),
    session: AsyncSession = Depends(get_session)
):
    """Comprehensive learning analytics: courses, SCORM, modules, funnel, activity."""
    from sqlalchemy import select, func, and_, case, or_, inspect
    from app.activities import get_activity_definition, normalize_activity_key
    from app.models.course import Course, CourseStatus, CourseModule
    from app.models.learning_path import (
        Enrollment, CourseProgress, ModuleProgress, ProgressStatus
    )
    from app.models.quiz import QuizAttempt, Quiz

    start_date = date.today() - timedelta(days=days)
    start_dt = datetime.combine(start_date, datetime.min.time())
    previous_start_dt = start_dt - timedelta(days=days)

    connection = await session.connection()
    course_module_columns = await connection.run_sync(
        lambda sync_conn: {
            col["name"] for col in inspect(sync_conn).get_columns("course_modules")
        }
    )
    has_activity_key_column = "activity_key" in course_module_columns

    def build_window_clause(field, start, end=None):
        clauses = [field >= start]
        if end is not None:
            clauses.append(field < end)
        return and_(*clauses)

    resolved_activity_key = normalize_activity_key(activity_key, module_type)
    if (activity_key is not None or module_type is not None) and resolved_activity_key is None:
        raise HTTPException(status_code=400, detail="Unsupported activity_key or module_type")

    def build_module_activity_clause(key: str):
        definition = get_activity_definition(key)
        clauses = []
        if has_activity_key_column:
            clauses.append(CourseModule.activity_key == key)
        if definition is not None and definition.legacy_module_type is not None:
            clauses.append(CourseModule.module_type == definition.legacy_module_type.value)
        elif not has_activity_key_column:
            clauses.append(CourseModule.module_type == key)
        return or_(*clauses)

    selected_module_clause = (
        build_module_activity_clause(resolved_activity_key)
        if resolved_activity_key is not None
        else None
    )
    scorm_module_clause = build_module_activity_clause("scorm")

    scoped_user_ids = select(User.id)
    if store_id is not None:
        scoped_user_ids = scoped_user_ids.where(User.store_id == store_id)

    scoped_course_ids = select(Course.id).where(Course.status == CourseStatus.PUBLISHED)
    if course_id is not None:
        scoped_course_ids = scoped_course_ids.where(Course.id == course_id)
    if selected_module_clause is not None:
        scoped_course_ids = scoped_course_ids.where(
            Course.id.in_(
                select(CourseModule.course_id).where(selected_module_clause)
            )
        )

    course_progress_scope = [
        CourseProgress.course_id.in_(scoped_course_ids),
    ]
    if store_id is not None:
        course_progress_scope.append(CourseProgress.user_id.in_(scoped_user_ids))

    module_scope = [
        CourseModule.course_id.in_(scoped_course_ids),
    ]
    if selected_module_clause is not None:
        module_scope.append(selected_module_clause)

    module_progress_scope = list(module_scope)
    if store_id is not None:
        module_progress_scope.append(ModuleProgress.user_id.in_(scoped_user_ids))

    quiz_scope = [
        Quiz.course_module_id == CourseModule.id,
        CourseModule.course_id.in_(scoped_course_ids),
    ]
    if selected_module_clause is not None:
        quiz_scope.append(selected_module_clause)
    if store_id is not None:
        quiz_scope.append(QuizAttempt.user_id.in_(scoped_user_ids))

    # ── Enrollment funnel ──
    total_enrolled = (await session.execute(
        select(func.count(func.distinct(Enrollment.user_id)))
        .join(CourseProgress, CourseProgress.enrollment_id == Enrollment.id)
        .where(*course_progress_scope)
    )).scalar() or 0

    started_users = (await session.execute(
        select(func.count(func.distinct(CourseProgress.user_id)))
        .where(
            *course_progress_scope,
            CourseProgress.progress_percent > 0,
        )
    )).scalar() or 0

    completed_users = (await session.execute(
        select(func.count(func.distinct(CourseProgress.user_id)))
        .where(
            *course_progress_scope,
            CourseProgress.status == ProgressStatus.COMPLETED,
        )
    )).scalar() or 0

    active_user_conditions = [User.is_active == True]
    if store_id is not None:
        active_user_conditions.append(User.store_id == store_id)
    total_active_users = (await session.execute(
        select(func.count(User.id)).where(*active_user_conditions)
    )).scalar() or 0

    # ── Course stats ──
    total_course_progress = (await session.execute(
        select(func.count(CourseProgress.id))
        .where(*course_progress_scope)
    )).scalar() or 0

    completed_courses = (await session.execute(
        select(func.count(CourseProgress.id))
        .where(
            *course_progress_scope,
            CourseProgress.status == ProgressStatus.COMPLETED,
        )
    )).scalar() or 0

    in_progress_courses = (await session.execute(
        select(func.count(CourseProgress.id))
        .where(
            *course_progress_scope,
            CourseProgress.status == ProgressStatus.IN_PROGRESS,
        )
    )).scalar() or 0

    # Total learning time (all time)
    total_time_result = (await session.execute(
        select(func.coalesce(func.sum(ModuleProgress.time_spent_seconds), 0))
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(*module_progress_scope)
    )).scalar() or 0
    total_learning_hours = round(total_time_result / 3600, 1)

    # Learning time in period
    period_time_result = (await session.execute(
        select(func.coalesce(func.sum(ModuleProgress.time_spent_seconds), 0))
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(
            *module_progress_scope,
            ModuleProgress.updated_at >= start_dt,
        )
    )).scalar() or 0
    period_learning_hours = round(period_time_result / 3600, 1)

    # ── Module type breakdown ──
    module_activity_expr = (
        func.coalesce(CourseModule.activity_key, CourseModule.module_type)
        if has_activity_key_column
        else CourseModule.module_type
    )
    module_types_result = await session.execute(
        select(
            module_activity_expr.label("activity_key"),
            func.count(CourseModule.id).label("total_modules"),
            func.count(ModuleProgress.id).filter(
                ModuleProgress.status == ProgressStatus.COMPLETED
            ).label("completions"),
            func.count(func.distinct(ModuleProgress.user_id)).label("unique_learners"),
            func.coalesce(func.avg(ModuleProgress.time_spent_seconds), 0).label("avg_time"),
            func.coalesce(func.avg(
                case(
                    (ModuleProgress.score.isnot(None), ModuleProgress.score),
                    else_=None
                )
            ), 0).label("avg_score"),
        )
        .outerjoin(ModuleProgress, ModuleProgress.course_module_id == CourseModule.id)
        .where(*module_scope)
        .group_by(module_activity_expr)
    )

    module_type_labels = {
        "scorm": "SCORM",
        "video": "Видео",
        "h5p": "H5P",
        "quiz": "Тест",
        "survey": "Опрос",
        "assignment": "Задание",
        "text": "Текст",
        "file": "Файл",
    }

    module_types = []
    scorm_stats = None
    for row in module_types_result.all():
        row_activity_key = row.activity_key
        entry = {
            "type": row_activity_key,
            "activity_key": row_activity_key,
            "module_type": row_activity_key,
            "label": module_type_labels.get(row_activity_key, row_activity_key),
            "total_modules": row.total_modules,
            "completions": row.completions or 0,
            "unique_learners": row.unique_learners or 0,
            "avg_time_minutes": round((row.avg_time or 0) / 60, 1),
            "avg_score": round(row.avg_score or 0, 1),
        }
        module_types.append(entry)

        if row_activity_key == "scorm":
            # Extra SCORM details
            scorm_completed = (await session.execute(
                select(func.count(ModuleProgress.id))
                .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
                .where(
                    *module_progress_scope,
                    scorm_module_clause,
                    ModuleProgress.status == ProgressStatus.COMPLETED,
                )
            )).scalar() or 0

            scorm_started = (await session.execute(
                select(func.count(ModuleProgress.id))
                .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
                .where(
                    *module_progress_scope,
                    scorm_module_clause,
                    ModuleProgress.status != ProgressStatus.NOT_STARTED,
                )
            )).scalar() or 0

            scorm_passed = (await session.execute(
                select(func.count(ModuleProgress.id))
                .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
                .where(
                    *module_progress_scope,
                    scorm_module_clause,
                    ModuleProgress.passed == True,
                )
            )).scalar() or 0

            scorm_total_attempts = (await session.execute(
                select(func.coalesce(func.sum(ModuleProgress.attempts), 0))
                .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
                .where(
                    *module_progress_scope,
                    scorm_module_clause,
                )
            )).scalar() or 0

            scorm_stats = {
                "total_modules": row.total_modules,
                "total_launches": scorm_started,
                "total_completions": scorm_completed,
                "total_passed": scorm_passed,
                "total_attempts": scorm_total_attempts,
                "completion_rate": round((scorm_completed / scorm_started * 100) if scorm_started > 0 else 0, 1),
                "pass_rate": round((scorm_passed / scorm_completed * 100) if scorm_completed > 0 else 0, 1),
                "avg_score": round(row.avg_score or 0, 1),
                "avg_time_minutes": round((row.avg_time or 0) / 60, 1),
                "unique_learners": row.unique_learners or 0,
            }

    # ── Top courses by learner count ──
    top_courses_result = await session.execute(
        select(
            Course.id,
            Course.title_ru,
            Course.course_type,
            func.count(CourseProgress.id).label("learners"),
            func.count(CourseProgress.id).filter(
                CourseProgress.status == ProgressStatus.COMPLETED
            ).label("completed"),
            func.coalesce(func.avg(CourseProgress.progress_percent), 0).label("avg_progress"),
            func.coalesce(func.avg(
                case(
                    (CourseProgress.score.isnot(None), CourseProgress.score),
                    else_=None
                )
            ), 0).label("avg_score"),
            func.coalesce(func.sum(CourseProgress.time_spent_seconds), 0).label("total_time"),
        )
        .join(CourseProgress, CourseProgress.course_id == Course.id)
        .where(
            Course.status == CourseStatus.PUBLISHED,
            *course_progress_scope,
        )
        .group_by(Course.id)
        .order_by(func.count(CourseProgress.id).desc())
        .limit(top_courses_limit)
    )

    top_courses = []
    for row in top_courses_result.all():
        learners = row.learners or 0
        completed = row.completed or 0
        top_courses.append({
            "course_id": row.id,
            "title": row.title_ru,
            "course_type": row.course_type,
            "learners": learners,
            "completed": completed,
            "completion_rate": round((completed / learners * 100) if learners > 0 else 0, 1),
            "avg_progress": round(row.avg_progress or 0, 1),
            "avg_score": round(row.avg_score or 0, 1),
            "total_hours": round((row.total_time or 0) / 3600, 1),
        })

    # ── Daily activity (last N days) ──
    daily_activity = []
    # Module completions per day
    activity_result = await session.execute(
        select(
            func.date(ModuleProgress.completed_at).label("day"),
            func.count(ModuleProgress.id).label("module_completions"),
            func.count(func.distinct(ModuleProgress.user_id)).label("active_learners"),
            func.coalesce(func.sum(ModuleProgress.time_spent_seconds), 0).label("seconds"),
        )
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(
            *module_progress_scope,
            ModuleProgress.completed_at >= start_dt,
            ModuleProgress.status == ProgressStatus.COMPLETED,
        )
        .group_by(func.date(ModuleProgress.completed_at))
        .order_by(func.date(ModuleProgress.completed_at))
    )
    for row in activity_result.all():
        daily_activity.append({
            "date": row.day.isoformat() if row.day else None,
            "module_completions": row.module_completions or 0,
            "active_learners": row.active_learners or 0,
            "learning_minutes": round((row.seconds or 0) / 60),
        })

    # ── Quiz stats ──
    if resolved_activity_key is not None and resolved_activity_key != "quiz":
        quiz_total = 0
        quiz_passed = 0
        quiz_avg_score_r = 0
    else:
        quiz_total = (await session.execute(
            select(func.count(QuizAttempt.id))
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .where(
                QuizAttempt.status == "completed",
                *quiz_scope,
            )
        )).scalar() or 0

        quiz_passed = (await session.execute(
            select(func.count(QuizAttempt.id))
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .where(
                QuizAttempt.status == "completed",
                QuizAttempt.passed == True,
                *quiz_scope,
            )
        )).scalar() or 0

        quiz_avg_score_r = (await session.execute(
            select(func.avg(QuizAttempt.score_percent))
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .where(
                QuizAttempt.status == "completed",
                QuizAttempt.score_percent.isnot(None),
                *quiz_scope,
            )
        )).scalar()
    quiz_avg_score = round(quiz_avg_score_r or 0, 1)

    quiz_stats = {
        "total_attempts": quiz_total,
        "passed": quiz_passed,
        "pass_rate": round((quiz_passed / quiz_total * 100) if quiz_total > 0 else 0, 1),
        "avg_score": quiz_avg_score,
    }

    # ── Period-over-period comparison ──
    current_active_learners = (await session.execute(
        select(func.count(func.distinct(ModuleProgress.user_id)))
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(
            *module_progress_scope,
            build_window_clause(ModuleProgress.updated_at, start_dt),
            ModuleProgress.status != ProgressStatus.NOT_STARTED,
        )
    )).scalar() or 0

    previous_active_learners = (await session.execute(
        select(func.count(func.distinct(ModuleProgress.user_id)))
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(
            *module_progress_scope,
            build_window_clause(ModuleProgress.updated_at, previous_start_dt, start_dt),
            ModuleProgress.status != ProgressStatus.NOT_STARTED,
        )
    )).scalar() or 0

    current_module_completions = (await session.execute(
        select(func.count(ModuleProgress.id))
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(
            *module_progress_scope,
            build_window_clause(ModuleProgress.completed_at, start_dt),
            ModuleProgress.status == ProgressStatus.COMPLETED,
        )
    )).scalar() or 0

    previous_module_completions = (await session.execute(
        select(func.count(ModuleProgress.id))
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(
            *module_progress_scope,
            build_window_clause(ModuleProgress.completed_at, previous_start_dt, start_dt),
            ModuleProgress.status == ProgressStatus.COMPLETED,
        )
    )).scalar() or 0

    current_learning_seconds = (await session.execute(
        select(func.coalesce(func.sum(ModuleProgress.time_spent_seconds), 0))
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(
            *module_progress_scope,
            build_window_clause(ModuleProgress.updated_at, start_dt),
        )
    )).scalar() or 0

    previous_learning_seconds = (await session.execute(
        select(func.coalesce(func.sum(ModuleProgress.time_spent_seconds), 0))
        .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
        .where(
            *module_progress_scope,
            build_window_clause(ModuleProgress.updated_at, previous_start_dt, start_dt),
        )
    )).scalar() or 0

    if resolved_activity_key is not None and resolved_activity_key != "quiz":
        current_quiz_total = 0
        current_quiz_passed = 0
        previous_quiz_total = 0
        previous_quiz_passed = 0
    else:
        quiz_completed_at = func.coalesce(QuizAttempt.finished_at, QuizAttempt.updated_at, QuizAttempt.created_at)
        current_quiz_total = (await session.execute(
            select(func.count(QuizAttempt.id))
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .where(
                QuizAttempt.status == "completed",
                *quiz_scope,
                build_window_clause(quiz_completed_at, start_dt),
            )
        )).scalar() or 0

        current_quiz_passed = (await session.execute(
            select(func.count(QuizAttempt.id))
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .where(
                QuizAttempt.status == "completed",
                QuizAttempt.passed == True,
                *quiz_scope,
                build_window_clause(quiz_completed_at, start_dt),
            )
        )).scalar() or 0

        previous_quiz_total = (await session.execute(
            select(func.count(QuizAttempt.id))
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .where(
                QuizAttempt.status == "completed",
                *quiz_scope,
                build_window_clause(quiz_completed_at, previous_start_dt, start_dt),
            )
        )).scalar() or 0

        previous_quiz_passed = (await session.execute(
            select(func.count(QuizAttempt.id))
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .where(
                QuizAttempt.status == "completed",
                QuizAttempt.passed == True,
                *quiz_scope,
                build_window_clause(quiz_completed_at, previous_start_dt, start_dt),
            )
        )).scalar() or 0

    if resolved_activity_key is not None and resolved_activity_key != "scorm":
        current_scorm_completed = 0
        current_scorm_passed = 0
        previous_scorm_completed = 0
        previous_scorm_passed = 0
    else:
        current_scorm_completed = (await session.execute(
            select(func.count(ModuleProgress.id))
                .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
                .where(
                    *module_progress_scope,
                    scorm_module_clause,
                    ModuleProgress.status == ProgressStatus.COMPLETED,
                    build_window_clause(ModuleProgress.completed_at, start_dt),
                )
        )).scalar() or 0

        current_scorm_passed = (await session.execute(
            select(func.count(ModuleProgress.id))
                .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
                .where(
                    *module_progress_scope,
                    scorm_module_clause,
                    ModuleProgress.passed == True,
                    build_window_clause(ModuleProgress.completed_at, start_dt),
                )
        )).scalar() or 0

        previous_scorm_completed = (await session.execute(
            select(func.count(ModuleProgress.id))
                .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
                .where(
                    *module_progress_scope,
                    scorm_module_clause,
                    ModuleProgress.status == ProgressStatus.COMPLETED,
                    build_window_clause(ModuleProgress.completed_at, previous_start_dt, start_dt),
                )
        )).scalar() or 0

        previous_scorm_passed = (await session.execute(
            select(func.count(ModuleProgress.id))
                .join(CourseModule, CourseModule.id == ModuleProgress.course_module_id)
                .where(
                    *module_progress_scope,
                    scorm_module_clause,
                    ModuleProgress.passed == True,
                    build_window_clause(ModuleProgress.completed_at, previous_start_dt, start_dt),
                )
        )).scalar() or 0

    def build_comparison(current_value, previous_value, digits=1):
        delta = round(current_value - previous_value, digits)
        if previous_value == 0:
            delta_percent = 100.0 if current_value > 0 else 0.0
        else:
            delta_percent = round(((current_value - previous_value) / previous_value) * 100, 1)
        return {
            "current": round(current_value, digits) if isinstance(current_value, float) else current_value,
            "previous": round(previous_value, digits) if isinstance(previous_value, float) else previous_value,
            "delta": delta,
            "delta_percent": delta_percent,
        }

    current_quiz_pass_rate = round((current_quiz_passed / current_quiz_total * 100) if current_quiz_total > 0 else 0, 1)
    previous_quiz_pass_rate = round((previous_quiz_passed / previous_quiz_total * 100) if previous_quiz_total > 0 else 0, 1)
    current_scorm_pass_rate = round((current_scorm_passed / current_scorm_completed * 100) if current_scorm_completed > 0 else 0, 1)
    previous_scorm_pass_rate = round((previous_scorm_passed / previous_scorm_completed * 100) if previous_scorm_completed > 0 else 0, 1)

    comparison = {
        "active_learners": build_comparison(current_active_learners, previous_active_learners, 0),
        "module_completions": build_comparison(current_module_completions, previous_module_completions, 0),
        "learning_hours": build_comparison(round(current_learning_seconds / 3600, 1), round(previous_learning_seconds / 3600, 1)),
        "quiz_pass_rate": build_comparison(current_quiz_pass_rate, previous_quiz_pass_rate),
        "scorm_pass_rate": build_comparison(current_scorm_pass_rate, previous_scorm_pass_rate),
    }

    return {
        "funnel": {
            "total_users": total_active_users,
            "enrolled": total_enrolled,
            "started": started_users,
            "completed": completed_users,
        },
        "course_stats": {
            "total_progress_records": total_course_progress,
            "completed": completed_courses,
            "in_progress": in_progress_courses,
            "total_learning_hours": total_learning_hours,
            "period_learning_hours": period_learning_hours,
        },
        "scorm_stats": scorm_stats,
        "module_types": module_types,
        "top_courses": top_courses,
        "daily_activity": daily_activity,
        "quiz_stats": quiz_stats,
        "comparison": comparison,
    }


@router.get(
    "/executive/action-items",
    dependencies=[Depends(require_roles([SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN, SystemRoles.HR_ADMIN]))]
)
async def get_action_items(
    days: int = Query(30, ge=7, le=365),
    store_id: Optional[int] = Query(None, ge=1),
    course_id: Optional[int] = Query(None, ge=1),
    item_limit: int = Query(50, ge=8, le=100),
    session: AsyncSession = Depends(get_session)
):
    """Actionable risk lists for admins: overdue, not-started, stalled, repeated failures."""
    from sqlalchemy import select, func, and_
    from app.models.course import Course, CourseModule
    from app.models.learning_path import Enrollment, CourseProgress, ProgressStatus
    from app.models.quiz import QuizAttempt, Quiz
    from app.models.store import Store

    now = utc_now()
    stale_cutoff = now - timedelta(days=7)
    assigned_cutoff = now - timedelta(days=3)
    quiz_window_start = now - timedelta(days=days)

    scoped_user_ids = select(User.id)
    if store_id is not None:
        scoped_user_ids = scoped_user_ids.where(User.store_id == store_id)

    def course_conditions():
        conditions = []
        if course_id is not None:
            conditions.append(CourseProgress.course_id == course_id)
        return conditions

    overdue_base_conditions = [
        CourseProgress.user_id.in_(scoped_user_ids),
        CourseProgress.status != ProgressStatus.COMPLETED,
        Enrollment.deadline_at.is_not(None),
        Enrollment.deadline_at < now,
        *course_conditions(),
    ]

    overdue_count = (await session.execute(
        select(func.count(CourseProgress.id))
        .join(Enrollment, Enrollment.id == CourseProgress.enrollment_id)
        .where(*overdue_base_conditions)
    )).scalar() or 0

    overdue_result = await session.execute(
        select(
            User.id.label("user_id"),
            User.full_name,
            Store.name_ru.label("store_name"),
            Course.title_ru.label("course_title"),
            CourseProgress.progress_percent,
            Enrollment.deadline_at,
        )
        .join(CourseProgress, CourseProgress.user_id == User.id)
        .join(Course, Course.id == CourseProgress.course_id)
        .join(Enrollment, Enrollment.id == CourseProgress.enrollment_id)
        .outerjoin(Store, Store.id == User.store_id)
        .where(*overdue_base_conditions)
        .order_by(Enrollment.deadline_at.asc())
        .limit(item_limit)
    )

    not_started_base_conditions = [
        CourseProgress.user_id.in_(scoped_user_ids),
        CourseProgress.status == ProgressStatus.NOT_STARTED,
        Enrollment.assigned_at <= assigned_cutoff,
        *course_conditions(),
    ]

    not_started_count = (await session.execute(
        select(func.count(CourseProgress.id))
        .join(Enrollment, Enrollment.id == CourseProgress.enrollment_id)
        .where(*not_started_base_conditions)
    )).scalar() or 0

    not_started_result = await session.execute(
        select(
            User.id.label("user_id"),
            User.full_name,
            Store.name_ru.label("store_name"),
            Course.title_ru.label("course_title"),
            Enrollment.assigned_at,
            Enrollment.deadline_at,
        )
        .join(CourseProgress, CourseProgress.user_id == User.id)
        .join(Course, Course.id == CourseProgress.course_id)
        .join(Enrollment, Enrollment.id == CourseProgress.enrollment_id)
        .outerjoin(Store, Store.id == User.store_id)
        .where(*not_started_base_conditions)
        .order_by(Enrollment.assigned_at.asc())
        .limit(item_limit)
    )

    stalled_last_access = func.coalesce(
        CourseProgress.last_accessed_at,
        CourseProgress.started_at,
        CourseProgress.updated_at,
        CourseProgress.created_at,
    )
    stalled_base_conditions = [
        CourseProgress.user_id.in_(scoped_user_ids),
        CourseProgress.status == ProgressStatus.IN_PROGRESS,
        stalled_last_access < stale_cutoff,
        *course_conditions(),
    ]

    stalled_count = (await session.execute(
        select(func.count(CourseProgress.id)).where(*stalled_base_conditions)
    )).scalar() or 0

    stalled_result = await session.execute(
        select(
            User.id.label("user_id"),
            User.full_name,
            Store.name_ru.label("store_name"),
            Course.title_ru.label("course_title"),
            CourseProgress.progress_percent,
            stalled_last_access.label("last_accessed_at"),
        )
        .join(CourseProgress, CourseProgress.user_id == User.id)
        .join(Course, Course.id == CourseProgress.course_id)
        .outerjoin(Store, Store.id == User.store_id)
        .where(*stalled_base_conditions)
        .order_by(stalled_last_access.asc())
        .limit(item_limit)
    )

    failed_quiz_conditions = [
        QuizAttempt.status == "completed",
        QuizAttempt.passed == False,
        func.coalesce(QuizAttempt.finished_at, QuizAttempt.updated_at, QuizAttempt.created_at) >= quiz_window_start,
        QuizAttempt.user_id.in_(scoped_user_ids),
    ]
    if course_id is not None:
        failed_quiz_conditions.append(Course.id == course_id)

    failed_quiz_count_rows = await session.execute(
        select(func.count())
        .select_from(
            select(User.id)
            .join(QuizAttempt, QuizAttempt.user_id == User.id)
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .join(CourseModule, CourseModule.id == Quiz.course_module_id)
            .join(Course, Course.id == CourseModule.course_id)
            .where(*failed_quiz_conditions)
            .group_by(User.id, Course.id)
            .having(func.count(QuizAttempt.id) >= 2)
            .subquery()
        )
    )
    failed_quizzes_count = failed_quiz_count_rows.scalar() or 0

    failed_quizzes_result = await session.execute(
        select(
            User.id.label("user_id"),
            User.full_name,
            Store.name_ru.label("store_name"),
            Course.title_ru.label("course_title"),
            func.count(QuizAttempt.id).label("failed_attempts"),
            func.max(func.coalesce(QuizAttempt.finished_at, QuizAttempt.updated_at, QuizAttempt.created_at)).label("last_attempt_at"),
            func.coalesce(func.avg(QuizAttempt.score_percent), 0).label("avg_score"),
        )
        .join(QuizAttempt, QuizAttempt.user_id == User.id)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .join(CourseModule, CourseModule.id == Quiz.course_module_id)
        .join(Course, Course.id == CourseModule.course_id)
        .outerjoin(Store, Store.id == User.store_id)
        .where(*failed_quiz_conditions)
        .group_by(User.id, User.full_name, Store.name_ru, Course.title_ru)
        .having(func.count(QuizAttempt.id) >= 2)
        .order_by(func.count(QuizAttempt.id).desc(), func.max(func.coalesce(QuizAttempt.finished_at, QuizAttempt.updated_at, QuizAttempt.created_at)).desc())
        .limit(item_limit)
    )

    return {
        "overdue_enrollments": {
            "count": overdue_count,
            "items": [
                {
                    "user_id": row.user_id,
                    "full_name": row.full_name,
                    "store_name": row.store_name,
                    "course_title": row.course_title,
                    "progress_percent": row.progress_percent,
                    "deadline_at": row.deadline_at.isoformat() if row.deadline_at else None,
                    "days_overdue": max(0, (now - row.deadline_at).days) if row.deadline_at else 0,
                }
                for row in overdue_result.all()
            ],
        },
        "not_started_courses": {
            "count": not_started_count,
            "items": [
                {
                    "user_id": row.user_id,
                    "full_name": row.full_name,
                    "store_name": row.store_name,
                    "course_title": row.course_title,
                    "assigned_at": row.assigned_at.isoformat() if row.assigned_at else None,
                    "deadline_at": row.deadline_at.isoformat() if row.deadline_at else None,
                    "days_since_assignment": max(0, (now - row.assigned_at).days) if row.assigned_at else 0,
                }
                for row in not_started_result.all()
            ],
        },
        "stalled_courses": {
            "count": stalled_count,
            "items": [
                {
                    "user_id": row.user_id,
                    "full_name": row.full_name,
                    "store_name": row.store_name,
                    "course_title": row.course_title,
                    "progress_percent": row.progress_percent,
                    "last_accessed_at": row.last_accessed_at.isoformat() if row.last_accessed_at else None,
                    "days_inactive": max(0, (now - row.last_accessed_at).days) if row.last_accessed_at else None,
                }
                for row in stalled_result.all()
            ],
        },
        "failed_quizzes": {
            "count": failed_quizzes_count,
            "items": [
                {
                    "user_id": row.user_id,
                    "full_name": row.full_name,
                    "store_name": row.store_name,
                    "course_title": row.course_title,
                    "failed_attempts": row.failed_attempts,
                    "avg_score": round(row.avg_score or 0, 1),
                    "last_attempt_at": row.last_attempt_at.isoformat() if row.last_attempt_at else None,
                }
                for row in failed_quizzes_result.all()
            ],
        },
    }
