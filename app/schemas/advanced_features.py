"""
Pydantic schemas for advanced features.
"""

from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, Field


# ============================================================================
# PEER ASSESSMENT SCHEMAS
# ============================================================================

class PeerAssessmentConfigCreate(BaseModel):
    assignment_id: int
    anonymous: bool = True
    min_reviews_per_submission: int = 3
    max_reviews_per_reviewer: int = 5
    review_deadline_days: Optional[int] = None
    self_assessment_enabled: bool = False
    rubric_json: Optional[str] = None
    grading_strategy: str = "average"
    peer_weight_percent: int = 50
    instructions_ru: Optional[str] = None
    instructions_tj: Optional[str] = None


class PeerAssessmentConfigUpdate(BaseModel):
    enabled: Optional[bool] = None
    anonymous: Optional[bool] = None
    min_reviews_per_submission: Optional[int] = None
    max_reviews_per_reviewer: Optional[int] = None
    review_deadline_days: Optional[int] = None
    self_assessment_enabled: Optional[bool] = None
    rubric_json: Optional[str] = None
    grading_strategy: Optional[str] = None
    peer_weight_percent: Optional[int] = None
    instructions_ru: Optional[str] = None
    instructions_tj: Optional[str] = None


class PeerAssessmentConfigResponse(BaseModel):
    id: int
    assignment_id: int
    enabled: bool
    anonymous: bool
    min_reviews_per_submission: int
    max_reviews_per_reviewer: int
    review_deadline_days: Optional[int]
    self_assessment_enabled: bool
    rubric_json: Optional[str]
    grading_strategy: str
    peer_weight_percent: int
    instructions_ru: Optional[str]
    instructions_tj: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class PeerReviewSubmit(BaseModel):
    scores_json: str
    total_score: float
    feedback_text: Optional[str] = None


class PeerReviewResponse(BaseModel):
    id: int
    submission_id: int
    reviewer_user_id: int
    status: str
    assigned_at: datetime
    completed_at: Optional[datetime]
    scores_json: Optional[str]
    total_score: Optional[float]
    feedback_text: Optional[str]
    is_self_review: bool

    class Config:
        from_attributes = True


class PeerReviewAppealCreate(BaseModel):
    peer_review_id: int
    reason: str


class PeerReviewAppealResolve(BaseModel):
    status: str  # approved, rejected
    resolution: str


# ============================================================================
# WIKI SCHEMAS
# ============================================================================

class WikiCreate(BaseModel):
    course_id: Optional[int] = None
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    mode: str = "collaborative"
    first_page_title_ru: Optional[str] = None
    first_page_title_tj: Optional[str] = None
    default_format: str = "markdown"


class WikiUpdate(BaseModel):
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    edit_start_date: Optional[datetime] = None
    edit_end_date: Optional[datetime] = None


class WikiResponse(BaseModel):
    id: int
    course_id: Optional[int]
    title_ru: str
    title_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    mode: str
    default_format: str
    created_by: int
    created_at: datetime
    page_count: int = 0

    class Config:
        from_attributes = True


class WikiPageCreate(BaseModel):
    wiki_id: int
    parent_id: Optional[int] = None
    title_ru: str
    title_tj: str
    content_ru: Optional[str] = None
    content_tj: Optional[str] = None
    format: str = "markdown"


class WikiPageUpdate(BaseModel):
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    content_ru: Optional[str] = None
    content_tj: Optional[str] = None
    change_summary: Optional[str] = None


class WikiPageResponse(BaseModel):
    id: int
    wiki_id: int
    parent_id: Optional[int]
    title_ru: str
    title_tj: str
    slug: str
    content_ru: Optional[str]
    content_tj: Optional[str]
    format: str
    version: int
    view_count: int
    is_locked: bool
    locked_by: Optional[int]
    created_by: int
    last_edited_by: Optional[int]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class WikiPageVersionResponse(BaseModel):
    id: int
    page_id: int
    version_number: int
    title_ru: str
    title_tj: str
    change_summary: Optional[str]
    edited_by: int
    created_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# GLOSSARY SCHEMAS
# ============================================================================

class GlossaryCreate(BaseModel):
    course_id: Optional[int] = None
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    display_format: str = "dictionary"
    auto_linking: bool = False
    allow_student_entries: bool = True
    require_approval: bool = False
    is_global: bool = False


class GlossaryUpdate(BaseModel):
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    display_format: Optional[str] = None
    auto_linking: Optional[bool] = None
    allow_student_entries: Optional[bool] = None
    require_approval: Optional[bool] = None


class GlossaryResponse(BaseModel):
    id: int
    course_id: Optional[int]
    name_ru: str
    name_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    display_format: str
    auto_linking: bool
    allow_student_entries: bool
    require_approval: bool
    is_global: bool
    entry_count: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


class GlossaryEntryCreate(BaseModel):
    glossary_id: int
    category_id: Optional[int] = None
    term_ru: str
    term_tj: str
    definition_ru: str
    definition_tj: str
    aliases_ru: Optional[str] = None
    aliases_tj: Optional[str] = None
    keywords: Optional[str] = None


class GlossaryEntryUpdate(BaseModel):
    category_id: Optional[int] = None
    term_ru: Optional[str] = None
    term_tj: Optional[str] = None
    definition_ru: Optional[str] = None
    definition_tj: Optional[str] = None
    aliases_ru: Optional[str] = None
    aliases_tj: Optional[str] = None


class GlossaryEntryResponse(BaseModel):
    id: int
    glossary_id: int
    category_id: Optional[int]
    term_ru: str
    term_tj: str
    definition_ru: str
    definition_tj: str
    aliases_ru: Optional[str]
    aliases_tj: Optional[str]
    approved: bool
    view_count: int
    created_by: int
    created_at: datetime

    class Config:
        from_attributes = True


class GlossaryCategoryCreate(BaseModel):
    glossary_id: int
    name_ru: str
    name_tj: str


# ============================================================================
# ACTIVITY RESTRICTIONS SCHEMAS
# ============================================================================

class RestrictionRuleCreate(BaseModel):
    rule_type: str  # completion, grade, date, group, profile, role
    config_json: str


class ActivityRestrictionCreate(BaseModel):
    course_module_id: int
    restriction_set_op: str = "and"
    show_when_restricted: bool = True
    rules: List[RestrictionRuleCreate] = []


class ActivityRestrictionUpdate(BaseModel):
    restriction_set_op: Optional[str] = None
    show_when_restricted: Optional[bool] = None


class ActivityRestrictionResponse(BaseModel):
    id: int
    course_module_id: int
    restriction_set_op: str
    show_when_restricted: bool
    rules: List[dict] = []
    created_at: datetime

    class Config:
        from_attributes = True


class ModuleAccessStatus(BaseModel):
    module_id: int
    is_accessible: bool
    restrictions: List[dict] = []
    unmet_conditions: List[str] = []


# ============================================================================
# COURSE TEMPLATES SCHEMAS
# ============================================================================

class CourseTemplateCreate(BaseModel):
    source_course_id: Optional[int] = None
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    category: Optional[str] = None
    include_content: bool = True
    include_activities: bool = True
    include_quizzes: bool = True
    is_public: bool = False


class CourseTemplateUpdate(BaseModel):
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    category: Optional[str] = None
    is_public: Optional[bool] = None


class CourseTemplateResponse(BaseModel):
    id: int
    source_course_id: Optional[int]
    name_ru: str
    name_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    category: Optional[str]
    thumbnail_url: Optional[str]
    is_public: bool
    is_system: bool
    usage_count: int
    created_by: int
    created_at: datetime

    class Config:
        from_attributes = True


class CourseBackupCreate(BaseModel):
    course_id: int
    backup_type: str = "full"
    include_user_data: bool = False
    include_files: bool = True


class CourseBackupResponse(BaseModel):
    id: int
    course_id: int
    filename: str
    file_size: int
    backup_type: str
    status: str
    error_message: Optional[str]
    created_by: int
    created_at: datetime
    completed_at: Optional[datetime]

    class Config:
        from_attributes = True


class CourseRestoreCreate(BaseModel):
    backup_id: Optional[int] = None
    new_course_title_ru: Optional[str] = None
    new_course_title_tj: Optional[str] = None
    restore_options_json: Optional[str] = None


class CourseDuplicateRequest(BaseModel):
    course_id: int
    new_title_ru: str
    new_title_tj: str


# ============================================================================
# BADGES SCHEMAS
# ============================================================================

class BadgeTemplateCreate(BaseModel):
    name_ru: str
    name_tj: str
    description_ru: str
    description_tj: str
    image_url: str
    criteria_narrative_ru: Optional[str] = None
    criteria_narrative_tj: Optional[str] = None
    criteria_json: Optional[str] = None
    issuer_name: str
    issuer_url: Optional[str] = None
    issuer_email: Optional[str] = None
    expires_days: Optional[int] = None
    is_open_badge: bool = True
    auto_issue: bool = False
    auto_issue_config_json: Optional[str] = None
    course_id: Optional[int] = None
    learning_path_id: Optional[int] = None


class BadgeTemplateUpdate(BaseModel):
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    image_url: Optional[str] = None
    criteria_narrative_ru: Optional[str] = None
    criteria_narrative_tj: Optional[str] = None
    is_active: Optional[bool] = None
    auto_issue: Optional[bool] = None
    auto_issue_config_json: Optional[str] = None


class BadgeTemplateResponse(BaseModel):
    id: int
    name_ru: str
    name_tj: str
    description_ru: str
    description_tj: str
    image_url: str
    issuer_name: str
    is_open_badge: bool
    is_active: bool
    total_issued: int
    course_id: Optional[int]
    learning_path_id: Optional[int]
    created_at: datetime

    class Config:
        from_attributes = True


class BadgeIssueRequest(BaseModel):
    user_id: int
    evidence_url: Optional[str] = None
    evidence_narrative: Optional[str] = None


class BadgeIssuedResponse(BaseModel):
    id: int
    badge_template_id: int
    user_id: int
    uid: str
    issued_at: datetime
    expires_at: Optional[datetime]
    revoked: bool
    evidence_url: Optional[str]
    baked_image_url: Optional[str]
    verification_url: Optional[str]
    visibility: str
    template: Optional[BadgeTemplateResponse] = None

    class Config:
        from_attributes = True


class BadgeShareRequest(BaseModel):
    platform: str  # linkedin, twitter, facebook, backpack
    visibility: Optional[str] = None


# ============================================================================
# xAPI SCHEMAS
# ============================================================================

class XAPIStatementCreate(BaseModel):
    actor: dict
    verb: dict
    object: dict
    result: Optional[dict] = None
    context: Optional[dict] = None
    timestamp: Optional[datetime] = None


class XAPIStatementResponse(BaseModel):
    id: int
    statement_id: str
    actor_json: str
    verb_json: str
    object_json: str
    result_json: Optional[str]
    context_json: Optional[str]
    timestamp: datetime
    stored: datetime
    voided: bool

    class Config:
        from_attributes = True


class XAPIStateUpdate(BaseModel):
    activity_id: str
    state_id: str
    registration: Optional[str] = None
    content: str


class XAPIStatementsQuery(BaseModel):
    agent: Optional[str] = None
    verb: Optional[str] = None
    activity: Optional[str] = None
    since: Optional[datetime] = None
    until: Optional[datetime] = None
    limit: int = 100
    ascending: bool = False


# ============================================================================
# LTI SCHEMAS
# ============================================================================

class LTIToolCreate(BaseModel):
    name: str
    description: Optional[str] = None
    tool_url: str
    login_url: Optional[str] = None
    launch_url: Optional[str] = None
    client_id: str
    deployment_id: str
    public_key: Optional[str] = None
    public_key_set_url: Optional[str] = None
    lti_version: str = "1.3"
    privacy_level: str = "anonymous"
    send_name: bool = False
    send_email: bool = False
    custom_params_json: Optional[str] = None


class LTIToolUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    launch_url: Optional[str] = None
    privacy_level: Optional[str] = None
    status: Optional[str] = None
    custom_params_json: Optional[str] = None


class LTIToolResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    tool_url: str
    launch_url: Optional[str]
    lti_version: str
    privacy_level: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class LTIContextCreate(BaseModel):
    tool_id: int
    course_id: Optional[int] = None
    course_module_id: Optional[int] = None
    resource_link_title: Optional[str] = None
    custom_params_json: Optional[str] = None


class LTILaunchRequest(BaseModel):
    context_id: int
    target_link_uri: Optional[str] = None


class LTILaunchResponse(BaseModel):
    launch_url: str
    id_token: str
    state: str


# ============================================================================
# 1C INTEGRATION SCHEMAS
# ============================================================================

class Integration1CConfigCreate(BaseModel):
    name: str
    description: Optional[str] = None
    endpoint_url: str
    auth_type: str = "basic"
    api_key: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    sync_users: bool = True
    sync_stores: bool = True
    sync_interval_minutes: int = 60
    field_mapping_json: Optional[str] = None


class Integration1CConfigUpdate(BaseModel):
    name: Optional[str] = None
    endpoint_url: Optional[str] = None
    sync_users: Optional[bool] = None
    sync_stores: Optional[bool] = None
    sync_interval_minutes: Optional[int] = None
    field_mapping_json: Optional[str] = None
    enabled: Optional[bool] = None


class Integration1CConfigResponse(BaseModel):
    id: int
    name: str
    endpoint_url: str
    auth_type: str
    sync_users: bool
    sync_stores: bool
    sync_interval_minutes: int
    enabled: bool
    last_sync_at: Optional[datetime]
    last_sync_status: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class Integration1CSyncRequest(BaseModel):
    entity_types: Optional[List[str]] = None  # ["user", "store"]


class Integration1CSyncLogResponse(BaseModel):
    id: int
    config_id: int
    direction: str
    entity_type: Optional[str]
    started_at: datetime
    completed_at: Optional[datetime]
    status: str
    records_processed: int
    records_created: int
    records_updated: int
    records_failed: int

    class Config:
        from_attributes = True


# ============================================================================
# LDAP SCHEMAS
# ============================================================================

class LDAPConfigCreate(BaseModel):
    name: str
    description: Optional[str] = None
    server_url: str
    server_port: int = 389
    use_ssl: bool = False
    use_tls: bool = True
    bind_dn: str
    bind_password: str
    base_dn: str
    user_filter: str = "(objectClass=user)"
    user_id_attribute: str = "sAMAccountName"
    field_mapping_json: Optional[str] = None
    role_mapping_json: Optional[str] = None
    sync_interval_minutes: int = 60
    create_users: bool = True
    update_users: bool = True


class LDAPConfigUpdate(BaseModel):
    name: Optional[str] = None
    server_url: Optional[str] = None
    user_filter: Optional[str] = None
    field_mapping_json: Optional[str] = None
    role_mapping_json: Optional[str] = None
    sync_interval_minutes: Optional[int] = None
    enabled: Optional[bool] = None


class LDAPConfigResponse(BaseModel):
    id: int
    name: str
    server_url: str
    server_port: int
    use_ssl: bool
    use_tls: bool
    base_dn: str
    user_filter: str
    sync_interval_minutes: int
    enabled: bool
    last_sync_at: Optional[datetime]
    last_sync_status: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class LDAPTestResponse(BaseModel):
    success: bool
    message: str
    users_found: int = 0


class LDAPSyncLogResponse(BaseModel):
    id: int
    config_id: int
    started_at: datetime
    completed_at: Optional[datetime]
    status: str
    users_found: int
    users_created: int
    users_updated: int
    users_failed: int

    class Config:
        from_attributes = True


# ============================================================================
# PORTFOLIO SCHEMAS
# ============================================================================

class PortfolioCreate(BaseModel):
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    visibility: str = "private"
    layout: str = "grid"


class PortfolioUpdate(BaseModel):
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    visibility: Optional[str] = None
    layout: Optional[str] = None
    allow_comments: Optional[bool] = None


class PortfolioResponse(BaseModel):
    id: int
    user_id: int
    title_ru: str
    title_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    visibility: str
    layout: str
    view_count: int
    is_default: bool
    share_token: Optional[str]
    item_count: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


class PortfolioItemCreate(BaseModel):
    portfolio_id: int
    item_type: str
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    source_id: Optional[int] = None
    source_type: Optional[str] = None
    external_url: Optional[str] = None
    date_achieved: Optional[datetime] = None


class PortfolioItemUpdate(BaseModel):
    title_ru: Optional[str] = None
    title_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    sort_order: Optional[int] = None
    is_featured: Optional[bool] = None
    visibility: Optional[str] = None


class PortfolioItemResponse(BaseModel):
    id: int
    portfolio_id: int
    item_type: str
    title_ru: str
    title_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    thumbnail_url: Optional[str]
    external_url: Optional[str]
    date_achieved: Optional[datetime]
    sort_order: int
    is_featured: bool
    created_at: datetime

    class Config:
        from_attributes = True


class PortfolioShareRequest(BaseModel):
    shared_with_user_id: Optional[int] = None
    shared_with_email: Optional[str] = None
    permission: str = "view"
    message: Optional[str] = None
    expires_at: Optional[datetime] = None


# ============================================================================
# COMPETENCY SCHEMAS
# ============================================================================

class CompetencyFrameworkCreate(BaseModel):
    name_ru: str
    name_tj: str
    short_name: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    taxonomy_json: Optional[str] = None
    scale_id: Optional[int] = None


class CompetencyFrameworkUpdate(BaseModel):
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    visible: Optional[bool] = None


class CompetencyFrameworkResponse(BaseModel):
    id: int
    name_ru: str
    name_tj: str
    short_name: Optional[str]
    description_ru: Optional[str]
    description_tj: Optional[str]
    visible: bool
    competency_count: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


class CompetencyCreate(BaseModel):
    framework_id: int
    parent_id: Optional[int] = None
    short_name: str
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    sort_order: int = 0


class CompetencyUpdate(BaseModel):
    short_name: Optional[str] = None
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    sort_order: Optional[int] = None


class CompetencyResponse(BaseModel):
    id: int
    framework_id: int
    parent_id: Optional[int]
    short_name: str
    name_ru: str
    name_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    sort_order: int
    path: Optional[str]
    children_count: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


class UserCompetencyResponse(BaseModel):
    id: int
    user_id: int
    competency_id: int
    competency: Optional[CompetencyResponse] = None
    proficiency: Optional[int]
    status: str
    grade: Optional[float]
    evidence_count: int = 0
    updated_at: datetime

    class Config:
        from_attributes = True


class CompetencyEvidenceCreate(BaseModel):
    user_competency_id: int
    evidence_type: str
    source_type: Optional[str] = None
    source_id: Optional[int] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    url: Optional[str] = None
    grade: Optional[float] = None
    note: Optional[str] = None


class LearningPlanCreate(BaseModel):
    user_id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    due_date: Optional[datetime] = None
    competency_ids: List[int] = []


class LearningPlanUpdate(BaseModel):
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    status: Optional[str] = None
    due_date: Optional[datetime] = None


class LearningPlanResponse(BaseModel):
    id: int
    user_id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    status: str
    due_date: Optional[datetime]
    competency_count: int = 0
    completed_count: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# PLAGIARISM SCHEMAS
# ============================================================================

class PlagiarismConfigCreate(BaseModel):
    provider: str
    name: str
    api_url: Optional[str] = None
    api_key: Optional[str] = None
    api_secret: Optional[str] = None
    threshold_percent: int = 30
    auto_check: bool = False


class PlagiarismConfigUpdate(BaseModel):
    name: Optional[str] = None
    api_url: Optional[str] = None
    threshold_percent: Optional[int] = None
    auto_check: Optional[bool] = None
    enabled: Optional[bool] = None


class PlagiarismConfigResponse(BaseModel):
    id: int
    provider: str
    name: str
    threshold_percent: int
    auto_check: bool
    enabled: bool
    created_at: datetime

    class Config:
        from_attributes = True


class PlagiarismCheckRequest(BaseModel):
    submission_id: int


class PlagiarismReportResponse(BaseModel):
    id: int
    config_id: int
    submission_id: int
    status: str
    similarity_percent: Optional[float]
    originality_percent: Optional[float]
    report_url: Optional[str]
    matches_count: Optional[int]
    word_count: Optional[int]
    error_message: Optional[str]
    checked_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# TENANT SCHEMAS
# ============================================================================

class TenantCreate(BaseModel):
    name: str
    slug: str
    subdomain: Optional[str] = None
    custom_domain: Optional[str] = None
    description: Optional[str] = None
    contact_email: Optional[str] = None
    timezone: str = "Asia/Dushanbe"
    default_language: str = "ru"


class TenantUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    logo_url: Optional[str] = None
    favicon_url: Optional[str] = None
    primary_color: Optional[str] = None
    secondary_color: Optional[str] = None
    theme_json: Optional[str] = None
    settings_json: Optional[str] = None
    features_json: Optional[str] = None
    contact_email: Optional[str] = None
    status: Optional[str] = None


class TenantResponse(BaseModel):
    id: int
    name: str
    slug: str
    subdomain: Optional[str]
    custom_domain: Optional[str]
    logo_url: Optional[str]
    primary_color: Optional[str]
    status: str
    subscription_plan: Optional[str]
    user_count: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


class TenantAdminCreate(BaseModel):
    tenant_id: int
    user_id: int
    role: str = "admin"


class TenantAPIKeyCreate(BaseModel):
    tenant_id: int
    name: str
    scopes_json: Optional[str] = None
    rate_limit: Optional[int] = None
    expires_at: Optional[datetime] = None


class TenantAPIKeyResponse(BaseModel):
    id: int
    tenant_id: int
    name: str
    key_prefix: str
    scopes_json: Optional[str]
    rate_limit: Optional[int]
    expires_at: Optional[datetime]
    is_active: bool
    last_used_at: Optional[datetime]
    created_at: datetime
    # Full key is only returned on creation
    api_key: Optional[str] = None

    class Config:
        from_attributes = True


# ============================================================================
# ADDITIONAL xAPI SCHEMAS
# ============================================================================

class XAPIStatementCreate(BaseModel):
    statement_id: Optional[str] = None
    actor_json: str
    verb_id: str
    verb_display_json: Optional[str] = None
    object_type: str
    object_id: str
    object_definition_json: Optional[str] = None
    result_json: Optional[str] = None
    context_json: Optional[str] = None
    timestamp: Optional[datetime] = None
    authority_json: Optional[str] = None
    user_id: Optional[int] = None
    course_id: Optional[int] = None
    module_id: Optional[int] = None
    raw_statement_json: Optional[str] = None


class XAPIStatementResponse(BaseModel):
    id: int
    statement_id: str
    actor_json: str
    verb_id: str
    verb_display_json: Optional[str]
    object_type: str
    object_id: str
    result_json: Optional[str]
    context_json: Optional[str]
    timestamp: datetime
    stored: datetime
    voided: bool
    user_id: Optional[int]
    course_id: Optional[int]

    class Config:
        from_attributes = True


class XAPIStateCreate(BaseModel):
    activity_id: str
    agent_json: str
    state_id: str
    registration: Optional[str] = None
    state_data: str


# ============================================================================
# ADDITIONAL LTI SCHEMAS
# ============================================================================

class LTIToolCreate(BaseModel):
    name: str
    description: Optional[str] = None
    tool_url: str
    login_url: Optional[str] = None
    redirect_urls: Optional[List[str]] = None
    deployment_id: Optional[str] = None
    public_keyset_url: Optional[str] = None
    public_key_pem: Optional[str] = None
    icon_url: Optional[str] = None
    custom_params: Optional[dict] = None
    deep_linking_enabled: bool = False
    assignment_grade_service: bool = False
    names_role_service: bool = False


class LTIToolUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    tool_url: Optional[str] = None
    login_url: Optional[str] = None
    icon_url: Optional[str] = None
    custom_params: Optional[dict] = None


class LTIToolResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    tool_url: str
    login_url: Optional[str]
    client_id: str
    deployment_id: str
    status: str
    deep_linking_enabled: bool
    assignment_grade_service: bool
    created_at: datetime

    class Config:
        from_attributes = True


class LTILaunchResponse(BaseModel):
    id: int
    tool_id: int
    user_id: int
    course_id: Optional[int]
    module_id: Optional[int]
    launch_id: str
    launch_type: str
    target_link_uri: str
    state: str
    launched_at: datetime
    completed_at: Optional[datetime]

    class Config:
        from_attributes = True


# ============================================================================
# ADDITIONAL COMPETENCY SCHEMAS
# ============================================================================

class CompetencyFrameworkCreate(BaseModel):
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    version: Optional[str] = None
    external_id: Optional[str] = None


class CompetencyFrameworkUpdate(BaseModel):
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    version: Optional[str] = None
    is_active: Optional[bool] = None


class CompetencyFrameworkResponse(BaseModel):
    id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    version: str
    is_active: bool
    created_by: int
    created_at: datetime

    class Config:
        from_attributes = True


class CompetencyCreate(BaseModel):
    framework_id: int
    scale_id: Optional[int] = None
    parent_id: Optional[int] = None
    code: Optional[str] = None
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    sort_order: Optional[int] = None
    external_id: Optional[str] = None


class CompetencyUpdate(BaseModel):
    code: Optional[str] = None
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    sort_order: Optional[int] = None


class CompetencyResponse(BaseModel):
    id: int
    framework_id: int
    parent_id: Optional[int]
    code: Optional[str]
    name_ru: str
    name_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    sort_order: int
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class UserCompetencyAssess(BaseModel):
    user_id: int
    competency_id: int
    level: int
    status: Optional[str] = None
    notes: Optional[str] = None


class UserCompetencyResponse(BaseModel):
    id: int
    user_id: int
    competency_id: int
    level: int
    status: str
    assessed_by: Optional[int]
    assessed_at: Optional[datetime]
    notes: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class LearningPlanCreate(BaseModel):
    user_id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    due_date: Optional[datetime] = None
    competencies: List[dict] = []


class LearningPlanResponse(BaseModel):
    id: int
    user_id: int
    name_ru: str
    name_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    status: str
    due_date: Optional[datetime]
    completed_at: Optional[datetime]
    created_by: int
    created_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# ADDITIONAL PLAGIARISM SCHEMAS
# ============================================================================

class PlagiarismConfigCreate(BaseModel):
    provider: str
    name: str
    api_endpoint: Optional[str] = None
    api_key: Optional[str] = None
    similarity_threshold: Optional[float] = 25.0
    exclude_quotes: bool = True
    exclude_bibliography: bool = True
    exclude_small_matches: bool = True
    small_match_threshold: Optional[int] = 10
    check_internet: bool = True
    check_database: bool = True
    check_internal: bool = True


class PlagiarismConfigUpdate(BaseModel):
    name: Optional[str] = None
    api_endpoint: Optional[str] = None
    similarity_threshold: Optional[float] = None
    exclude_quotes: Optional[bool] = None
    exclude_bibliography: Optional[bool] = None
    check_internet: Optional[bool] = None
    check_database: Optional[bool] = None


class PlagiarismConfigResponse(BaseModel):
    id: int
    provider: str
    name: str
    similarity_threshold: float
    enabled: bool
    created_at: datetime

    class Config:
        from_attributes = True


class PlagiarismReportResponse(BaseModel):
    id: int
    config_id: int
    submission_id: int
    user_id: int
    status: str
    similarity_score: Optional[float]
    original_score: Optional[float]
    word_count: Optional[int]
    report_url: Optional[str]
    error_message: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# ADDITIONAL TENANT SCHEMAS
# ============================================================================

class TenantCreate(BaseModel):
    name: str
    slug: Optional[str] = None
    domain: Optional[str] = None
    description: Optional[str] = None
    logo_url: Optional[str] = None
    primary_color: Optional[str] = None
    settings: Optional[dict] = None
    max_users: int = 100
    max_storage_gb: int = 10
    features: Optional[List[str]] = None


class TenantUpdate(BaseModel):
    name: Optional[str] = None
    domain: Optional[str] = None
    description: Optional[str] = None
    logo_url: Optional[str] = None
    primary_color: Optional[str] = None
    settings: Optional[dict] = None
    features: Optional[List[str]] = None
    max_users: Optional[int] = None
    max_storage_gb: Optional[int] = None


class TenantResponse(BaseModel):
    id: int
    name: str
    slug: str
    domain: Optional[str]
    description: Optional[str]
    logo_url: Optional[str]
    primary_color: Optional[str]
    status: str
    max_users: int
    max_storage_gb: int
    created_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# ACTIVITY RESTRICTION SCHEMAS
# ============================================================================

class ActivityRestrictionCreate(BaseModel):
    module_id: int
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    show_availability: bool = True
    require_all: bool = True
    sort_order: Optional[int] = None


class ActivityRestrictionUpdate(BaseModel):
    name_ru: Optional[str] = None
    name_tj: Optional[str] = None
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    show_availability: Optional[bool] = None
    require_all: Optional[bool] = None
    is_active: Optional[bool] = None


class ActivityRestrictionResponse(BaseModel):
    id: int
    module_id: int
    name_ru: Optional[str]
    name_tj: Optional[str]
    show_availability: bool
    require_all: bool
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class ActivityRestrictionRuleCreate(BaseModel):
    rule_type: str
    operator: str
    value: Optional[Any] = None
    reference_module_id: Optional[int] = None
    reference_quiz_id: Optional[int] = None
    reference_group_id: Optional[int] = None
    sort_order: Optional[int] = None


class ActivityRestrictionRuleResponse(BaseModel):
    id: int
    restriction_id: int
    rule_type: str
    operator: str
    value_json: Optional[str]
    reference_module_id: Optional[int]
    reference_quiz_id: Optional[int]
    reference_group_id: Optional[int]
    sort_order: int
    created_at: datetime

    class Config:
        from_attributes = True
