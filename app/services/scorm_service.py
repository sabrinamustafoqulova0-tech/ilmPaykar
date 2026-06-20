"""
SCORM Service - comprehensive SCORM package management.

Supports:
- SCORM 1.2 and SCORM 2004 packages
- Package validation and parsing
- Runtime data management (CMI)
- Progress tracking
- Analytics
"""

import io
import json
import logging
import re
import uuid
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Optional, List, Tuple, Dict, Any
from urllib.parse import quote

from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import select, func

from app.utils.datetime_utils import utc_now
from app.models.course import ContentBankItem, ContentType, CourseModule, ModuleType
from app.models.learning_path import ModuleProgress, ProgressStatus
from app.models.user import User
from app.services.content_service import ContentService
from app.services.storage_service import storage_service
from app.schemas.scorm import (
    SCORMVersion, SCORMStatus, SCORMSuccessStatus,
    SCORMManifestParsed, SCORMOrganization, SCORMItem, SCORMResource,
    SCORMRuntimeData, SCORMCMICore, SCORMObjective, SCORMInteraction,
    SCORMValidationResult, SCORMLaunchData, SCORMLearnerProgress, SCORMModuleStats
)

logger = logging.getLogger(__name__)


# SCORM time format regex
SCORM_TIME_REGEX = re.compile(r'^(\d{2,4}):(\d{2}):(\d{2})(?:\.(\d+))?$')

# SCORM 2004 duration format (ISO 8601)
ISO_DURATION_REGEX = re.compile(r'^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$')


class SCORMService:
    """Service for SCORM package management and runtime."""

    # Class-level session store shared across all instances/requests
    # (in production, use Redis for multi-process deployments)
    _sessions: Dict[str, Dict[str, Any]] = {}

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Package Management ============

    async def validate_package(
        self,
        file_content: bytes,
        filename: str
    ) -> SCORMValidationResult:
        """
        Validate a SCORM package without importing it.

        Returns detailed validation results including errors and warnings.
        """
        result = SCORMValidationResult(
            is_valid=False,
            has_manifest=False,
            has_entry_point=False,
            sco_count=0,
            asset_count=0,
            files_count=0,
            total_size_bytes=len(file_content),
            errors=[],
            warnings=[]
        )

        try:
            with zipfile.ZipFile(io.BytesIO(file_content)) as zf:
                result.files_count = len(zf.namelist())

                # Check for manifest
                manifest_path = self._find_manifest(zf)
                if not manifest_path:
                    result.errors.append("imsmanifest.xml не найден в пакете")
                    return result

                result.has_manifest = True

                # Parse manifest
                try:
                    manifest_content = zf.read(manifest_path)
                    parsed = self._parse_manifest(manifest_content, zf)

                    result.version_detected = parsed.version

                    # Count SCOs and Assets
                    for org in parsed.organizations:
                        result.sco_count += self._count_items(org.items)

                    result.asset_count = len([r for r in parsed.resources if r.scorm_type == 'asset'])

                    # Check entry point
                    if parsed.entry_point:
                        if parsed.entry_point in zf.namelist():
                            result.has_entry_point = True
                        else:
                            result.warnings.append(
                                f"Точка входа '{parsed.entry_point}' указана в манифесте, но файл не найден"
                            )
                    else:
                        # Try to find index.html
                        for name in zf.namelist():
                            if name.lower().endswith('index.html'):
                                result.has_entry_point = True
                                result.warnings.append(
                                    "Точка входа не указана в манифесте, используется index.html"
                                )
                                break

                    # Validate resources
                    for resource in parsed.resources:
                        if resource.href:
                            if resource.href not in zf.namelist():
                                # Check relative path
                                found = any(
                                    name.endswith(resource.href.split('/')[-1])
                                    for name in zf.namelist()
                                )
                                if not found:
                                    result.warnings.append(
                                        f"Ресурс '{resource.href}' не найден в пакете"
                                    )

                    # Check for common issues
                    if result.sco_count == 0:
                        result.warnings.append(
                            "В пакете не найдено SCO объектов (ShareableContentObjects)"
                        )

                    # Package is valid if manifest found and has entry point
                    result.is_valid = result.has_manifest and result.has_entry_point

                except Exception as e:
                    result.errors.append(f"Ошибка парсинга манифеста: {str(e)}")

        except zipfile.BadZipFile:
            result.errors.append("Файл не является корректным ZIP архивом")
        except Exception as e:
            result.errors.append(f"Ошибка валидации: {str(e)}")

        return result

    async def import_package(
        self,
        file_content: bytes,
        filename: str,
        title_ru: str,
        title_tj: str,
        created_by: int,
        description_ru: Optional[str] = None,
        description_tj: Optional[str] = None,
        tags: Optional[List[str]] = None
    ) -> ContentBankItem:
        """
        Import a SCORM package into the content bank.

        1. Validates the package
        2. Uploads to storage
        3. Creates content bank item
        4. Parses and stores manifest data
        """
        # Validate first
        validation = await self.validate_package(file_content, filename)
        if not validation.is_valid:
            errors = "; ".join(validation.errors)
            raise ValueError(f"Невалидный SCORM пакет: {errors}")

        # Determine content type based on version
        content_type = ContentType.SCORM_12
        if validation.version_detected == SCORMVersion.SCORM_2004:
            # We store as SCORM_12 since that's what we have in enum
            # But track version in package_version field
            pass

        # Upload to storage
        folder = "content/scorm"
        storage_key = await storage_service.upload_file(
            file_content=file_content,
            folder=folder,
            filename=filename,
            content_type="application/zip"
        )

        # Parse manifest for storage
        with zipfile.ZipFile(io.BytesIO(file_content)) as zf:
            manifest_path = self._find_manifest(zf)
            manifest_content = zf.read(manifest_path)
            parsed = self._parse_manifest(manifest_content, zf)

        # Create content bank item
        item = ContentBankItem(
            title_ru=title_ru,
            title_tj=title_tj,
            description_ru=description_ru,
            description_tj=description_tj,
            content_type=content_type,
            original_filename=filename,
            storage_key=storage_key,
            file_size=len(file_content),
            mime_type="application/zip",
            package_version=validation.version_detected.value if validation.version_detected else "1.2",
            entry_point=parsed.entry_point,
            manifest_data=json.dumps(parsed.model_dump(by_alias=True)),
            status="ready",
            tags=json.dumps(tags) if tags else None,
            created_by=created_by
        )

        self.session.add(item)
        await self.session.commit()
        await self.session.refresh(item)

        logger.info(f"Imported SCORM package: {item.id} ({filename})")
        return item

    async def get_package(self, content_id: int) -> Optional[ContentBankItem]:
        """Get SCORM or H5P package by ID."""
        result = await self.session.execute(
            select(ContentBankItem).where(
                ContentBankItem.id == content_id,
                ContentBankItem.content_type.in_([ContentType.SCORM_12, ContentType.H5P])
            )
        )
        return result.scalar_one_or_none()

    async def get_package_manifest(self, content_id: int) -> Optional[SCORMManifestParsed]:
        """Get parsed manifest for a SCORM package."""
        item = await self.get_package(content_id)
        if not item or not item.manifest_data:
            return None

        try:
            data = json.loads(item.manifest_data)
            return SCORMManifestParsed(**data)
        except Exception as e:
            logger.error(f"Failed to parse manifest data: {e}")
            return None

    async def reparse_package(self, content_id: int) -> ContentBankItem:
        """
        Re-parse a SCORM package (useful after manifest parser updates).
        """
        item = await self.get_package(content_id)
        if not item:
            raise ValueError("SCORM пакет не найден")

        # Download package
        file_content = await storage_service.download_file(item.storage_key)
        if not file_content:
            raise ValueError("Не удалось загрузить файл пакета")

        # Re-parse
        with zipfile.ZipFile(io.BytesIO(file_content)) as zf:
            manifest_path = self._find_manifest(zf)
            if not manifest_path:
                raise ValueError("imsmanifest.xml не найден")

            manifest_content = zf.read(manifest_path)
            parsed = self._parse_manifest(manifest_content, zf)

        # Update item
        item.entry_point = parsed.entry_point
        item.manifest_data = json.dumps(parsed.model_dump(by_alias=True))
        item.package_version = parsed.version.value
        item.updated_at = utc_now()

        self.session.add(item)
        await self.session.commit()
        await self.session.refresh(item)

        return item

    async def list_packages(
        self,
        search: Optional[str] = None,
        status: Optional[str] = None,
        created_by: Optional[int] = None,
        limit: int = 20,
        offset: int = 0
    ) -> Tuple[List[ContentBankItem], int]:
        """List SCORM packages with filters."""
        query = select(ContentBankItem).where(
            ContentBankItem.content_type == ContentType.SCORM_12
        )

        if status:
            query = query.where(ContentBankItem.status == status)
        if created_by:
            query = query.where(ContentBankItem.created_by == created_by)
        if search:
            query = query.where(
                ContentBankItem.title_ru.ilike(f"%{search}%") |
                ContentBankItem.title_tj.ilike(f"%{search}%") |
                ContentBankItem.original_filename.ilike(f"%{search}%")
            )

        # Count
        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        # Get page
        query = query.order_by(ContentBankItem.created_at.desc())
        query = query.offset(offset).limit(limit)
        result = await self.session.execute(query)

        return list(result.scalars().all()), total

    async def update_package(
        self,
        content_id: int,
        **kwargs
    ) -> Optional[ContentBankItem]:
        """Update SCORM package metadata."""
        item = await self.get_package(content_id)
        if not item:
            return None

        if 'tags' in kwargs:
            kwargs['tags'] = json.dumps(kwargs['tags']) if kwargs['tags'] else None

        for field, value in kwargs.items():
            if value is not None and hasattr(item, field):
                setattr(item, field, value)

        item.updated_at = utc_now()

        self.session.add(item)
        await self.session.commit()
        await self.session.refresh(item)

        return item

    async def delete_package(self, content_id: int) -> bool:
        """Delete SCORM package."""
        item = await self.get_package(content_id)
        if not item:
            return False

        # Check if used by any modules
        module_check = await self.session.execute(
            select(func.count(CourseModule.id)).where(
                CourseModule.content_id == content_id,
                or_(
                    CourseModule.activity_key == ModuleType.SCORM.value,
                    CourseModule.module_type == ModuleType.SCORM,
                ),
            )
        )
        if (module_check.scalar() or 0) > 0:
            raise ValueError("Пакет используется в курсах. Сначала удалите модули.")

        # Delete from storage
        if item.storage_key:
            await storage_service.delete_file(item.storage_key)

        await self.session.delete(item)
        await self.session.commit()

        return True

    async def export_package(
        self,
        content_id: int,
        expires_in: int = 3600
    ) -> Tuple[str, str, int]:
        """
        Get download URL for SCORM package.

        Returns: (download_url, filename, file_size)
        """
        item = await self.get_package(content_id)
        if not item:
            raise ValueError("SCORM пакет не найден")

        if not item.storage_key:
            raise ValueError("Файл пакета не найден")

        download_url = storage_service.get_download_url(
            item.storage_key,
            expires_in=expires_in,
            filename=item.original_filename
        )

        return download_url, item.original_filename, item.file_size

    # ============ Runtime API ============

    async def initialize_session(
        self,
        module_id: int,
        user_id: int,
        api_base_url: str
    ) -> SCORMLaunchData:
        """
        Initialize a SCORM session for a learner.

        Returns launch data including CMI initialization and API endpoints.
        """
        # Get module and content (supports both SCORM and H5P)
        result = await self.session.execute(
            select(CourseModule).where(
                CourseModule.id == module_id,
                or_(
                    CourseModule.activity_key.in_(
                        [ModuleType.SCORM.value, ModuleType.H5P.value]
                    ),
                    CourseModule.module_type.in_([ModuleType.SCORM, ModuleType.H5P]),
                ),
            )
        )
        module = result.scalar_one_or_none()
        if not module:
            raise ValueError("SCORM/H5P модуль не найден")

        if not module.content_id:
            raise ValueError("Модуль не связан с контентом")

        # Get SCORM package
        item = await self.get_package(module.content_id)
        if not item:
            raise ValueError("SCORM пакет не найден")

        content_service = ContentService(self.session)
        if item.status != "ready" or not content_service.has_extracted_entry(item.id, item.entry_point):
            item = await content_service.process_uploaded_file(item.id)

        if item.status != "ready":
            raise ValueError(item.error_message or "SCORM пакет ещё обрабатывается")

        if item.content_type == ContentType.H5P:
            await content_service.ensure_h5p_wrapper(item)

        # Get user
        user_result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = user_result.scalar_one_or_none()
        if not user:
            raise ValueError("Пользователь не найден")

        # Get or create progress
        progress_result = await self.session.execute(
            select(ModuleProgress).where(
                ModuleProgress.course_module_id == module_id,
                ModuleProgress.user_id == user_id
            )
        )
        progress = progress_result.scalar_one_or_none()

        # Load existing runtime data or initialize
        cmi_data = SCORMRuntimeData()

        if progress and progress.runtime_data:
            try:
                existing = json.loads(progress.runtime_data)
                cmi_data = SCORMRuntimeData(**existing)
            except Exception as e:
                logger.warning(f"Failed to parse SCORM runtime data for progress {progress.id}: {e}")

        # Set learner info
        cmi_data.core.student_id = str(user_id)
        cmi_data.core.student_name = f"{user.last_name}, {user.first_name}"

        # Determine entry mode
        if progress and progress.status in ['in_progress', 'completed']:
            cmi_data.core.entry = "resume"
        else:
            cmi_data.core.entry = "ab-initio"

        # Count attempts
        attempt_number = 1
        if progress:
            attempt_number = (progress.attempts or 0) + 1

        # Generate session ID
        session_id = str(uuid.uuid4())

        if not item.entry_point:
            raise ValueError("Не найден entry point пакета")

        # Launch the extracted entry point, not the original ZIP/H5P archive.
        content_url = f"{api_base_url}/api/v1/scorm-content/{item.id}/{quote(item.entry_point, safe='/')}"

        # Store session
        expires_at = utc_now() + timedelta(hours=2)
        self._sessions[session_id] = {
            "module_id": module_id,
            "user_id": user_id,
            "content_id": item.id,
            "cmi_data": cmi_data.model_dump(by_alias=True),
            "started_at": utc_now().isoformat(),
            "expires_at": expires_at.isoformat(),
            "committed": False
        }

        # Build launch data
        launch_data = SCORMLaunchData(
            content_id=item.id,
            launch_url=content_url,
            entry_point=item.entry_point,
            api_endpoint=f"{api_base_url}/api/v1/scorm/runtime",
            session_id=session_id,
            module_id=module_id,
            attempt_number=attempt_number,
            cmi_data=cmi_data,
            time_limit_seconds=module.pass_score,  # Could use a different field
            expires_at=expires_at
        )

        return launch_data

    async def commit_data(
        self,
        session_id: str,
        cmi_data: Dict[str, Any]
    ) -> Tuple[bool, int, Optional[str]]:
        """
        Commit SCORM runtime data (LMSCommit).

        Returns: (success, error_code, error_message)
        """
        session = self._sessions.get(session_id)
        if not session:
            return False, 301, "Session not found"

        # Check expiration
        expires_at = datetime.fromisoformat(session["expires_at"])
        if utc_now() > expires_at:
            return False, 302, "Session expired"

        # Update session data
        session["cmi_data"].update(cmi_data)
        session["committed"] = True

        # Persist to database
        await self._persist_runtime_data(
            module_id=session["module_id"],
            user_id=session["user_id"],
            cmi_data=session["cmi_data"]
        )

        return True, 0, None

    async def finish_session(
        self,
        session_id: str,
        exit_reason: Optional[str] = None
    ) -> Tuple[bool, bool, Optional[bool], Optional[float], Optional[str]]:
        """
        Finish SCORM session (LMSFinish).

        Returns: (success, completed, passed, score, total_time)
        """
        session = self._sessions.get(session_id)
        if not session:
            return False, False, None, None, None

        cmi_data = session["cmi_data"]

        # Calculate total time
        started_at = datetime.fromisoformat(session["started_at"])
        session_time = utc_now() - started_at
        session_time_str = self._seconds_to_scorm_time(int(session_time.total_seconds()))

        # Update core data
        if "core" not in cmi_data:
            cmi_data["core"] = {}

        cmi_data["core"]["sessionTime"] = session_time_str
        if exit_reason:
            cmi_data["core"]["exitReason"] = exit_reason

        # Add session time to total time
        current_total = cmi_data["core"].get("totalTime", "0000:00:00")
        new_total = self._add_scorm_times(current_total, session_time_str)
        cmi_data["core"]["totalTime"] = new_total

        # Persist final data
        await self._persist_runtime_data(
            module_id=session["module_id"],
            user_id=session["user_id"],
            cmi_data=cmi_data
        )

        # Check completion
        status = cmi_data["core"].get("lessonStatus", "not attempted")
        completed = status in ["completed", "passed"]
        passed = True if status == "passed" else None
        score = cmi_data["core"].get("scoreRaw")

        # Clean up session
        del self._sessions[session_id]

        return True, completed, passed, score, new_total

    async def _persist_runtime_data(
        self,
        module_id: int,
        user_id: int,
        cmi_data: Dict[str, Any]
    ):
        """Persist CMI data to database."""
        # Get or create progress
        result = await self.session.execute(
            select(ModuleProgress).where(
                ModuleProgress.course_module_id == module_id,
                ModuleProgress.user_id == user_id
            )
        )
        progress = result.scalar_one_or_none()

        if not progress:
            progress = ModuleProgress(
                course_module_id=module_id,
                user_id=user_id,
                status=ProgressStatus.NOT_STARTED,
                progress_percent=0,
                attempts=0
            )

        # Update from CMI data
        core = cmi_data.get("core", {})

        # Never downgrade a manually-completed module
        current_status = progress.status.value if isinstance(progress.status, ProgressStatus) else progress.status
        already_completed = current_status == ProgressStatus.COMPLETED.value

        # Status mapping
        lesson_status = core.get("lessonStatus", "not attempted")
        if already_completed:
            # Keep COMPLETED status — don't let SCORM runtime overwrite manual completion
            pass
        elif lesson_status == "not attempted":
            progress.status = ProgressStatus.NOT_STARTED
        elif lesson_status in ["incomplete", "browsed"]:
            progress.status = ProgressStatus.IN_PROGRESS
        elif lesson_status == "completed":
            progress.status = ProgressStatus.IN_PROGRESS
        elif lesson_status == "passed":
            progress.status = ProgressStatus.IN_PROGRESS
            progress.passed = True
        elif lesson_status == "failed":
            progress.status = ProgressStatus.FAILED
            progress.passed = False

        # Score
        if core.get("scoreRaw") is not None:
            progress.score = core["scoreRaw"]

        # Time
        total_time = core.get("totalTime")
        if total_time:
            progress.time_spent_seconds = self._scorm_time_to_seconds(total_time)

        # Store full runtime data
        progress.runtime_data = json.dumps(cmi_data)
        progress.updated_at = utc_now()

        self.session.add(progress)
        await self.session.commit()

        if lesson_status == "failed":
            from app.services.gradebook_service import GradebookService

            gradebook_service = GradebookService(self.session)
            await gradebook_service.upsert_module_grade(
                user_id=user_id,
                course_module_id=module_id,
            )

    # ============ Analytics ============

    async def get_learner_progress(
        self,
        module_id: int,
        user_id: int
    ) -> Optional[SCORMLearnerProgress]:
        """Get learner's progress on a SCORM module."""
        result = await self.session.execute(
            select(ModuleProgress, User)
            .join(User, User.id == ModuleProgress.user_id)
            .where(
                ModuleProgress.course_module_id == module_id,
                ModuleProgress.user_id == user_id
            )
        )
        row = result.first()
        if not row:
            return None

        progress, user = row

        # Parse runtime data
        cmi_data = {}
        if progress.runtime_data:
            try:
                cmi_data = json.loads(progress.runtime_data)
            except Exception as e:
                logger.warning(f"Failed to parse runtime data for progress {progress.id}: {e}")

        core = cmi_data.get("core", {})

        # Map status
        status = SCORMStatus.NOT_ATTEMPTED
        status_map = {
            ProgressStatus.NOT_STARTED: SCORMStatus.NOT_ATTEMPTED,
            ProgressStatus.IN_PROGRESS: SCORMStatus.INCOMPLETE,
            ProgressStatus.COMPLETED: SCORMStatus.COMPLETED,
            ProgressStatus.FAILED: SCORMStatus.FAILED
        }
        if progress.status in status_map:
            status = status_map[progress.status]
        if progress.passed is True:
            status = SCORMStatus.PASSED
        elif progress.passed is False:
            status = SCORMStatus.FAILED

        return SCORMLearnerProgress(
            user_id=user_id,
            user_name=f"{user.first_name} {user.last_name}",
            module_id=module_id,
            status=status,
            score_raw=progress.score,
            score_min=core.get("scoreMin"),
            score_max=core.get("scoreMax"),
            total_time=core.get("totalTime"),
            total_time_seconds=progress.time_spent_seconds or 0,
            attempt_count=progress.attempts or 0,
            last_attempt_at=progress.updated_at,
            progress_percent=progress.progress_percent or 0,
            location=core.get("lessonLocation")
        )

    async def get_module_stats(self, module_id: int) -> Optional[SCORMModuleStats]:
        """Get aggregated statistics for a SCORM module."""
        # Get module
        module_result = await self.session.execute(
            select(CourseModule).where(CourseModule.id == module_id)
        )
        module = module_result.scalar_one_or_none()
        if not module:
            return None

        # Get all progress records
        progress_result = await self.session.execute(
            select(ModuleProgress).where(ModuleProgress.course_module_id == module_id)
        )
        progress_list = list(progress_result.scalars().all())

        total = len(progress_list)
        if total == 0:
            return SCORMModuleStats(
                module_id=module_id,
                content_id=module.content_id or 0,
                title_ru=module.title_ru,
                total_learners=0,
                completed_count=0,
                passed_count=0,
                failed_count=0,
                in_progress_count=0,
                completion_rate=0,
                pass_rate=0
            )

        # Calculate stats
        completed = sum(1 for p in progress_list if p.status == ProgressStatus.COMPLETED)
        passed = sum(1 for p in progress_list if p.passed is True)
        failed = sum(1 for p in progress_list if p.passed is False)
        in_progress = sum(1 for p in progress_list if p.status == ProgressStatus.IN_PROGRESS)

        # Score stats
        scores = [p.score for p in progress_list if p.score is not None]
        avg_score = sum(scores) / len(scores) if scores else None
        min_score = min(scores) if scores else None
        max_score = max(scores) if scores else None

        # Time stats
        times = [p.time_spent_seconds for p in progress_list if p.time_spent_seconds]
        avg_time = sum(times) // len(times) if times else 0

        return SCORMModuleStats(
            module_id=module_id,
            content_id=module.content_id or 0,
            title_ru=module.title_ru,
            total_learners=total,
            completed_count=completed,
            passed_count=passed,
            failed_count=failed,
            in_progress_count=in_progress,
            average_score=avg_score,
            min_score=min_score,
            max_score=max_score,
            average_time_seconds=avg_time,
            completion_rate=(completed / total * 100) if total > 0 else 0,
            pass_rate=(passed / completed * 100) if completed > 0 else 0
        )

    # ============ Manifest Parsing ============

    def _find_manifest(self, zf: zipfile.ZipFile) -> Optional[str]:
        """Find imsmanifest.xml in ZIP file."""
        for name in zf.namelist():
            if name.lower().endswith('imsmanifest.xml'):
                return name
        return None

    def _parse_manifest(
        self,
        manifest_content: bytes,
        zf: zipfile.ZipFile
    ) -> SCORMManifestParsed:
        """Parse SCORM manifest XML."""
        root = ET.fromstring(manifest_content)

        # Detect version and namespaces
        ns = self._detect_namespaces(root)
        version = self._detect_version(root, ns)

        # Get manifest identifier
        identifier = root.get('identifier', '')

        # Parse organizations
        organizations = []
        default_org = None

        orgs_elem = root.find('.//imscp:organizations', ns) or root.find('.//organizations')
        if orgs_elem is not None:
            default_org = orgs_elem.get('default')

            for org_elem in orgs_elem.findall('imscp:organization', ns) or orgs_elem.findall('organization'):
                org = self._parse_organization(org_elem, ns)
                organizations.append(org)

        # Parse resources
        resources = []
        entry_point = None

        resources_elem = root.find('.//imscp:resources', ns) or root.find('.//resources')
        if resources_elem is not None:
            for res_elem in resources_elem.findall('imscp:resource', ns) or resources_elem.findall('resource'):
                resource = self._parse_resource(res_elem, ns, zf)
                resources.append(resource)

                # First resource with href is typically entry point
                if not entry_point and resource.href:
                    entry_point = resource.href

        # If no entry point found, look for index.html
        if not entry_point:
            for name in zf.namelist():
                if name.lower().endswith('index.html'):
                    entry_point = name
                    break

        # Get title from first organization
        title = None
        if organizations:
            title = organizations[0].title

        return SCORMManifestParsed(
            identifier=identifier,
            version=version,
            title=title,
            default_organization=default_org,
            organizations=organizations,
            resources=resources,
            entry_point=entry_point,
            files_count=len(zf.namelist()),
            total_size_bytes=sum(info.file_size for info in zf.infolist())
        )

    def _detect_namespaces(self, root: ET.Element) -> Dict[str, str]:
        """Detect XML namespaces from manifest."""
        ns = {
            'imscp': 'http://www.imsproject.org/xsd/imscp_rootv1p1p2',
            'adlcp': 'http://www.adlnet.org/xsd/adlcp_rootv1p2',
            'imsss': 'http://www.imsglobal.org/xsd/imsss',
            'adlseq': 'http://www.adlnet.org/xsd/adlseq_v1p3',
            'adlnav': 'http://www.adlnet.org/xsd/adlnav_v1p3'
        }

        # Check for SCORM 2004 namespaces
        root_ns = root.tag.split('}')[0].strip('{') if '}' in root.tag else ''
        if '2004' in root_ns or 'imscpv1p1' in root_ns:
            ns['imscp'] = root_ns

        return ns

    def _detect_version(self, root: ET.Element, ns: Dict[str, str]) -> SCORMVersion:
        """Detect SCORM version from manifest."""
        # Check for SCORM 2004 indicators
        if root.find('.//imsss:sequencing', ns) is not None:
            return SCORMVersion.SCORM_2004

        if root.find('.//adlseq:*', ns) is not None:
            return SCORMVersion.SCORM_2004

        # Check schemaversion
        schema_elem = root.find('.//schemaversion')
        if schema_elem is not None and schema_elem.text:
            if '2004' in schema_elem.text:
                return SCORMVersion.SCORM_2004

        return SCORMVersion.SCORM_12

    def _parse_organization(
        self,
        org_elem: ET.Element,
        ns: Dict[str, str]
    ) -> SCORMOrganization:
        """Parse organization element."""
        identifier = org_elem.get('identifier', '')

        title_elem = org_elem.find('imscp:title', ns) or org_elem.find('title')
        title = title_elem.text if title_elem is not None else identifier

        items = []
        for item_elem in org_elem.findall('imscp:item', ns) or org_elem.findall('item'):
            item = self._parse_item(item_elem, ns)
            items.append(item)

        return SCORMOrganization(
            identifier=identifier,
            title=title,
            items=items
        )

    def _parse_item(self, item_elem: ET.Element, ns: Dict[str, str]) -> SCORMItem:
        """Parse item element recursively."""
        identifier = item_elem.get('identifier', '')
        identifierref = item_elem.get('identifierref')

        title_elem = item_elem.find('imscp:title', ns) or item_elem.find('title')
        title = title_elem.text if title_elem is not None else identifier

        # SCORM 1.2 specific
        prerequisites = None
        prereq_elem = item_elem.find('adlcp:prerequisites', ns)
        if prereq_elem is not None:
            prerequisites = prereq_elem.text

        mastery_score = None
        mastery_elem = item_elem.find('adlcp:masteryscore', ns)
        if mastery_elem is not None:
            try:
                mastery_score = float(mastery_elem.text)
            except (ValueError, TypeError):
                pass

        # Parse children
        children = []
        for child_elem in item_elem.findall('imscp:item', ns) or item_elem.findall('item'):
            child = self._parse_item(child_elem, ns)
            children.append(child)

        return SCORMItem(
            identifier=identifier,
            title=title,
            identifierref=identifierref,
            prerequisites=prerequisites,
            mastery_score=mastery_score,
            children=children
        )

    def _parse_resource(
        self,
        res_elem: ET.Element,
        ns: Dict[str, str],
        zf: zipfile.ZipFile
    ) -> SCORMResource:
        """Parse resource element."""
        identifier = res_elem.get('identifier', '')
        res_type = res_elem.get('type')
        href = res_elem.get('href')
        scorm_type = res_elem.get('{%s}scormtype' % ns.get('adlcp', ''))

        # Collect files
        files = []
        for file_elem in res_elem.findall('imscp:file', ns) or res_elem.findall('file'):
            file_href = file_elem.get('href')
            if file_href:
                files.append(file_href)

        return SCORMResource(
            identifier=identifier,
            type=res_type,
            href=href,
            scorm_type=scorm_type,
            files=files
        )

    def _count_items(self, items: List[SCORMItem]) -> int:
        """Count total items including nested."""
        count = len(items)
        for item in items:
            count += self._count_items(item.children)
        return count

    # ============ Time Utilities ============

    def _scorm_time_to_seconds(self, scorm_time: str) -> int:
        """Convert SCORM time format to seconds."""
        # Try SCORM 1.2 format: HHHH:MM:SS.ss
        match = SCORM_TIME_REGEX.match(scorm_time)
        if match:
            hours = int(match.group(1))
            minutes = int(match.group(2))
            seconds = int(match.group(3))
            return hours * 3600 + minutes * 60 + seconds

        # Try ISO 8601 duration (SCORM 2004)
        match = ISO_DURATION_REGEX.match(scorm_time)
        if match:
            years = int(match.group(1) or 0)
            months = int(match.group(2) or 0)
            days = int(match.group(3) or 0)
            hours = int(match.group(4) or 0)
            minutes = int(match.group(5) or 0)
            seconds = float(match.group(6) or 0)

            # Approximate conversion
            total = (years * 365 + months * 30 + days) * 86400
            total += hours * 3600 + minutes * 60 + int(seconds)
            return total

        return 0

    def _seconds_to_scorm_time(self, seconds: int) -> str:
        """Convert seconds to SCORM 1.2 time format."""
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        return f"{hours:04d}:{minutes:02d}:{secs:02d}"

    def _add_scorm_times(self, time1: str, time2: str) -> str:
        """Add two SCORM times together."""
        seconds1 = self._scorm_time_to_seconds(time1)
        seconds2 = self._scorm_time_to_seconds(time2)
        return self._seconds_to_scorm_time(seconds1 + seconds2)
