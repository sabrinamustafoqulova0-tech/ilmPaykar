"""
Dashboard and Advanced Analytics models.
"""

from datetime import datetime, date
from app.utils.datetime_utils import utc_now
from typing import Optional, List
from sqlmodel import SQLModel, Field
from enum import Enum


class WidgetType(str, Enum):
    """Dashboard widget types."""
    METRIC = "metric"           # Single KPI number
    CHART_LINE = "chart_line"   # Line chart
    CHART_BAR = "chart_bar"     # Bar chart
    CHART_PIE = "chart_pie"     # Pie chart
    CHART_DONUT = "chart_donut" # Donut chart
    TABLE = "table"             # Data table
    LEADERBOARD = "leaderboard" # Top N list
    PROGRESS = "progress"       # Progress bar
    HEATMAP = "heatmap"         # Activity heatmap


class DashboardType(str, Enum):
    """Dashboard types."""
    STORE_MANAGER = "store_manager"
    HR_ADMIN = "hr_admin"
    LD_ADMIN = "ld_admin"
    EXECUTIVE = "executive"
    CUSTOM = "custom"


class ReportFieldType(str, Enum):
    """Field types for report builder."""
    STRING = "string"
    NUMBER = "number"
    DATE = "date"
    DATETIME = "datetime"
    BOOLEAN = "boolean"
    PERCENTAGE = "percentage"
    CURRENCY = "currency"


class Dashboard(SQLModel, table=True):
    """Dashboard configuration."""

    __tablename__ = "dashboards"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Info
    name_ru: str = Field(max_length=200)
    name_tj: Optional[str] = Field(default=None, max_length=200)
    description_ru: Optional[str] = Field(default=None, max_length=500)

    # Type
    dashboard_type: DashboardType = Field(default=DashboardType.CUSTOM)

    # Owner
    owner_id: Optional[int] = Field(default=None, foreign_key="users.id")
    is_system: bool = Field(default=False)  # System dashboards can't be deleted

    # Sharing
    is_public: bool = Field(default=False)
    shared_with_roles_json: Optional[str] = Field(default=None)  # JSON array of role IDs

    # Layout (JSON grid layout)
    layout_json: Optional[str] = Field(default=None)

    # Settings
    auto_refresh_seconds: int = Field(default=0)  # 0 = no auto refresh
    default_date_range: str = Field(default="last_30_days", max_length=50)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DashboardWidget(SQLModel, table=True):
    """Widget on a dashboard."""

    __tablename__ = "dashboard_widgets"

    id: Optional[int] = Field(default=None, primary_key=True)
    dashboard_id: int = Field(foreign_key="dashboards.id", index=True)

    # Widget info
    title_ru: str = Field(max_length=200)
    title_tj: Optional[str] = Field(default=None, max_length=200)
    widget_type: WidgetType = Field()

    # Data source
    data_source: str = Field(max_length=100)  # metric name or query identifier
    query_params_json: Optional[str] = Field(default=None)  # Additional query parameters

    # Position in grid
    grid_x: int = Field(default=0)
    grid_y: int = Field(default=0)
    grid_w: int = Field(default=4)  # Width in grid units
    grid_h: int = Field(default=3)  # Height in grid units

    # Display settings
    settings_json: Optional[str] = Field(default=None)  # Chart colors, format, etc.

    # Sort order
    sort_order: int = Field(default=0)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


class DashboardFilter(SQLModel, table=True):
    """Global filter for dashboard."""

    __tablename__ = "dashboard_filters"

    id: Optional[int] = Field(default=None, primary_key=True)
    dashboard_id: int = Field(foreign_key="dashboards.id", index=True)

    # Filter info
    filter_key: str = Field(max_length=50)  # store_id, department, date_range, etc.
    filter_label_ru: str = Field(max_length=100)
    filter_label_tj: Optional[str] = Field(default=None, max_length=100)
    filter_type: str = Field(max_length=50)  # select, multiselect, daterange, search

    # Options (for select/multiselect)
    options_source: Optional[str] = Field(default=None, max_length=100)  # API endpoint or static
    default_value: Optional[str] = Field(default=None, max_length=255)

    # Sort order
    sort_order: int = Field(default=0)


# ============ Custom Reports ============

class ReportTemplate(SQLModel, table=True):
    """Custom report template."""

    __tablename__ = "report_templates"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Info
    name_ru: str = Field(max_length=200)
    name_tj: Optional[str] = Field(default=None, max_length=200)
    description_ru: Optional[str] = Field(default=None, max_length=1000)

    # Owner
    created_by: int = Field(foreign_key="users.id")
    is_system: bool = Field(default=False)

    # Data source
    base_entity: str = Field(max_length=50)  # users, courses, enrollments, etc.

    # Configuration (JSON)
    columns_json: str = Field()  # Selected columns with order
    filters_json: Optional[str] = Field(default=None)  # Filter conditions
    grouping_json: Optional[str] = Field(default=None)  # Group by fields
    sorting_json: Optional[str] = Field(default=None)  # Sort order
    aggregations_json: Optional[str] = Field(default=None)  # SUM, AVG, COUNT, etc.

    # Sharing
    is_public: bool = Field(default=False)
    shared_with_roles_json: Optional[str] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ReportField(SQLModel, table=True):
    """Available fields for report builder."""

    __tablename__ = "report_fields"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Entity this field belongs to
    entity: str = Field(max_length=50, index=True)

    # Field info
    field_key: str = Field(max_length=100)  # Database field or computed
    field_label_ru: str = Field(max_length=200)
    field_label_tj: Optional[str] = Field(default=None, max_length=200)
    field_type: ReportFieldType = Field()

    # Options
    is_filterable: bool = Field(default=True)
    is_sortable: bool = Field(default=True)
    is_groupable: bool = Field(default=False)
    is_aggregatable: bool = Field(default=False)

    # For computed fields
    formula: Optional[str] = Field(default=None, max_length=500)

    # Display
    format_pattern: Optional[str] = Field(default=None, max_length=100)
    category: Optional[str] = Field(default=None, max_length=50)  # For grouping in UI

    # Sort order
    sort_order: int = Field(default=0)


class ReportExecution(SQLModel, table=True):
    """Log of report executions."""

    __tablename__ = "report_executions"

    id: Optional[int] = Field(default=None, primary_key=True)
    template_id: Optional[int] = Field(default=None, foreign_key="report_templates.id", index=True)

    # Who ran it
    executed_by: int = Field(foreign_key="users.id", index=True)

    # Execution params
    params_json: Optional[str] = Field(default=None)
    filters_applied_json: Optional[str] = Field(default=None)

    # Results
    row_count: int = Field(default=0)
    execution_time_ms: int = Field(default=0)

    # Export
    export_format: Optional[str] = Field(default=None, max_length=20)  # xlsx, csv, pdf
    export_file_url: Optional[str] = Field(default=None, max_length=500)

    # Status
    status: str = Field(default="completed", max_length=20)
    error_message: Optional[str] = Field(default=None, max_length=500)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)


# ============ BI Integration ============

class BIConnection(SQLModel, table=True):
    """BI tool connection configuration."""

    __tablename__ = "bi_connections"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Connection info
    name: str = Field(max_length=200)
    bi_tool: str = Field(max_length=50)  # powerbi, tableau, metabase, etc.

    # Authentication
    api_key: str = Field(max_length=255)  # Hashed
    api_key_prefix: str = Field(max_length=10)  # First few chars for identification

    # Permissions
    allowed_datasets_json: Optional[str] = Field(default=None)  # List of allowed datasets
    ip_whitelist_json: Optional[str] = Field(default=None)

    # Rate limiting
    rate_limit_per_minute: int = Field(default=60)
    rate_limit_per_day: int = Field(default=10000)

    # Stats
    total_requests: int = Field(default=0)
    last_request_at: Optional[datetime] = Field(default=None)

    # Status
    is_active: bool = Field(default=True)

    # Owner
    created_by: int = Field(foreign_key="users.id")

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class BIDataset(SQLModel, table=True):
    """Dataset available for BI tools."""

    __tablename__ = "bi_datasets"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Dataset info
    name: str = Field(max_length=200, unique=True)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_en: Optional[str] = Field(default=None, max_length=500)

    # Schema
    columns_schema: str = Field(sa_column_kwargs={"name": "schema_json"})  # Column definitions

    # Query
    base_query: str = Field()  # SQL or query builder config
    refresh_schedule: Optional[str] = Field(default=None, max_length=50)  # cron expression

    # Cache
    cache_ttl_seconds: int = Field(default=3600)
    last_cached_at: Optional[datetime] = Field(default=None)

    # Status
    is_active: bool = Field(default=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class BIRequestLog(SQLModel, table=True):
    """Log of BI API requests."""

    __tablename__ = "bi_request_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    connection_id: int = Field(foreign_key="bi_connections.id", index=True)

    # Request info
    dataset_name: str = Field(max_length=200)
    request_params_json: Optional[str] = Field(default=None)

    # Response
    row_count: int = Field(default=0)
    response_time_ms: int = Field(default=0)
    status_code: int = Field(default=200)

    # Client info
    client_ip: Optional[str] = Field(default=None, max_length=50)
    user_agent: Optional[str] = Field(default=None, max_length=255)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)
