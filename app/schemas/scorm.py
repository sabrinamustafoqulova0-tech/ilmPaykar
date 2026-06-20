"""
SCORM schemas - SCORM package management and runtime data.
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


class SCORMVersion(str, Enum):
    """Supported SCORM versions."""
    SCORM_12 = "1.2"
    SCORM_2004 = "2004"


class SCORMStatus(str, Enum):
    """SCORM completion status."""
    NOT_ATTEMPTED = "not attempted"
    INCOMPLETE = "incomplete"
    COMPLETED = "completed"
    PASSED = "passed"
    FAILED = "failed"
    BROWSED = "browsed"


class SCORMSuccessStatus(str, Enum):
    """SCORM success status (2004)."""
    UNKNOWN = "unknown"
    PASSED = "passed"
    FAILED = "failed"


# ============ Manifest Schemas ============

class SCORMResource(BaseModel):
    """SCORM resource from manifest."""
    identifier: str
    type: Optional[str] = None
    href: Optional[str] = None
    scorm_type: Optional[str] = Field(default=None, alias="scormType")
    files: List[str] = []


class SCORMItem(BaseModel):
    """SCORM item (SCO or Asset) from manifest."""
    identifier: str
    title: str
    identifierref: Optional[str] = None
    launch_data: Optional[str] = Field(default=None, alias="launchData")
    prerequisites: Optional[str] = None
    mastery_score: Optional[float] = Field(default=None, alias="masteryScore")
    time_limit: Optional[str] = Field(default=None, alias="timeLimit")
    children: List["SCORMItem"] = []


class SCORMOrganization(BaseModel):
    """SCORM organization from manifest."""
    identifier: str
    title: str
    items: List[SCORMItem] = []


class SCORMManifestParsed(BaseModel):
    """Fully parsed SCORM manifest."""
    identifier: str
    version: SCORMVersion = SCORMVersion.SCORM_12
    title: Optional[str] = None
    description: Optional[str] = None

    # Organizations (content structure)
    default_organization: Optional[str] = Field(default=None, alias="defaultOrganization")
    organizations: List[SCORMOrganization] = []

    # Resources
    resources: List[SCORMResource] = []

    # Entry point
    entry_point: Optional[str] = Field(default=None, alias="entryPoint")

    # Metadata
    files_count: int = Field(default=0, alias="filesCount")
    total_size_bytes: int = Field(default=0, alias="totalSizeBytes")

    # Sequencing (SCORM 2004)
    has_sequencing: bool = Field(default=False, alias="hasSequencing")


# ============ Runtime Data Schemas ============

class SCORMCMICore(BaseModel):
    """SCORM 1.2 CMI Core data model."""
    model_config = {"populate_by_name": True}

    student_id: Optional[str] = Field(default=None, alias="studentId")
    student_name: Optional[str] = Field(default=None, alias="studentName")
    lesson_location: Optional[str] = Field(default=None, alias="lessonLocation")
    credit: str = "credit"
    lesson_status: SCORMStatus = Field(default=SCORMStatus.NOT_ATTEMPTED, alias="lessonStatus")
    entry: str = ""  # "ab-initio" or "resume" or ""
    score_raw: Optional[float] = Field(default=None, alias="scoreRaw")
    score_min: Optional[float] = Field(default=None, alias="scoreMin")
    score_max: Optional[float] = Field(default=None, alias="scoreMax")
    total_time: str = "0000:00:00"  # SCORM time format
    lesson_mode: str = Field(default="normal", alias="lessonMode")  # "normal", "browse", "review"
    exit_reason: Optional[str] = Field(default=None, alias="exitReason")  # "time-out", "suspend", "logout", ""
    session_time: Optional[str] = Field(default=None, alias="sessionTime")


class SCORMObjective(BaseModel):
    """SCORM objective."""
    id: str
    score_raw: Optional[float] = Field(default=None, alias="scoreRaw")
    score_min: Optional[float] = Field(default=None, alias="scoreMin")
    score_max: Optional[float] = Field(default=None, alias="scoreMax")
    status: Optional[SCORMStatus] = None


class SCORMInteraction(BaseModel):
    """SCORM interaction (question/activity)."""
    id: str
    type: Optional[str] = None  # "true-false", "choice", "fill-in", "matching", etc.
    timestamp: Optional[str] = None
    correct_responses: List[str] = Field(default=[], alias="correctResponses")
    weighting: Optional[float] = None
    student_response: Optional[str] = Field(default=None, alias="studentResponse")
    result: Optional[str] = None  # "correct", "wrong", "unanticipated", "neutral"
    latency: Optional[str] = None  # Time spent on interaction


class SCORMRuntimeData(BaseModel):
    """Complete SCORM runtime data for a learner session."""
    model_config = {"populate_by_name": True}

    # Core data
    core: SCORMCMICore = Field(default_factory=SCORMCMICore)

    # Suspend data (bookmark/state)
    suspend_data: Optional[str] = Field(default=None, alias="suspendData", max_length=64000)

    # Launch data (from manifest)
    launch_data: Optional[str] = Field(default=None, alias="launchData")

    # Comments
    comments: Optional[str] = None
    comments_from_lms: Optional[str] = Field(default=None, alias="commentsFromLms")

    # Objectives
    objectives: List[SCORMObjective] = []

    # Interactions
    interactions: List[SCORMInteraction] = []

    # Learner preferences
    audio: Optional[float] = None  # -1 to 1
    language: Optional[str] = None
    speed: Optional[float] = None  # -100 to 100
    text: Optional[int] = None  # -1, 0, 1


# ============ API Request/Response Schemas ============

class SCORMPackageUpload(BaseModel):
    """SCORM package upload request."""
    title_ru: str = Field(max_length=500)
    title_tj: str = Field(max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    version: SCORMVersion = SCORMVersion.SCORM_12
    tags: Optional[List[str]] = None


class SCORMPackageRead(BaseModel):
    """SCORM package summary."""
    id: int
    title_ru: str
    title_tj: str
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None

    # Package info
    package_version: Optional[str] = None
    entry_point: Optional[str] = None
    original_filename: str
    file_size: int

    # Status
    status: str
    error_message: Optional[str] = None

    # Timestamps
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SCORMPackageDetail(SCORMPackageRead):
    """SCORM package full details."""
    # Parsed manifest
    manifest: Optional[SCORMManifestParsed] = None

    # Usage stats
    modules_using: int = Field(default=0, alias="modulesUsing")
    total_learners: int = Field(default=0, alias="totalLearners")
    average_score: Optional[float] = Field(default=None, alias="averageScore")
    completion_rate: Optional[float] = Field(default=None, alias="completionRate")

    # Storage info
    storage_key: Optional[str] = Field(default=None, alias="storageKey")
    tags: Optional[List[str]] = None


class SCORMPackageUpdate(BaseModel):
    """SCORM package update request."""
    title_ru: Optional[str] = Field(default=None, max_length=500)
    title_tj: Optional[str] = Field(default=None, max_length=500)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    tags: Optional[List[str]] = None


class SCORMValidationResult(BaseModel):
    """SCORM package validation result."""
    is_valid: bool = Field(alias="isValid")
    version_detected: Optional[SCORMVersion] = Field(default=None, alias="versionDetected")
    errors: List[str] = []
    warnings: List[str] = []

    # Structure info
    has_manifest: bool = Field(default=False, alias="hasManifest")
    has_entry_point: bool = Field(default=False, alias="hasEntryPoint")
    sco_count: int = Field(default=0, alias="scoCount")
    asset_count: int = Field(default=0, alias="assetCount")
    files_count: int = Field(default=0, alias="filesCount")
    total_size_bytes: int = Field(default=0, alias="totalSizeBytes")


class SCORMLaunchData(BaseModel):
    """Data needed to launch SCORM content."""
    model_config = {"populate_by_name": True}

    content_id: int = Field(alias="contentId")
    launch_url: str = Field(alias="launchUrl")
    entry_point: str = Field(alias="entryPoint")

    # API endpoint for runtime calls
    api_endpoint: str = Field(alias="apiEndpoint")

    # Session info
    session_id: str = Field(alias="sessionId")
    module_id: int = Field(alias="moduleId")
    attempt_number: int = Field(default=1, alias="attemptNumber")

    # CMI initialization data
    cmi_data: SCORMRuntimeData = Field(default_factory=SCORMRuntimeData, alias="cmiData")

    # Timing
    time_limit_seconds: Optional[int] = Field(default=None, alias="timeLimitSeconds")
    expires_at: datetime = Field(alias="expiresAt")


class SCORMCommitData(BaseModel):
    """SCORM runtime commit (SetValue) data."""
    model_config = {"populate_by_name": True}

    session_id: str = Field(alias="sessionId")
    module_id: int = Field(alias="moduleId")

    # CMI data updates
    cmi_data: Dict[str, Any] = Field(alias="cmiData")


class SCORMCommitResponse(BaseModel):
    """SCORM commit response."""
    model_config = {"populate_by_name": True}

    success: bool
    error_code: int = Field(default=0, alias="errorCode")
    error_message: Optional[str] = Field(default=None, alias="errorMessage")


class SCORMFinishData(BaseModel):
    """SCORM Finish/Terminate data."""
    model_config = {"populate_by_name": True}

    session_id: str = Field(alias="sessionId")
    module_id: int = Field(alias="moduleId")
    exit_reason: Optional[str] = Field(default=None, alias="exitReason")


class SCORMFinishResponse(BaseModel):
    """SCORM finish response."""
    model_config = {"populate_by_name": True}

    success: bool
    completed: bool = False
    passed: Optional[bool] = None
    score: Optional[float] = None
    total_time: Optional[str] = Field(default=None, alias="totalTime")


class SCORMExportRequest(BaseModel):
    """SCORM package export request."""
    include_learner_data: bool = Field(default=False, alias="includeLearnerData")
    format: str = "zip"  # "zip" only for now


class SCORMExportResponse(BaseModel):
    """SCORM package export response."""
    download_url: str = Field(alias="downloadUrl")
    filename: str
    file_size: int = Field(alias="fileSize")
    expires_at: datetime = Field(alias="expiresAt")


# ============ Progress/Analytics Schemas ============

class SCORMLearnerProgress(BaseModel):
    """Learner's progress on a SCORM module."""
    user_id: int = Field(alias="userId")
    user_name: str = Field(alias="userName")
    module_id: int = Field(alias="moduleId")

    # Status
    status: SCORMStatus
    success_status: Optional[SCORMSuccessStatus] = Field(default=None, alias="successStatus")

    # Score
    score_raw: Optional[float] = Field(default=None, alias="scoreRaw")
    score_scaled: Optional[float] = Field(default=None, alias="scoreScaled")
    score_min: Optional[float] = Field(default=None, alias="scoreMin")
    score_max: Optional[float] = Field(default=None, alias="scoreMax")

    # Time
    total_time: Optional[str] = Field(default=None, alias="totalTime")
    total_time_seconds: int = Field(default=0, alias="totalTimeSeconds")

    # Attempts
    attempt_count: int = Field(default=0, alias="attemptCount")
    last_attempt_at: Optional[datetime] = Field(default=None, alias="lastAttemptAt")

    # Progress
    progress_percent: float = Field(default=0, alias="progressPercent")
    location: Optional[str] = None  # Bookmark


class SCORMModuleStats(BaseModel):
    """Statistics for a SCORM module."""
    module_id: int
    content_id: int
    title_ru: str

    # Learner stats
    total_learners: int = 0
    completed_count: int = 0
    passed_count: int = 0
    failed_count: int = 0
    in_progress_count: int = 0

    # Score stats
    average_score: Optional[float] = None
    min_score: Optional[float] = None
    max_score: Optional[float] = None

    # Time stats
    average_time_seconds: int = 0

    # Rates
    completion_rate: float = 0
    pass_rate: float = 0
