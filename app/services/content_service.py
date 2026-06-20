"""
Content Service - content bank management.
"""

import io
import json
import logging
import os
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, List, Tuple

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func

from app.core.config import settings
from app.models.course import ContentBankItem, ContentType
from app.services.storage_service import storage_service
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


# Content type mappings
MIME_TO_CONTENT_TYPE = {
    'video/mp4': ContentType.VIDEO,
    'video/webm': ContentType.VIDEO,
    'video/quicktime': ContentType.VIDEO,
    'audio/mpeg': ContentType.AUDIO,
    'audio/mp3': ContentType.AUDIO,
    'audio/wav': ContentType.AUDIO,
    'application/pdf': ContentType.PDF,
    'image/jpeg': ContentType.IMAGE,
    'image/png': ContentType.IMAGE,
    'image/gif': ContentType.IMAGE,
    'image/webp': ContentType.IMAGE,
}


class ContentService:
    """Service for content bank management."""

    SCORM_STORAGE_ROOT = settings.SCORM_STORAGE_ROOT
    LEGACY_SCORM_STORAGE_ROOT = "/storage/scorm"
    H5P_VENDOR_ROOT = Path(__file__).resolve().parents[2] / "vendor" / "h5p"
    H5P_CORE_VENDOR_ROOT = H5P_VENDOR_ROOT / "core"
    H5P_LIBRARY_VENDOR_ROOT = H5P_VENDOR_ROOT / "libraries"
    H5P_CORE_STYLES = [
        "styles/h5p-fonts.css",
        "styles/h5p.css",
        "styles/h5p-confirmation-dialog.css",
        "styles/h5p-core-button.css",
        "styles/h5p-theme.css",
        "styles/h5p-theme-variables.css",
        "styles/h5p-tooltip.css",
        "styles/h5p-table.css",
    ]
    H5P_CORE_SCRIPTS = [
        "js/jquery.js",
        "js/h5p.js",
        "js/h5p-event-dispatcher.js",
        "js/h5p-x-api-event.js",
        "js/h5p-x-api.js",
        "js/h5p-content-type.js",
        "js/h5p-confirmation-dialog.js",
        "js/h5p-action-bar.js",
        "js/request-queue.js",
        "js/h5p-tooltip.js",
    ]

    def __init__(self, session: AsyncSession):
        self.session = session

    def _scorm_storage_candidates(self, content_id: int) -> List[Path]:
        candidates = [Path(self.SCORM_STORAGE_ROOT) / str(content_id)]
        legacy = Path(self.LEGACY_SCORM_STORAGE_ROOT) / str(content_id)
        if legacy != candidates[0]:
            candidates.append(legacy)
        return candidates

    def _get_scorm_extract_dir(self, content_id: int) -> Path:
        return self._scorm_storage_candidates(content_id)[0]

    def _get_existing_scorm_extract_dir(self, content_id: int) -> Optional[Path]:
        for candidate in self._scorm_storage_candidates(content_id):
            if candidate.exists():
                return candidate
        return None

    def has_extracted_entry(self, content_id: int, entry_point: Optional[str]) -> bool:
        if not entry_point:
            return False

        extract_dir = self._get_existing_scorm_extract_dir(content_id)
        if not extract_dir:
            return False

        return (extract_dir / entry_point).exists()

    def _get_h5p_expected_libraries(self, h5p_json: dict) -> List[str]:
        """Return unique H5P machine names that should be present for runtime rendering."""
        dependencies = list(h5p_json.get('preloadedDependencies') or [])
        main_library = h5p_json.get('mainLibrary')
        if main_library and all(dep.get('machineName') != main_library for dep in dependencies):
            dependencies.insert(0, {'machineName': main_library})

        names: List[str] = []
        for dep in dependencies:
            machine_name = dep.get('machineName')
            if machine_name and machine_name not in names:
                names.append(machine_name)
        return names

    def _get_h5p_library_inventory(self, file_list: List[str], h5p_json: dict) -> Tuple[List[str], List[str]]:
        """Detect which declared H5P libraries are actually present in the extracted package."""
        root_dirs = sorted({
            name.split('/', 1)[0]
            for name in file_list
            if '/' in name and not name.startswith('content/')
        })

        available: List[str] = []
        missing: List[str] = []
        for machine_name in self._get_h5p_expected_libraries(h5p_json):
            prefix = f"{machine_name}-"
            matches = [dirname for dirname in root_dirs if dirname == machine_name or dirname.startswith(prefix)]
            if matches:
                available.append(matches[0])
            else:
                missing.append(machine_name)

        return available, missing

    def _get_h5p_vendor_library_dir(self, library_id: str) -> Path:
        return self.H5P_LIBRARY_VENDOR_ROOT / library_id

    def _get_h5p_core_file_urls(self) -> Tuple[List[str], List[str]]:
        styles = [f"/api/v1/h5p-core/{path}" for path in self.H5P_CORE_STYLES]
        scripts = [f"/api/v1/h5p-core/{path}" for path in self.H5P_CORE_SCRIPTS]
        return styles, scripts

    def _parse_h5p_dependency(self, dependency: dict) -> Optional[str]:
        machine_name = dependency.get('machineName')
        major = dependency.get('majorVersion')
        minor = dependency.get('minorVersion')
        if machine_name is None or major is None or minor is None:
            return None
        return f"{machine_name}-{major}.{minor}"

    def _parse_h5p_library_string(self, value: str) -> Optional[str]:
        parts = value.rsplit(' ', 1)
        if len(parts) != 2 or '.' not in parts[1]:
            return None
        machine_name, version = parts
        major, minor = version.split('.', 1)
        if not machine_name or not major.isdigit() or not minor.isdigit():
            return None
        return f"{machine_name}-{major}.{minor}"

    def _iter_embedded_h5p_libraries(self, value: Any) -> List[str]:
        found: List[str] = []

        def visit(node: Any):
            if isinstance(node, dict):
                library_string = node.get('library')
                if isinstance(library_string, str):
                    library_id = self._parse_h5p_library_string(library_string)
                    if library_id and library_id not in found:
                        found.append(library_id)
                for child in node.values():
                    visit(child)
            elif isinstance(node, list):
                for child in node:
                    visit(child)

        visit(value)
        return found

    def _resolve_h5p_library_dir(self, extract_dir: Path, library_id: str) -> Optional[Path]:
        package_dir = extract_dir / library_id
        if package_dir.exists():
            return package_dir

        vendor_dir = self._get_h5p_vendor_library_dir(library_id)
        if vendor_dir.exists():
            return vendor_dir

        return None

    def _load_h5p_library_definition(self, extract_dir: Path, library_id: str) -> Optional[Tuple[Path, dict]]:
        library_dir = self._resolve_h5p_library_dir(extract_dir, library_id)
        if not library_dir:
            return None

        library_json_path = library_dir / 'library.json'
        if not library_json_path.exists():
            return None

        with open(library_json_path, 'r', encoding='utf-8') as f:
            return library_dir, json.load(f)

    def _get_h5p_main_library_id(self, h5p_json: dict) -> Optional[str]:
        main_library = h5p_json.get('mainLibrary')
        if not main_library:
            return None

        for dependency in h5p_json.get('preloadedDependencies', []):
            if dependency.get('machineName') == main_library:
                return self._parse_h5p_dependency(dependency)

        return None

    def _collect_h5p_runtime_assets(
        self,
        content_id: int,
        extract_dir: Path,
        h5p_json: dict,
        content_json: Optional[dict],
    ) -> Tuple[List[str], List[str], List[str], Optional[str]]:
        requested_library_ids: List[str] = []

        main_library_id = self._get_h5p_main_library_id(h5p_json)
        if main_library_id:
            requested_library_ids.append(main_library_id)

        for dependency in h5p_json.get('preloadedDependencies', []):
            library_id = self._parse_h5p_dependency(dependency)
            if library_id and library_id not in requested_library_ids:
                requested_library_ids.append(library_id)

        for library_id in self._iter_embedded_h5p_libraries(content_json or {}):
            if library_id not in requested_library_ids:
                requested_library_ids.append(library_id)

        ordered_library_ids: List[str] = []
        missing_library_ids: List[str] = []
        visited: set[str] = set()

        def visit(library_id: str):
            if library_id in visited:
                return
            visited.add(library_id)

            library_data = self._load_h5p_library_definition(extract_dir, library_id)
            if not library_data:
                missing_library_ids.append(library_id)
                return

            _, library_json = library_data
            for dependency in library_json.get('preloadedDependencies', []):
                dep_id = self._parse_h5p_dependency(dependency)
                if dep_id:
                    visit(dep_id)

            ordered_library_ids.append(library_id)

        for library_id in requested_library_ids:
            visit(library_id)

        styles: List[str] = []
        scripts: List[str] = []
        for library_id in ordered_library_ids:
            library_data = self._load_h5p_library_definition(extract_dir, library_id)
            if not library_data:
                continue

            _, library_json = library_data
            for asset in library_json.get('preloadedCss', []):
                path = asset.get('path')
                if path:
                    styles.append(f"/api/v1/h5p-assets/{content_id}/libraries/{library_id}/{path}")
            for asset in library_json.get('preloadedJs', []):
                path = asset.get('path')
                if path:
                    scripts.append(f"/api/v1/h5p-assets/{content_id}/libraries/{library_id}/{path}")

        return styles, scripts, missing_library_ids, main_library_id

    def _build_h5p_integration(
        self,
        content_id: int,
        title: str,
        main_library_id: str,
        content_json: dict,
        styles: List[str],
        scripts: List[str],
    ) -> dict:
        core_styles, core_scripts = self._get_h5p_core_file_urls()
        machine_name, version = main_library_id.rsplit('-', 1)
        major, minor = version.split('.', 1)

        metadata = {
            'title': title,
            'license': 'U',
            'defaultLanguage': 'en',
        }

        return {
            'baseUrl': '/',
            'url': f"/api/v1/h5p-assets/{content_id}",
            'urlLibraries': f"/api/v1/h5p-assets/{content_id}/libraries",
            'core': {
                'styles': core_styles,
                'scripts': core_scripts,
            },
            'saveFreq': False,
            'postUserStatistics': False,
            'siteUrl': settings.FRONTEND_URL,
            'theme': {'density': 'large'},
            'l10n': {},
            'contents': {
                f'cid-{content_id}': {
                    'library': f"{machine_name} {major}.{minor}",
                    'jsonContent': json.dumps(content_json, ensure_ascii=False),
                    'metadata': metadata,
                    'styles': styles,
                    'scripts': scripts,
                    'contentUrl': f"/api/v1/scorm-content/{content_id}/content",
                    'url': f"/api/v1/scorm-content/{content_id}/index.html",
                    'displayOptions': {
                        'frame': True,
                        'export': False,
                        'embed': False,
                        'copyright': True,
                        'icon': True,
                    },
                    'fullScreen': 1,
                    'contentUserData': {
                        '0': {
                            'state': 'false',
                        }
                    },
                }
            }
        }

    def _generate_h5p_official_wrapper(
        self,
        content_id: int,
        title: str,
        integration: dict,
        styles: List[str],
        scripts: List[str],
    ) -> str:
        safe_title = title.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
        tags = []
        for path in styles:
            tags.append(f'<link rel="stylesheet" href="{path}">')
        for path in scripts:
            tags.append(f'<script src="{path}"></script>')

        return f"""<!doctype html>
<html lang="ru" class="h5p-iframe">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{safe_title}</title>
  <style>
    html, body {{
      margin: 0;
      padding: 0;
      background: transparent;
    }}
    .h5p-embed-frame {{
      display: block;
      width: 100%;
      height: 1px;
      border: 0;
    }}
  </style>
  {' '.join(tags)}
</head>
<body>
  <script>
    H5PIntegration = {json.dumps(integration, ensure_ascii=False)};
  </script>
  <iframe
    class="h5p-iframe h5p-embed-frame"
    data-content-id="{content_id}"
    src="about:blank"
    title="{safe_title}"
    allowfullscreen="allowfullscreen"
  ></iframe>
  <script src="/api/v1/h5p-core/js/h5p-resizer.js" charset="UTF-8"></script>
</body>
</html>"""

    def _rewrite_h5p_wrapper(self, item: ContentBankItem, extract_dir: Path) -> None:
        if item.content_type != ContentType.H5P:
            return

        h5p_json_path = extract_dir / 'h5p.json'
        manifest: dict[str, Any] = {}
        if item.manifest_data:
            try:
                manifest = json.loads(item.manifest_data)
            except Exception as exc:
                logger.warning(f"Failed to parse H5P manifest for content {item.id}: {exc}")

        h5p_json: dict[str, Any] = {}
        if h5p_json_path.exists():
            with open(h5p_json_path, 'r', encoding='utf-8') as f:
                h5p_json = json.load(f)

        title = h5p_json.get('title') or manifest.get('title') or 'H5P Content'
        main_library = h5p_json.get('mainLibrary') or manifest.get('mainLibrary') or ''
        preloaded_dependencies = h5p_json.get('preloadedDependencies') or manifest.get('preloadedDependencies') or []

        file_list = [
            str(path.relative_to(extract_dir)).replace(os.sep, '/')
            for path in extract_dir.rglob('*')
            if path.is_file()
        ]
        if h5p_json:
            _, missing_libraries = self._get_h5p_library_inventory(file_list, h5p_json)
        else:
            missing_libraries = manifest.get('missingLibraries') or []

        wrapper_html = self._generate_h5p_wrapper(
            item.id,
            title,
            main_library,
            (extract_dir / 'content' / 'content.json').exists(),
            preloaded_dependencies,
            missing_libraries,
        )

        with open(extract_dir / 'index.html', 'w', encoding='utf-8') as f:
            f.write(wrapper_html)

    async def ensure_h5p_wrapper(self, item: ContentBankItem) -> None:
        if item.content_type != ContentType.H5P:
            return

        extract_dir = self._get_existing_scorm_extract_dir(item.id)
        if not extract_dir:
            return

        self._rewrite_h5p_wrapper(item, extract_dir)

    async def create_content_item(
        self,
        title_ru: str,
        title_tj: str,
        content_type: ContentType,
        original_filename: str,
        created_by: int,
        **kwargs
    ) -> ContentBankItem:
        """Create content item record."""
        tags = kwargs.pop('tags', None)

        item = ContentBankItem(
            title_ru=title_ru,
            title_tj=title_tj,
            content_type=content_type,
            original_filename=original_filename,
            created_by=created_by,
            status="processing",
            tags=json.dumps(tags) if tags else None,
            **kwargs
        )

        self.session.add(item)
        await self.session.commit()
        await self.session.refresh(item)

        return item

    async def get_upload_url(
        self,
        content_id: int,
        filename: str,
        content_type_hint: Optional[str] = None
    ) -> Tuple[str, str]:
        """Get presigned URL for uploading content file."""
        item = await self.get_content_item(content_id)
        if not item:
            raise ValueError("Content item not found")

        folder = f"content/{item.content_type.value}"
        url, storage_key = storage_service.get_upload_url(
            folder=folder,
            filename=filename,
            content_type=content_type_hint
        )

        # Update storage key
        item.storage_key = storage_key
        self.session.add(item)
        await self.session.commit()

        return url, storage_key

    async def process_uploaded_file(
        self,
        content_id: int,
        file_content: Optional[bytes] = None
    ) -> ContentBankItem:
        """
        Process uploaded file - extract metadata, parse SCORM/H5P.

        For videos, processing is async via Celery - item remains "processing"
        until the background task completes.
        """
        item = await self.get_content_item(content_id)
        if not item:
            raise ValueError("Content item not found")

        try:
            # Get file info from storage
            file_info = await storage_service.get_file_info(item.storage_key)
            if file_info:
                item.file_size = file_info['size']
                item.mime_type = file_info.get('content_type')

            # Process based on content type
            is_async_processing = False

            if item.content_type == ContentType.SCORM_12:
                await self._process_scorm(item, file_content)
            elif item.content_type == ContentType.H5P:
                await self._process_h5p(item, file_content)
            elif item.content_type == ContentType.VIDEO:
                await self._process_video(item)
                is_async_processing = True  # Video processing is async

            # Only mark as ready if not async processing
            if not is_async_processing:
                item.status = "ready"
            item.updated_at = utc_now()

        except Exception as e:
            logger.error(f"Failed to process content {content_id}: {e}")
            item.status = "error"
            item.error_message = str(e)[:500]

        self.session.add(item)
        await self.session.commit()
        await self.session.refresh(item)

        return item

    # ── SCORM constants ────────────────────────────────────────────────────
    MAX_SCORM_SIZE = 500 * 1024 * 1024  # 500 MB
    # Dangerous file extensions that must be blocked
    BLOCKED_EXTENSIONS = {
        '.php', '.py', '.rb', '.pl', '.cgi', '.sh', '.bat', '.cmd',
        '.exe', '.dll', '.so', '.jsp', '.asp', '.aspx', '.cfm',
    }
    # Allowed static file extensions
    ALLOWED_EXTENSIONS = {
        '.html', '.htm', '.js', '.css', '.json', '.xml', '.xsd', '.dtd',
        '.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp', '.bmp', '.ico',
        '.mp3', '.mp4', '.ogg', '.wav', '.webm', '.m4a', '.m4v',
        '.woff', '.woff2', '.ttf', '.eot', '.otf',
        '.pdf', '.txt', '.csv', '.swf',
    }

    async def _process_scorm(
        self,
        item: ContentBankItem,
        file_content: Optional[bytes] = None
    ):
        """
        Full SCORM package processing pipeline.

        Steps:
         1. Validate ZIP (extension, integrity, Zip Slip, size)
         2. Find and validate imsmanifest.xml
         3. Detect SCORM version (1.2 / 2004) by namespace
         4. Extract metadata (title, description)
         5. Parse organizations → items (module tree)
         6. Parse resources (identifier, href, type)
         7. Link item.identifierref → resource.identifier → launch file
         8. Extract to /storage/scorm/{content_id}/
         9. Verify launch file exists and is HTML
        10. Block server-side scripts
        11. Prepare SCORM runtime data template
        12. Save all to DB
        """
        if not file_content:
            # Download from storage if not provided
            file_content = storage_service.download_file(item.storage_key)
            if not file_content:
                raise ValueError("SCORM package not found in storage")

        # ── Step 1: Validate ZIP ──────────────────────────────────────────
        if len(file_content) > self.MAX_SCORM_SIZE:
            raise ValueError(f"Package too large ({len(file_content)} bytes, max {self.MAX_SCORM_SIZE})")

        try:
            zf = zipfile.ZipFile(io.BytesIO(file_content))
        except zipfile.BadZipFile:
            raise ValueError("Invalid SCORM package — not a valid ZIP file")

        with zf:
            file_list = zf.namelist()
            if not file_list:
                raise ValueError("Empty ZIP archive")

            # Zip Slip protection
            for name in file_list:
                if name.startswith('/') or '..' in name:
                    raise ValueError(f"Unsafe path in archive: {name}")

            # ── Step 2: Find imsmanifest.xml ──────────────────────────────
            manifest_path = None
            for name in file_list:
                basename = name.split('/')[-1].lower()
                if basename == 'imsmanifest.xml':
                    manifest_path = name
                    break

            if not manifest_path:
                raise ValueError("imsmanifest.xml not found in SCORM package root")

            manifest_content = zf.read(manifest_path)
            root = ET.fromstring(manifest_content)

            # ── Step 3: Detect SCORM version ──────────────────────────────
            scorm_version = self._detect_scorm_version(root)
            item.package_version = scorm_version

            # ── Step 4: Extract metadata ──────────────────────────────────
            metadata = self._extract_scorm_metadata(root, scorm_version)

            # ── Step 5: Parse organizations → items ───────────────────────
            organizations = self._parse_scorm_organizations(root, scorm_version)

            # ── Step 6: Parse resources ───────────────────────────────────
            resources = self._parse_scorm_resources(root, scorm_version)

            # ── Step 7: Determine launch file ─────────────────────────────
            entry_point = self._determine_launch_file(organizations, resources, file_list)

            if not entry_point:
                raise ValueError("Could not determine launch file (entry point) for SCORM package")

            # ── Step 8: Extract to /storage/scorm/{content_id}/ ───────────
            extract_dir = self._get_scorm_extract_dir(item.id)
            extract_dir.mkdir(parents=True, exist_ok=True)

            # Determine prefix (manifest might be in subdirectory)
            prefix = ''
            if '/' in manifest_path:
                prefix = manifest_path.rsplit('/', 1)[0] + '/'

            blocked_files = []
            extracted_count = 0
            for name in file_list:
                # Skip directories
                if name.endswith('/'):
                    continue

                # Security: block server-side scripts
                _, ext = os.path.splitext(name.lower())
                if ext in self.BLOCKED_EXTENSIONS:
                    blocked_files.append(name)
                    continue

                # Resolve target path safely
                rel_name = name[len(prefix):] if prefix and name.startswith(prefix) else name
                target_path = os.path.normpath(os.path.join(str(extract_dir), rel_name))

                # Extra Zip Slip protection after normpath
                if not target_path.startswith(os.path.normpath(str(extract_dir))):
                    blocked_files.append(name)
                    continue

                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                with open(target_path, 'wb') as f:
                    f.write(zf.read(name))
                extracted_count += 1

            # ── Step 9: Verify launch file exists and is HTML ─────────────
            launch_path = os.path.join(str(extract_dir), entry_point)
            if not os.path.exists(launch_path):
                raise ValueError(f"Launch file '{entry_point}' not found after extraction")

            launch_ext = os.path.splitext(entry_point.lower())[1]
            if launch_ext not in ('.html', '.htm'):
                logger.warning(f"Launch file '{entry_point}' is not HTML (ext={launch_ext})")

            # ── Step 10-12: Save results ──────────────────────────────────
            item.entry_point = entry_point
            item.manifest_data = json.dumps({
                'version': scorm_version,
                'title': metadata.get('title'),
                'description': metadata.get('description'),
                'entry_point': entry_point,
                'organizations': organizations,
                'resources': [
                    {'identifier': r['identifier'], 'href': r.get('href'), 'type': r.get('type')}
                    for r in resources
                ],
                'files_count': extracted_count,
                'blocked_files': blocked_files,
                'runtime_template': {
                    'cmi.core.lesson_status': 'not attempted',
                    'cmi.core.score.raw': '',
                    'cmi.core.score.min': '0',
                    'cmi.core.score.max': '100',
                    'cmi.suspend_data': '',
                    'cmi.core.lesson_location': '',
                    'cmi.core.total_time': '0000:00:00',
                    'cmi.core.entry': 'ab-initio',
                },
            }, ensure_ascii=False)

            logger.info(
                f"SCORM package processed: content_id={item.id}, version={scorm_version}, "
                f"entry_point={entry_point}, files={extracted_count}, blocked={len(blocked_files)}"
            )

    def _detect_scorm_version(self, root: ET.Element) -> str:
        """Detect SCORM version from manifest namespace."""
        root_tag = root.tag.lower()
        all_ns = set()
        for elem in root.iter():
            if '}' in elem.tag:
                ns = elem.tag.split('}')[0].lstrip('{')
                all_ns.add(ns)

        # SCORM 2004 namespaces
        scorm2004_ns = {
            'http://www.adlnet.org/xsd/adlcp_v1p3',
            'http://www.adlnet.org/xsd/adlseq_v1p3',
            'http://www.imsglobal.org/xsd/imscp_v1p1',
        }
        if all_ns & scorm2004_ns:
            return '2004'

        # SCORM 1.2 namespaces
        scorm12_ns = {
            'http://www.imsproject.org/xsd/imscp_rootv1p1p2',
            'http://www.adlnet.org/xsd/adlcp_rootv1p2',
        }
        if all_ns & scorm12_ns:
            return '1.2'

        # Fallback: check schemaversion element
        for elem in root.iter():
            tag = elem.tag.split('}')[-1].lower() if '}' in elem.tag else elem.tag.lower()
            if tag == 'schemaversion' and elem.text:
                ver = elem.text.strip()
                if '2004' in ver or '1.3' in ver:
                    return '2004'
                if '1.2' in ver:
                    return '1.2'

        return '1.2'  # Default

    def _extract_scorm_metadata(self, root: ET.Element, version: str) -> dict:
        """Extract metadata (title, description) from manifest."""
        metadata = {}

        # Try multiple namespace patterns
        for tag_path in [
            './/lom:general/lom:title/lom:langstring',
            './/general/title/langstring',
            './/general/title/string',
        ]:
            # Namespace-agnostic search
            for elem in root.iter():
                tag = elem.tag.split('}')[-1].lower() if '}' in elem.tag else elem.tag.lower()
                if tag == 'langstring' or tag == 'string':
                    parent = None
                    # Walk up to find title/description context
                    for p in root.iter():
                        for child in p:
                            if child is elem:
                                parent = p
                                break
                    if parent is not None:
                        parent_tag = parent.tag.split('}')[-1].lower() if '}' in parent.tag else parent.tag.lower()
                        if parent_tag == 'title' and 'title' not in metadata and elem.text:
                            metadata['title'] = elem.text.strip()
                        elif parent_tag == 'description' and 'description' not in metadata and elem.text:
                            metadata['description'] = elem.text.strip()

        # Fallback: get title from first organization
        if 'title' not in metadata:
            for elem in root.iter():
                tag = elem.tag.split('}')[-1].lower() if '}' in elem.tag else elem.tag.lower()
                if tag == 'organization':
                    for child in elem:
                        child_tag = child.tag.split('}')[-1].lower() if '}' in child.tag else child.tag.lower()
                        if child_tag == 'title' and child.text:
                            metadata['title'] = child.text.strip()
                            break
                    break

        return metadata

    def _parse_scorm_organizations(self, root: ET.Element, version: str) -> list:
        """Parse organizations and items into a tree structure."""
        orgs = []
        for elem in root.iter():
            tag = elem.tag.split('}')[-1].lower() if '}' in elem.tag else elem.tag.lower()
            if tag == 'organization':
                org = {
                    'identifier': elem.get('identifier', ''),
                    'title': '',
                    'items': [],
                }
                for child in elem:
                    child_tag = child.tag.split('}')[-1].lower() if '}' in child.tag else child.tag.lower()
                    if child_tag == 'title' and child.text:
                        org['title'] = child.text.strip()
                    elif child_tag == 'item':
                        org['items'].append(self._parse_scorm_item(child))
                orgs.append(org)
        return orgs

    def _parse_scorm_item(self, elem: ET.Element) -> dict:
        """Recursively parse a SCORM item element."""
        item = {
            'identifier': elem.get('identifier', ''),
            'identifierref': elem.get('identifierref', ''),
            'title': '',
            'children': [],
        }
        for child in elem:
            child_tag = child.tag.split('}')[-1].lower() if '}' in child.tag else child.tag.lower()
            if child_tag == 'title' and child.text:
                item['title'] = child.text.strip()
            elif child_tag == 'item':
                item['children'].append(self._parse_scorm_item(child))
        return item

    def _parse_scorm_resources(self, root: ET.Element, version: str) -> list:
        """Parse resources with identifier, href, type."""
        resources = []
        for elem in root.iter():
            tag = elem.tag.split('}')[-1].lower() if '}' in elem.tag else elem.tag.lower()
            if tag == 'resource':
                res = {
                    'identifier': elem.get('identifier', ''),
                    'type': elem.get('type', ''),
                    'href': elem.get('href', ''),
                    'scormtype': elem.get('{http://www.adlnet.org/xsd/adlcp_rootv1p2}scormtype',
                                          elem.get('scormType', elem.get('scormtype', ''))),
                    'files': [],
                }
                for child in elem:
                    child_tag = child.tag.split('}')[-1].lower() if '}' in child.tag else child.tag.lower()
                    if child_tag == 'file':
                        res['files'].append(child.get('href', ''))
                resources.append(res)
        return resources

    def _determine_launch_file(self, organizations: list, resources: list, file_list: list) -> Optional[str]:
        """
        Determine the launch file by:
        1. First item's identifierref → matching resource href
        2. First resource with type=webcontent and href
        3. Fallback to index.html in archive
        """
        # Build resource lookup
        res_map = {r['identifier']: r for r in resources}

        # Method 1: first item's identifierref
        for org in organizations:
            for item in org.get('items', []):
                ref = item.get('identifierref')
                if ref and ref in res_map:
                    href = res_map[ref].get('href')
                    if href:
                        return href
                # Check children
                for child in item.get('children', []):
                    ref = child.get('identifierref')
                    if ref and ref in res_map:
                        href = res_map[ref].get('href')
                        if href:
                            return href

        # Method 2: first resource with href
        for res in resources:
            if res.get('href'):
                return res['href']

        # Method 3: fallback to index.html
        for name in file_list:
            if name.lower().endswith('index.html'):
                return name

        return None

    async def _process_h5p(
        self,
        item: ContentBankItem,
        file_content: Optional[bytes] = None
    ):
        """
        Process H5P package.

        Steps:
         1. Validate ZIP and read h5p.json
         2. Extract all files to /storage/scorm/{content_id}/
         3. Generate index.html wrapper that renders H5P content
        """
        if not file_content:
            file_content = storage_service.download_file(item.storage_key)
            if not file_content:
                raise ValueError("H5P package not found in storage")

        try:
            zf = zipfile.ZipFile(io.BytesIO(file_content))
        except zipfile.BadZipFile:
            raise ValueError("Invalid H5P package (not a valid ZIP file)")

        with zf:
            file_list = zf.namelist()
            if not file_list:
                raise ValueError("Empty H5P archive")

            # H5P has h5p.json in root
            if 'h5p.json' not in file_list:
                raise ValueError("h5p.json not found in H5P package")

            h5p_json = json.loads(zf.read('h5p.json'))
            available_libraries, missing_libraries = self._get_h5p_library_inventory(file_list, h5p_json)

            item.package_version = h5p_json.get('version', '1.0')
            item.manifest_data = json.dumps({
                'mainLibrary': h5p_json.get('mainLibrary'),
                'title': h5p_json.get('title'),
                'language': h5p_json.get('language', 'en'),
                'preloadedDependencies': h5p_json.get('preloadedDependencies', []),
                'availableLibraries': available_libraries,
                'missingLibraries': missing_libraries,
            })

            # Extract to /storage/scorm/{content_id}/
            extract_dir = self._get_scorm_extract_dir(item.id)
            extract_dir.mkdir(parents=True, exist_ok=True)

            extracted_count = 0
            for name in file_list:
                if name.endswith('/'):
                    continue

                # Security: block server-side scripts
                _, ext = os.path.splitext(name.lower())
                if ext in self.BLOCKED_EXTENSIONS:
                    continue

                # Zip Slip protection
                if name.startswith('/') or '..' in name:
                    continue

                target_path = os.path.normpath(os.path.join(str(extract_dir), name))
                if not target_path.startswith(os.path.normpath(str(extract_dir))):
                    continue

                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                with open(target_path, 'wb') as f:
                    f.write(zf.read(name))
                extracted_count += 1

            # Always generate/overwrite the H5P player wrapper
            index_path = os.path.join(str(extract_dir), 'index.html')
            h5p_title = h5p_json.get('title', 'H5P Content')
            main_library = h5p_json.get('mainLibrary', '')

            content_json_path = os.path.join(str(extract_dir), 'content', 'content.json')
            has_content_json = os.path.exists(content_json_path)

            wrapper_html = self._generate_h5p_wrapper(
                item.id,
                h5p_title,
                main_library,
                has_content_json,
                h5p_json.get('preloadedDependencies', []),
                missing_libraries,
            )
            with open(index_path, 'w', encoding='utf-8') as f:
                f.write(wrapper_html)

            item.entry_point = "index.html"

            logger.info(f"H5P package processed: {extracted_count} files extracted to {extract_dir}")

    def _generate_h5p_wrapper(
        self,
        content_id: int,
        title: str,
        main_library: str,
        has_content_json: bool,
        preloaded_dependencies: Optional[List[dict]] = None,
        missing_libraries: Optional[List[str]] = None,
    ) -> str:
        """Generate an H5P wrapper and prefer the official runtime whenever assets are available."""
        extract_dir = self._get_existing_scorm_extract_dir(content_id) or self._get_scorm_extract_dir(content_id)
        content_json_path = extract_dir / 'content' / 'content.json'
        content_json: Optional[dict] = None
        if content_json_path.exists():
            try:
                with open(content_json_path, 'r', encoding='utf-8') as f:
                    content_json = json.load(f)
            except Exception as exc:
                logger.warning(f"Failed to load H5P content.json for content {content_id}: {exc}")

        if has_content_json and content_json is not None:
            official_styles, official_scripts, unresolved_libraries, main_library_id = self._collect_h5p_runtime_assets(
                content_id,
                extract_dir,
                {
                    'mainLibrary': main_library,
                    'preloadedDependencies': preloaded_dependencies or [],
                },
                content_json,
            )
            if not unresolved_libraries and main_library_id:
                core_styles, core_scripts = self._get_h5p_core_file_urls()
                integration = self._build_h5p_integration(
                    content_id,
                    title,
                    main_library_id,
                    content_json,
                    official_styles,
                    official_scripts,
                )
                return self._generate_h5p_official_wrapper(
                    content_id,
                    title,
                    integration,
                    core_styles + official_styles,
                    core_scripts + official_scripts,
                )

            missing_libraries = list(dict.fromkeys((missing_libraries or []) + unresolved_libraries))

        return self._generate_h5p_fallback_wrapper(
            title,
            main_library,
            has_content_json,
            preloaded_dependencies,
            missing_libraries,
        )

    def _generate_h5p_fallback_wrapper(
        self,
        title: str,
        main_library: str,
        has_content_json: bool,
        preloaded_dependencies: Optional[List[dict]] = None,
        missing_libraries: Optional[List[str]] = None,
    ) -> str:
        """Generate an HTML wrapper page that renders H5P content."""
        # Escape title for safe HTML embedding
        safe_title = title.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
        missing_libraries = missing_libraries or []
        runtime_meta_json = json.dumps({
            'mainLibrary': main_library,
            'hasContentJson': has_content_json,
            'preloadedDependencies': preloaded_dependencies or [],
            'missingLibraries': missing_libraries,
        }, ensure_ascii=False)
        compat_notice = ""
        if missing_libraries:
            safe_missing = ', '.join(
                name.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
                for name in missing_libraries
            )
            compat_notice = (
                '<div class="h5p-notice">'
                f'В пакете отсутствуют H5P-библиотеки: {safe_missing}. '
                'Используется режим совместимости вместо official H5P runtime.'
                '</div>'
            )
        return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{safe_title}</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #f8fafc; color: #1e293b; line-height: 1.6; }}
.h5p-wrap {{ max-width: 800px; margin: 0 auto; padding: 24px 16px; }}
.h5p-title {{ font-size: 22px; font-weight: 700; margin-bottom: 20px; color: #0f172a; }}
.h5p-notice {{ margin: -4px 0 20px; padding: 12px 14px; border-radius: 10px; border: 1px solid #fde68a; background: #fffbeb; color: #92400e; font-size: 13px; }}
.h5p-content img, .h5p-content video, .h5p-content audio {{ max-width: 100%; height: auto; border-radius: 8px; }}

/* Accordion */
.accordion-item {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; margin-bottom: 8px; overflow: hidden; }}
.accordion-header {{ padding: 14px 18px; cursor: pointer; font-weight: 600; font-size: 15px; display: flex; align-items: center; justify-content: space-between; transition: background .15s; }}
.accordion-header:hover {{ background: #f1f5f9; }}
.accordion-header::after {{ content: '\\25BC'; font-size: 11px; color: #94a3b8; transition: transform .2s; }}
.accordion-item.open .accordion-header::after {{ transform: rotate(-180deg); }}
.accordion-body {{ padding: 0 18px 16px; display: none; font-size: 14px; color: #475569; }}
.accordion-item.open .accordion-body {{ display: block; }}

/* Panels (generic) */
.panel-card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 18px; margin-bottom: 10px; }}
.panel-card h3 {{ font-size: 15px; font-weight: 600; margin-bottom: 8px; color: #0f172a; }}
.panel-card p {{ font-size: 14px; color: #475569; }}

/* Questions / Quiz */
.question-block {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 18px; margin-bottom: 12px; }}
.question-block .q-text {{ font-weight: 600; margin-bottom: 10px; }}
.option-btn {{ display: block; width: 100%; text-align: left; padding: 10px 14px; margin: 4px 0; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; cursor: pointer; font-size: 14px; transition: all .15s; }}
.option-btn:hover {{ background: #f1f5f9; border-color: #94a3b8; }}
.option-btn.selected {{ background: #eff6ff; border-color: #3b82f6; color: #1d4ed8; }}
.option-btn.correct {{ background: #f0fdf4; border-color: #22c55e; color: #15803d; }}
.option-btn.wrong {{ background: #fef2f2; border-color: #ef4444; color: #b91c1c; }}
.option-btn.answered {{ pointer-events: none; opacity: 0.7; }}

/* Dialog / Flip cards */
.cards-grid {{ display: flex; flex-wrap: wrap; gap: 12px; }}
.flip-card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px; min-width: 220px; flex: 1 1 280px; cursor: pointer; transition: transform .2s, box-shadow .2s; position: relative; min-height: 100px; }}
.flip-card:hover {{ transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0,0,0,.08); }}
.flip-card .fc-front {{ font-weight: 600; font-size: 15px; }}
.flip-card .fc-back {{ display: none; font-size: 14px; color: #475569; }}
.flip-card.flipped .fc-front {{ display: none; }}
.flip-card.flipped .fc-back {{ display: block; }}
.flip-card .fc-hint {{ position: absolute; bottom: 8px; right: 12px; font-size: 11px; color: #94a3b8; }}

/* Drag text / Mark the words - interactive input */
.dt-field {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 18px; margin-bottom: 12px; line-height: 2.2; font-size: 15px; }}
.dt-input {{ display: inline-block; border: none; border-bottom: 2px dashed #3b82f6; min-width: 80px; padding: 2px 6px; font-size: 14px; font-family: inherit; background: transparent; color: #1e293b; outline: none; transition: all .2s; }}
.dt-input:focus {{ border-bottom-style: solid; background: #eff6ff; border-radius: 4px 4px 0 0; }}
.dt-input.correct {{ border-bottom-color: #22c55e; background: #f0fdf4; color: #15803d; }}
.dt-input.wrong {{ border-bottom-color: #ef4444; background: #fef2f2; color: #b91c1c; }}
.dt-check-btn {{ display: inline-block; margin-top: 12px; padding: 8px 20px; border: none; border-radius: 8px; background: #3b82f6; color: #fff; font-size: 14px; cursor: pointer; transition: background .15s; }}
.dt-check-btn:hover {{ background: #2563eb; }}
.dt-check-btn:disabled {{ background: #94a3b8; cursor: not-allowed; }}

/* Hotspots */
.hs-wrap {{ position: relative; display: inline-block; max-width: 100%; }}
.hs-wrap > img {{ max-width: 100%; border-radius: 10px; display: block; }}
.hs-dot {{ position: absolute; width: 28px; height: 28px; background: #3b82f6; border: 3px solid #fff; border-radius: 50%; transform: translate(-50%,-50%); cursor: pointer; box-shadow: 0 2px 8px rgba(0,0,0,.2); transition: transform .15s; z-index: 2; }}
.hs-dot:hover {{ transform: translate(-50%,-50%) scale(1.2); }}
.hs-popup {{ display: none; position: absolute; left: 50%; bottom: 110%; transform: translateX(-50%); background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; min-width: 180px; max-width: 260px; box-shadow: 0 4px 12px rgba(0,0,0,.12); z-index: 10; font-size: 13px; }}
.hs-popup.show {{ display: block; }}

/* Timeline */
.tl-item {{ position: relative; padding-left: 32px; margin-bottom: 20px; border-left: 2px solid #e2e8f0; }}
.tl-item::before {{ content: ''; position: absolute; left: -6px; top: 4px; width: 10px; height: 10px; background: #3b82f6; border-radius: 50%; }}
.tl-item h4 {{ font-size: 14px; font-weight: 600; margin-bottom: 2px; }}
.tl-item .tl-date {{ font-size: 12px; color: #94a3b8; margin-bottom: 4px; }}

/* Slider */
.slider-wrap {{ position: relative; }}
.slider-wrap img {{ width: 100%; border-radius: 10px; display: block; }}
.slider-nav {{ display: flex; justify-content: center; gap: 8px; margin-top: 10px; }}
.slider-nav button {{ padding: 6px 16px; border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; cursor: pointer; font-size: 13px; }}
.slider-nav button:hover {{ background: #f1f5f9; }}

/* Sort items */
.sort-item {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 16px; margin-bottom: 6px; font-size: 14px; cursor: grab; user-select: none; transition: all .15s; }}
.sort-item:active {{ cursor: grabbing; }}
.sort-item.dragging {{ opacity: 0.5; border-style: dashed; }}
.sort-item.drag-over {{ border-color: #3b82f6; background: #eff6ff; }}

/* Essay */
.essay-ta {{ width: 100%; min-height: 120px; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; font-size: 14px; font-family: inherit; resize: vertical; margin-top: 8px; }}

/* Column element spacing */
.col-el {{ margin-bottom: 12px; }}

/* Slide pagination */
.slide-tabs {{ display: flex; gap: 4px; margin-bottom: 16px; flex-wrap: wrap; }}
.slide-tab {{ padding: 6px 14px; border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; cursor: pointer; font-size: 13px; }}
.slide-tab.active {{ background: #1e293b; color: #fff; border-color: #1e293b; }}

/* Score bar */
.score-bar {{ background: #f1f5f9; border-radius: 10px; padding: 16px 20px; margin-top: 20px; display: none; }}
.score-bar.visible {{ display: flex; align-items: center; gap: 16px; }}
.score-bar .score-label {{ font-size: 14px; font-weight: 600; color: #475569; }}
.score-bar .score-value {{ font-size: 24px; font-weight: 700; }}
.score-bar .score-value.good {{ color: #16a34a; }}
.score-bar .score-value.ok {{ color: #d97706; }}
.score-bar .score-value.bad {{ color: #dc2626; }}
.score-fill {{ flex: 1; height: 8px; background: #e2e8f0; border-radius: 4px; overflow: hidden; }}
.score-fill-inner {{ height: 100%; border-radius: 4px; transition: width .6s ease-out; }}

.audio-recorder {{ display: flex; flex-direction: column; gap: 14px; }}
.audio-recorder-status {{ padding: 12px 14px; border-radius: 10px; background: #eff6ff; color: #1d4ed8; font-size: 14px; }}
.audio-recorder-actions {{ display: flex; flex-wrap: wrap; gap: 10px; }}
.audio-recorder-actions button,
.audio-recorder-actions a {{
  display: inline-flex; align-items: center; justify-content: center; min-height: 42px; padding: 0 16px;
  border: none; border-radius: 8px; background: #2563eb; color: #fff; text-decoration: none; font-size: 14px; cursor: pointer;
}}
.audio-recorder-actions button:hover,
.audio-recorder-actions a:hover {{ background: #1d4ed8; }}
.audio-recorder-actions .secondary-btn {{ background: #e2e8f0; color: #0f172a; }}
.audio-recorder-actions .secondary-btn:hover {{ background: #cbd5e1; }}
.audio-recorder-actions button[disabled] {{ opacity: 0.6; cursor: not-allowed; }}

.complete-msg {{ text-align: center; padding: 32px; color: #64748b; }}
</style>
</head>
<body>
<div class="h5p-wrap">
  <div class="h5p-title">{safe_title}</div>
  {compat_notice}
  <div class="h5p-content" id="h5p-render"></div>
  <div class="score-bar" id="score-bar">
    <div>
      <div class="score-label">Результат</div>
      <div class="score-value" id="score-value">0%</div>
    </div>
    <div class="score-fill"><div class="score-fill-inner" id="score-fill" style="width:0;background:#3b82f6"></div></div>
  </div>
</div>
<script>
(function() {{
  function getParentApi() {{
    try {{
      if (window.parent && window.parent !== window && 'API' in window.parent) {{
        return window.parent.API || null;
      }}
    }} catch (e) {{
      return null;
    }}
    return null;
  }}

  var API = getParentApi();
  if (API && typeof API.LMSInitialize === 'function') API.LMSInitialize('');

  var container = document.getElementById('h5p-render');
  var H5P_META = {runtime_meta_json};

  /* ===== Interaction tracker ===== */
  var tracker = {{
    interactions: [],
    totalQuestions: 0,
    answeredQuestions: 0,
    correctAnswers: 0,
    totalElements: 0,
    viewedElements: 0,
    hasInteractiveContent: false,
    contentRendered: false,

    addInteraction: function(id, type, response, correct, weight) {{
      this.interactions.push({{
        id: id, type: type, response: response,
        correct: correct, weight: weight || 1
      }});
      this.answeredQuestions++;
      if (correct) this.correctAnswers++;
      this.reportProgress();
    }},

    trackView: function() {{
      this.viewedElements++;
      this.reportProgress();
    }},

    reportProgress: function() {{
      if (!API || typeof API.LMSSetValue !== 'function') return;

      /* Report interactions */
      for (var i = 0; i < this.interactions.length; i++) {{
        var inter = this.interactions[i];
        var prefix = 'cmi.interactions.' + i;
        API.LMSSetValue(prefix + '.id', inter.id);
        API.LMSSetValue(prefix + '.type', inter.type);
        API.LMSSetValue(prefix + '.student_response', inter.response);
        API.LMSSetValue(prefix + '.result', inter.correct ? 'correct' : 'wrong');
        API.LMSSetValue(prefix + '.weighting', String(inter.weight));
      }}

      /* Calculate and report score */
      if (this.totalQuestions > 0) {{
        var score = Math.round((this.correctAnswers / this.totalQuestions) * 100);
        API.LMSSetValue('cmi.core.score.raw', String(score));
        API.LMSSetValue('cmi.core.score.min', '0');
        API.LMSSetValue('cmi.core.score.max', '100');
        this.showScore(score);
      }}

      /* Set status based on interaction */
      API.LMSSetValue('cmi.core.lesson_status', 'incomplete');

      /* Check completion: all questions answered OR enough content viewed */
      var done = false;
      if (this.hasInteractiveContent) {{
        done = this.totalQuestions > 0 && this.answeredQuestions >= this.totalQuestions;
      }} else {{
        done = this.contentRendered;
      }}

      if (done) {{
        var status = 'completed';
        if (this.totalQuestions > 0) {{
          var pct = (this.correctAnswers / this.totalQuestions) * 100;
          status = pct >= 50 ? 'passed' : 'failed';
        }}
        API.LMSSetValue('cmi.core.lesson_status', status);
      }}

      API.LMSCommit('');
    }},

    showScore: function(score) {{
      var bar = document.getElementById('score-bar');
      var val = document.getElementById('score-value');
      var fill = document.getElementById('score-fill');
      if (!bar || !val || !fill) return;
      bar.classList.add('visible');
      val.textContent = score + '%';
      val.className = 'score-value ' + (score >= 70 ? 'good' : score >= 40 ? 'ok' : 'bad');
      fill.style.width = score + '%';
      fill.style.background = score >= 70 ? '#16a34a' : score >= 40 ? '#d97706' : '#dc2626';
    }},

    markContentReady: function() {{
      this.contentRendered = true;
      /* For non-interactive content, mark as completed after user has had time to view */
      if (!this.hasInteractiveContent) {{
        var self = this;
        setTimeout(function() {{
          if (API && typeof API.LMSSetValue === 'function') {{
            API.LMSSetValue('cmi.core.lesson_status', 'completed');
            API.LMSCommit('');
          }}
        }}, 15000);
      }}
    }}
  }};

  fetch('content/content.json')
    .then(function(r) {{ return r.json(); }})
    .then(function(c) {{ renderRoot(c); }})
    .catch(function() {{
      container.innerHTML = '<div class="complete-msg">Содержимое модуля загружено.</div>';
      tracker.markContentReady();
    }});

  /* ===== entry point ===== */
  function renderRoot(c) {{
    renderEl(c, container);
    if (!container.innerHTML.trim()) {{
      container.innerHTML = '<div class="complete-msg">Модуль загружен.</div>';
    }}
    tracker.markContentReady();
  }}

  /* ===== universal element renderer ===== */
  function renderEl(c, parent) {{
    if (!c || typeof c !== 'object') return;

    /* --- optional top-level media (render alongside, don't return) --- */
    if (c.media && c.media.type && c.media.type.params) {{
      renderMediaObj(c.media.type.params, parent);
    }}

    /* --- AudioRecorder --- */
    if (isAudioRecorderConfig(c)) {{
      renderAudioRecorder(c, parent);
      return;
    }}

    /* --- Column (content array) --- */
    if (c.content && Array.isArray(c.content)) {{
      c.content.forEach(function(item) {{
        var w = document.createElement('div');
        w.className = 'col-el';
        var p = (item.content && item.content.params) || item.params || item;
        renderEl(p, w);
        if (w.innerHTML.trim()) parent.appendChild(w);
      }});
      return;
    }}

    /* --- Accordion / Panels --- */
    if (c.panels && Array.isArray(c.panels)) {{
      c.panels.forEach(function(p, i) {{
        var item = document.createElement('div');
        item.className = 'accordion-item' + (i === 0 ? ' open' : '');
        var hdr = document.createElement('div');
        hdr.className = 'accordion-header';
        hdr.textContent = p.title || p.header || '';
        hdr.onclick = function() {{ item.classList.toggle('open'); tracker.trackView(); }};
        var body = document.createElement('div');
        body.className = 'accordion-body';
        var bt = (p.content && p.content.params && p.content.params.text) || (p.content && p.content.text) || '';
        if (bt) {{
          body.innerHTML = bt;
        }} else if (p.content && p.content.params) {{
          renderEl(p.content.params, body);
        }}
        item.appendChild(hdr);
        item.appendChild(body);
        parent.appendChild(item);
      }});
      return;
    }}

    /* --- Course Presentation --- */
    if (c.presentation && c.presentation.slides) {{
      renderSlides(c.presentation.slides, parent);
      return;
    }}

    /* --- Direct slides --- */
    if (c.slides && Array.isArray(c.slides)) {{
      renderSlides(c.slides, parent);
      return;
    }}

    /* --- Interactive Video --- */
    if (c.interactiveVideo) {{
      var iv = c.interactiveVideo;
      var vd = iv.video;
      if (vd && vd.files && vd.files.length) {{
        var src = vd.files[0].path;
        if (src && src.indexOf('http') !== 0) src = 'content/' + src;
        var videoWrap = document.createElement('div');
        var videoEl = document.createElement('video');
        videoEl.controls = true;
        videoEl.style.cssText = 'width:100%;border-radius:10px;margin-bottom:12px';
        videoEl.innerHTML = '<source src="' + esc(src) + '">';
        videoWrap.appendChild(videoEl);
        parent.appendChild(videoWrap);

        /* Overlay interactions at time markers */
        if (iv.assets && iv.assets.interactions && iv.assets.interactions.length) {{
          var interWrap = document.createElement('div');
          interWrap.id = 'iv-interactions';
          var interShown = {{}};
          iv.assets.interactions.forEach(function(inter, idx) {{
            if (!inter.action || !inter.action.params) return;
            var panel = document.createElement('div');
            panel.className = 'panel-card col-el';
            panel.style.display = 'none';
            panel.dataset.ivIdx = idx;
            var ts = inter.duration ? inter.duration.from : 0;
            var label = '\\u26A1 ';
            if (inter.action.library) {{
              var lib = inter.action.library.split(' ')[0].split('.').pop();
              label += lib + ' ';
            }}
            if (ts > 0) label += '(' + Math.floor(ts / 60) + ':' + String(Math.floor(ts % 60)).padStart(2, '0') + ')';
            var hdr = document.createElement('div');
            hdr.style.cssText = 'font-size:12px;color:#3b82f6;font-weight:600;margin-bottom:8px';
            hdr.textContent = label;
            panel.appendChild(hdr);
            renderEl(inter.action.params, panel);
            interWrap.appendChild(panel);
          }});
          parent.appendChild(interWrap);

          /* Show interactions as video plays */
          videoEl.addEventListener('timeupdate', function() {{
            var t = videoEl.currentTime;
            iv.assets.interactions.forEach(function(inter, idx) {{
              var from = inter.duration ? inter.duration.from : 0;
              var to = inter.duration ? inter.duration.to : from + 10;
              var panel = interWrap.querySelector('[data-iv-idx="' + idx + '"]');
              if (!panel) return;
              if (t >= from && t <= to) {{
                panel.style.display = 'block';
                if (!interShown[idx]) {{ interShown[idx] = true; tracker.trackView(); }}
              }}
            }});
          }});

          /* Show all interactions button */
          var showAll = document.createElement('button');
          showAll.className = 'dt-check-btn';
          showAll.textContent = 'Показать все элементы';
          showAll.style.marginTop = '8px';
          showAll.onclick = function() {{
            interWrap.querySelectorAll('.panel-card').forEach(function(p) {{ p.style.display = 'block'; }});
            showAll.style.display = 'none';
          }};
          parent.appendChild(showAll);
        }}
      }}
      return;
    }}

    /* --- QuestionSet --- */
    if (c.questions && Array.isArray(c.questions) && c.questions.length) {{
      tracker.hasInteractiveContent = true;
      if (c.questions[0] && (c.questions[0].params || c.questions[0].library)) {{
        if (c.introPage && c.introPage.introduction) {{
          var intro = document.createElement('div');
          intro.className = 'panel-card';
          intro.innerHTML = c.introPage.introduction;
          parent.appendChild(intro);
        }}
        c.questions.forEach(function(q) {{
          var w = document.createElement('div');
          w.className = 'col-el';
          renderEl(q.params || q, w);
          if (w.innerHTML.trim()) parent.appendChild(w);
        }});
      }} else {{
        renderQuiz(c.questions, parent);
      }}
      return;
    }}

    /* --- SingleChoiceSet --- */
    if (c.choices && Array.isArray(c.choices)) {{
      tracker.hasInteractiveContent = true;
      tracker.totalQuestions += c.choices.length;
      c.choices.forEach(function(ch, ci) {{
        var block = document.createElement('div');
        block.className = 'question-block';
        if (ch.question) {{
          var qt = document.createElement('div');
          qt.className = 'q-text';
          qt.innerHTML = ch.question;
          block.appendChild(qt);
        }}
        var answers = ch.answers || [];
        var answered = false;
        answers.forEach(function(a, ai) {{
          var btn = document.createElement('button');
          btn.className = 'option-btn';
          btn.innerHTML = typeof a === 'string' ? a : (a.text || String(a));
          btn._ok = (ai === 0);
          btn.onclick = function() {{
            if (answered) return;
            answered = true;
            block.querySelectorAll('.option-btn').forEach(function(b) {{
              b.classList.add('answered');
              if (b._ok) b.classList.add('correct');
            }});
            btn.classList.add(btn._ok ? 'correct' : 'wrong');
            tracker.addInteraction('sc_' + ci, 'choice', String(ai), btn._ok, 1);
          }};
          block.appendChild(btn);
        }});
        parent.appendChild(block);
      }});
      return;
    }}

    /* --- TrueFalse (H5P.TrueFalse) --- */
    if (c.question && typeof c.question === 'string' && (c.correct === 'true' || c.correct === 'false' || c.correct === true || c.correct === false)) {{
      tracker.hasInteractiveContent = true;
      tracker.totalQuestions++;
      var block = document.createElement('div');
      block.className = 'question-block';
      var qt = document.createElement('div');
      qt.className = 'q-text';
      qt.innerHTML = c.question;
      block.appendChild(qt);
      var l10n = c.l10n || {{}};
      var trueLabel = l10n.trueText || 'True';
      var falseLabel = l10n.falseText || 'False';
      var correctVal = c.correct === true || c.correct === 'true';
      var answered = false;
      var opts = [
        {{ label: trueLabel, val: true }},
        {{ label: falseLabel, val: false }}
      ];
      opts.forEach(function(opt) {{
        var btn = document.createElement('button');
        btn.className = 'option-btn';
        btn.textContent = opt.label;
        btn._ok = (opt.val === correctVal);
        btn.onclick = function() {{
          if (answered) return;
          answered = true;
          block.querySelectorAll('.option-btn').forEach(function(b) {{
            b.classList.add('answered');
            if (b._ok) b.classList.add('correct');
          }});
          btn.classList.add(btn._ok ? 'correct' : 'wrong');
          tracker.addInteraction('tf_0', 'true-false', String(opt.val), btn._ok, 1);
        }};
        block.appendChild(btn);
      }});
      parent.appendChild(block);
      return;
    }}

    /* --- Single question with answers (MultiChoice) --- */
    if (c.answers && Array.isArray(c.answers)) {{
      tracker.hasInteractiveContent = true;
      renderQuiz([c], parent);
      return;
    }}

    /* --- Fill in the blanks (string questions) --- */
    if (c.questions && typeof c.questions === 'string') {{
      tracker.hasInteractiveContent = true;
      if (c.taskDescription) {{
        var td = document.createElement('div');
        td.className = 'panel-card';
        td.innerHTML = c.taskDescription;
        parent.appendChild(td);
      }}
      renderFillBlanks(c.questions, parent, 'fib');
      return;
    }}

    /* --- DragText / MarkTheWords --- */
    if (c.textField && typeof c.textField === 'string') {{
      tracker.hasInteractiveContent = true;
      if (c.taskDescription) {{
        var td = document.createElement('div');
        td.className = 'panel-card';
        td.innerHTML = c.taskDescription;
        parent.appendChild(td);
      }}
      renderFillBlanks(c.textField, parent, 'dt');
      return;
    }}

    /* --- DialogCards --- */
    if (c.dialogs && Array.isArray(c.dialogs)) {{
      if (c.description) {{
        var desc = document.createElement('div');
        desc.className = 'panel-card';
        desc.innerHTML = c.description;
        parent.appendChild(desc);
      }}
      var grid = document.createElement('div');
      grid.className = 'cards-grid';
      c.dialogs.forEach(function(dl, di) {{
        var card = document.createElement('div');
        card.className = 'flip-card';
        var front = document.createElement('div');
        front.className = 'fc-front';
        if (dl.image && dl.image.path) {{
          front.innerHTML = '<img src="content/' + esc(dl.image.path) + '" style="max-width:100%;border-radius:8px;margin-bottom:8px">';
        }}
        front.innerHTML += dl.text || '';
        var back = document.createElement('div');
        back.className = 'fc-back';
        back.innerHTML = dl.answer || '';
        var hint = document.createElement('div');
        hint.className = 'fc-hint';
        hint.textContent = '\u21bb нажмите';
        card.appendChild(front);
        card.appendChild(back);
        card.appendChild(hint);
        card.onclick = function() {{ card.classList.toggle('flipped'); tracker.trackView(); }};
        grid.appendChild(card);
      }});
      parent.appendChild(grid);
      return;
    }}

    /* --- Flashcards (cards with answer) --- */
    if (c.cards && Array.isArray(c.cards) && c.cards.length && c.cards[0].answer !== undefined) {{
      var grid = document.createElement('div');
      grid.className = 'cards-grid';
      c.cards.forEach(function(cd) {{
        var card = document.createElement('div');
        card.className = 'flip-card';
        var front = document.createElement('div');
        front.className = 'fc-front';
        if (cd.image && cd.image.path) {{
          front.innerHTML = '<img src="content/' + esc(cd.image.path) + '" style="max-width:100%;border-radius:8px;margin-bottom:8px">';
        }}
        front.innerHTML += cd.text || cd.question || '';
        var back = document.createElement('div');
        back.className = 'fc-back';
        back.textContent = cd.answer || '';
        var hint = document.createElement('div');
        hint.className = 'fc-hint';
        hint.textContent = '\u21bb нажмите';
        card.appendChild(front);
        card.appendChild(back);
        card.appendChild(hint);
        card.onclick = function() {{ card.classList.toggle('flipped'); tracker.trackView(); }};
        grid.appendChild(card);
      }});
      parent.appendChild(grid);
      return;
    }}

    /* --- Memory Game (cards with image, no answer) --- */
    if (c.cards && Array.isArray(c.cards) && c.cards.length && c.cards[0].image) {{
      var grid = document.createElement('div');
      grid.className = 'cards-grid';
      c.cards.forEach(function(cd) {{
        var card = document.createElement('div');
        card.className = 'flip-card';
        card.style.textAlign = 'center';
        if (cd.image && cd.image.path) {{
          card.innerHTML = '<img src="content/' + esc(cd.image.path) + '" style="max-width:100%;border-radius:8px">';
        }}
        if (cd.imageAlt) card.innerHTML += '<div style="font-size:13px;color:#64748b;margin-top:4px">' + cd.imageAlt + '</div>';
        var ds = cd.description || (cd.match && cd.match.description);
        if (ds) card.innerHTML += '<div style="font-size:13px;margin-top:4px">' + ds + '</div>';
        grid.appendChild(card);
      }});
      parent.appendChild(grid);
      return;
    }}

    /* --- ImageHotspots --- */
    if (c.hotspots && Array.isArray(c.hotspots) && c.image) {{
      var imgPath = c.image.path ? 'content/' + c.image.path : '';
      if (imgPath) {{
        var wrap = document.createElement('div');
        wrap.className = 'hs-wrap';
        wrap.innerHTML = '<img src="' + esc(imgPath) + '">';
        c.hotspots.forEach(function(hs) {{
          var dot = document.createElement('div');
          dot.className = 'hs-dot';
          var px = hs.position ? hs.position.x : 50;
          var py = hs.position ? hs.position.y : 50;
          dot.style.left = px + '%';
          dot.style.top = py + '%';
          var popup = document.createElement('div');
          popup.className = 'hs-popup';
          var ph = hs.header ? '<strong>' + hs.header + '</strong><br>' : '';
          var pc = '';
          if (hs.content && Array.isArray(hs.content)) {{
            hs.content.forEach(function(hc) {{
              if (hc.params && hc.params.text) pc += hc.params.text;
            }});
          }} else if (typeof hs.content === 'string') {{
            pc = hs.content;
          }}
          popup.innerHTML = ph + pc;
          dot.onclick = function(e) {{ e.stopPropagation(); popup.classList.toggle('show'); tracker.trackView(); }};
          dot.appendChild(popup);
          wrap.appendChild(dot);
        }});
        wrap.onclick = function() {{ wrap.querySelectorAll('.hs-popup.show').forEach(function(p) {{ p.classList.remove('show'); }}); }};
        parent.appendChild(wrap);
      }}
      return;
    }}

    /* --- Standalone Image --- */
    if (c.file && c.file.path && !c.answers && !c.choices) {{
      var d = document.createElement('div');
      d.innerHTML = '<img src="content/' + esc(c.file.path) + '" style="max-width:100%;border-radius:10px">';
      if (c.alt) d.innerHTML += '<p style="font-size:13px;color:#64748b;margin-top:4px">' + c.alt + '</p>';
      parent.appendChild(d);
      return;
    }}

    /* --- Standalone Video (sources array) --- */
    if (c.sources && Array.isArray(c.sources) && c.sources.length) {{
      var f = c.sources[0];
      var src = (f.path && f.path.indexOf('http') === 0) ? f.path : 'content/' + (f.path || '');
      parent.innerHTML += '<video controls style="width:100%;border-radius:10px"><source src="' + esc(src) + '" type="' + (f.mime || 'video/mp4') + '"></video>';
      return;
    }}

    /* --- Standalone Audio (files array) --- */
    if (c.files && Array.isArray(c.files) && c.files.length && c.files[0].mime && c.files[0].mime.indexOf('audio') !== -1) {{
      var f = c.files[0];
      var src = (f.path && f.path.indexOf('http') === 0) ? f.path : 'content/' + (f.path || '');
      parent.innerHTML += '<audio controls style="width:100%"><source src="' + esc(src) + '" type="' + f.mime + '"></audio>';
      return;
    }}

    /* --- Summary --- */
    if (c.summaries && Array.isArray(c.summaries)) {{
      tracker.hasInteractiveContent = true;
      if (c.intro) {{
        var intr = document.createElement('div');
        intr.className = 'panel-card';
        intr.innerHTML = c.intro;
        parent.appendChild(intr);
      }}
      var sumTotal = 0;
      c.summaries.forEach(function(grp) {{ var items = grp.summary || grp; if (Array.isArray(items)) sumTotal++; }});
      tracker.totalQuestions += sumTotal;
      c.summaries.forEach(function(grp, gi) {{
        var items = grp.summary || grp;
        if (!Array.isArray(items)) return;
        var block = document.createElement('div');
        block.className = 'question-block';
        var answered = false;
        items.forEach(function(opt, i) {{
          var btn = document.createElement('button');
          btn.className = 'option-btn';
          btn.innerHTML = typeof opt === 'string' ? opt : (opt.text || String(opt));
          btn._ok = (i === 0);
          btn.onclick = function() {{
            if (answered) return;
            answered = true;
            block.querySelectorAll('.option-btn').forEach(function(b) {{
              b.classList.add('answered');
              if (b._ok) b.classList.add('correct');
            }});
            btn.classList.add(btn._ok ? 'correct' : 'wrong');
            tracker.addInteraction('sum_' + gi, 'choice', String(i), btn._ok, 1);
          }};
          block.appendChild(btn);
        }});
        parent.appendChild(block);
      }});
      return;
    }}

    /* --- Timeline --- */
    if (c.timeline && (c.timeline.era || c.timeline.date || c.timeline.events)) {{
      var events = c.timeline.era || c.timeline.events || c.timeline.date || [];
      if (!Array.isArray(events)) events = [events];
      events.forEach(function(ev) {{
        var item = document.createElement('div');
        item.className = 'tl-item';
        if (ev.startDate || ev.date) {{
          var dt = ev.startDate || ev.date || '';
          if (typeof dt === 'object') dt = [dt.year, dt.month, dt.day].filter(Boolean).join('-');
          item.innerHTML += '<div class="tl-date">' + dt + '</div>';
        }}
        if (ev.headline || (ev.text && ev.text.headline)) {{
          item.innerHTML += '<h4>' + (ev.headline || ev.text.headline) + '</h4>';
        }}
        if (ev.text && ev.text.text) {{
          item.innerHTML += '<div style="font-size:14px;color:#475569">' + ev.text.text + '</div>';
        }}
        parent.appendChild(item);
      }});
      return;
    }}

    /* --- ImageSlider / Agamotto --- */
    if ((c.imageSlides && Array.isArray(c.imageSlides)) || (c.items && Array.isArray(c.items) && c.items.length && c.items[0].image)) {{
      var slides = c.imageSlides || c.items;
      var wrap = document.createElement('div');
      wrap.className = 'slider-wrap';
      slides.forEach(function(s, i) {{
        var img = s.image || (s.imageSlide && s.imageSlide.image) || s;
        var path = (img && img.path) ? 'content/' + img.path : '';
        if (!path && img && img.params && img.params.file) path = 'content/' + img.params.file.path;
        if (path) {{
          var d = document.createElement('div');
          d.className = 'slider-slide';
          d.style.display = i === 0 ? 'block' : 'none';
          d.innerHTML = '<img src="' + esc(path) + '">';
          if (s.description || (s.imageSlide && s.imageSlide.alt)) {{
            d.innerHTML += '<p style="font-size:13px;color:#64748b;margin-top:4px">' + (s.description || s.imageSlide.alt) + '</p>';
          }}
          wrap.appendChild(d);
        }}
      }});
      if (slides.length > 1) {{
        var nav = document.createElement('div');
        nav.className = 'slider-nav';
        var prevBtn = document.createElement('button');
        prevBtn.textContent = '\\u2190';
        var nextBtn = document.createElement('button');
        nextBtn.textContent = '\\u2192';
        var counter = document.createElement('span');
        counter.style.cssText = 'padding:6px 8px;font-size:13px';
        var idx = 0;
        function showSlide(n) {{
          var all = wrap.querySelectorAll('.slider-slide');
          all.forEach(function(s) {{ s.style.display = 'none'; }});
          idx = (n + all.length) % all.length;
          all[idx].style.display = 'block';
          counter.textContent = (idx + 1) + ' / ' + all.length;
          tracker.trackView();
        }}
        prevBtn.onclick = function() {{ showSlide(idx - 1); }};
        nextBtn.onclick = function() {{ showSlide(idx + 1); }};
        counter.textContent = '1 / ' + slides.length;
        nav.appendChild(prevBtn);
        nav.appendChild(counter);
        nav.appendChild(nextBtn);
        wrap.appendChild(nav);
      }}
      parent.appendChild(wrap);
      return;
    }}

    /* --- SortParagraphs --- */
    if (c.paragraphs && Array.isArray(c.paragraphs)) {{
      if (c.taskDescription) {{
        var td = document.createElement('div');
        td.className = 'panel-card';
        td.innerHTML = c.taskDescription;
        parent.appendChild(td);
      }}
      var sortWrap = document.createElement('div');
      sortWrap.className = 'sort-container';
      c.paragraphs.forEach(function(p) {{
        var d = document.createElement('div');
        d.className = 'sort-item';
        d.draggable = true;
        d.textContent = typeof p === 'string' ? p : (p.text || JSON.stringify(p));
        d.addEventListener('dragstart', function(e) {{ e.dataTransfer.setData('text/plain', ''); d.classList.add('dragging'); }});
        d.addEventListener('dragend', function() {{ d.classList.remove('dragging'); }});
        d.addEventListener('dragover', function(e) {{ e.preventDefault(); d.classList.add('drag-over'); }});
        d.addEventListener('dragleave', function() {{ d.classList.remove('drag-over'); }});
        d.addEventListener('drop', function(e) {{
          e.preventDefault();
          d.classList.remove('drag-over');
          var dragged = sortWrap.querySelector('.dragging');
          if (dragged && dragged !== d) {{
            var items = Array.from(sortWrap.children);
            var fromIdx = items.indexOf(dragged);
            var toIdx = items.indexOf(d);
            if (fromIdx < toIdx) d.after(dragged); else d.before(dragged);
            tracker.trackView();
          }}
        }});
        sortWrap.appendChild(d);
      }});
      parent.appendChild(sortWrap);
      return;
    }}

    /* --- Crossword --- */
    if (c.words && Array.isArray(c.words) && c.words.length && c.words[0].clue) {{
      tracker.hasInteractiveContent = true;
      tracker.totalQuestions += c.words.length;
      if (c.taskDescription) {{
        var td = document.createElement('div');
        td.className = 'panel-card';
        td.innerHTML = c.taskDescription;
        parent.appendChild(td);
      }}
      c.words.forEach(function(w, i) {{
        var d = document.createElement('div');
        d.className = 'panel-card';
        d.innerHTML = '<strong>' + (i + 1) + '.</strong> ' + (w.clue || '') +
          (w.answer ? ' <span style="color:#94a3b8">(' + w.answer.length + ' букв)</span>' : '');
        if (w.answer) {{
          var inp = document.createElement('input');
          inp.type = 'text';
          inp.className = 'dt-input';
          inp.style.cssText = 'display:block;margin-top:8px;width:100%';
          inp.placeholder = 'Введите слово...';
          inp.maxLength = w.answer.length + 2;
          inp._answer = w.answer.toLowerCase();
          inp._idx = i;
          inp._checked = false;
          inp.addEventListener('keydown', function(e) {{
            if (e.key === 'Enter' && !inp._checked) {{
              inp._checked = true;
              var ok = inp.value.trim().toLowerCase() === inp._answer;
              inp.classList.add(ok ? 'correct' : 'wrong');
              inp.readOnly = true;
              tracker.addInteraction('cw_' + inp._idx, 'fill-in', inp.value, ok, 1);
            }}
          }});
          d.appendChild(inp);
        }}
        parent.appendChild(d);
      }});
      return;
    }}

    /* --- Dictation --- */
    if (c.sentences && Array.isArray(c.sentences)) {{
      tracker.hasInteractiveContent = true;
      tracker.totalQuestions += c.sentences.length;
      if (c.taskDescription) {{
        var td = document.createElement('div');
        td.className = 'panel-card';
        td.innerHTML = c.taskDescription;
        parent.appendChild(td);
      }}
      c.sentences.forEach(function(s, i) {{
        var d = document.createElement('div');
        d.className = 'panel-card';
        var txt = s.text || s.sentence || '';
        if (s.sample && s.sample.path) {{
          d.innerHTML = '<strong>' + (i + 1) + '.</strong> <audio controls style="margin-bottom:8px;vertical-align:middle"><source src="content/' + esc(s.sample.path) + '"></audio>';
        }} else {{
          d.innerHTML = '<strong>' + (i + 1) + '.</strong>';
        }}
        var inp = document.createElement('input');
        inp.type = 'text';
        inp.className = 'dt-input';
        inp.style.cssText = 'display:block;margin-top:8px;width:100%';
        inp.placeholder = 'Введите услышанное...';
        inp._answer = txt.toLowerCase().trim();
        inp._idx = i;
        inp._checked = false;
        inp.addEventListener('keydown', function(e) {{
          if (e.key === 'Enter' && !inp._checked) {{
            inp._checked = true;
            var ok = inp.value.trim().toLowerCase() === inp._answer;
            inp.classList.add(ok ? 'correct' : 'wrong');
            if (!ok) {{
              var hint = document.createElement('div');
              hint.style.cssText = 'font-size:12px;color:#16a34a;margin-top:4px';
              hint.textContent = 'Правильно: ' + txt;
              d.appendChild(hint);
            }}
            inp.readOnly = true;
            tracker.addInteraction('dict_' + inp._idx, 'fill-in', inp.value, ok, 1);
          }}
        }});
        d.appendChild(inp);
        parent.appendChild(d);
      }});
      return;
    }}

    /* --- InteractiveBook --- */
    if (c.chapters && Array.isArray(c.chapters)) {{
      c.chapters.forEach(function(ch, i) {{
        var card = document.createElement('div');
        card.className = 'panel-card';
        card.innerHTML = '<h3>' + (ch.title || ch.label || ('Глава ' + (i + 1))) + '</h3>';
        if (ch.params && ch.params.content) {{
          ch.params.content.forEach(function(item) {{
            var w = document.createElement('div');
            w.className = 'col-el';
            var p = (item.content && item.content.params) || item.params || item;
            renderEl(p, w);
            if (w.innerHTML.trim()) card.appendChild(w);
          }});
        }}
        parent.appendChild(card);
      }});
      return;
    }}

    /* --- BranchingScenario --- */
    if (c.branchingScenario && c.branchingScenario.content) {{
      var bsContent = c.branchingScenario.content;
      if (Array.isArray(bsContent)) {{
        bsContent.forEach(function(item) {{
          if (item.type && item.type.params) {{
            var w = document.createElement('div');
            w.className = 'col-el';
            renderEl(item.type.params, w);
            if (w.innerHTML.trim()) parent.appendChild(w);
          }}
        }});
      }}
      return;
    }}

    /* --- Text (standalone) --- */
    if (c.text && typeof c.text === 'string' && !c.answers && !c.choices) {{
      var d = document.createElement('div');
      d.className = 'panel-card';
      d.innerHTML = c.text;
      parent.appendChild(d);
      return;
    }}

    /* --- Task description + Essay --- */
    if (c.taskDescription) {{
      var d = document.createElement('div');
      d.className = 'panel-card';
      d.innerHTML = c.taskDescription;
      parent.appendChild(d);
      if (c.placeholderText !== undefined || c.solution) {{
        tracker.hasInteractiveContent = true;
        tracker.totalQuestions++;
        var ta = document.createElement('textarea');
        ta.className = 'essay-ta';
        ta.placeholder = c.placeholderText || 'Введите ответ...';
        parent.appendChild(ta);
        var submitBtn = document.createElement('button');
        submitBtn.className = 'dt-check-btn';
        submitBtn.textContent = 'Отправить';
        submitBtn.onclick = function() {{
          if (ta.value.trim().length > 0) {{
            ta.readOnly = true;
            submitBtn.disabled = true;
            submitBtn.textContent = 'Отправлено';
            tracker.addInteraction('essay', 'long-fill-in', ta.value.substring(0, 200), true, 1);
          }}
        }};
        parent.appendChild(submitBtn);
      }}
      return;
    }}

    /* --- Generic fallback --- */
    renderGeneric(c, parent);
  }}

  /* ===== fill-in-the-blanks renderer ===== */
  function renderFillBlanks(text, parent, prefix) {{
    var parts = text.split(/\\*([^*]+)\\*/g);
    var blanks = [];
    var blankIdx = 0;
    var d = document.createElement('div');
    d.className = 'dt-field';

    for (var i = 0; i < parts.length; i++) {{
      if (i % 2 === 0) {{
        /* text segment */
        var span = document.createElement('span');
        span.innerHTML = parts[i];
        d.appendChild(span);
      }} else {{
        /* blank - create input */
        var correctAnswers = parts[i].split('/');
        var inp = document.createElement('input');
        inp.type = 'text';
        inp.className = 'dt-input';
        inp.placeholder = '...';
        inp.style.width = Math.max(80, correctAnswers[0].length * 12) + 'px';
        inp._answers = correctAnswers.map(function(a) {{ return a.trim().toLowerCase(); }});
        inp._idx = blankIdx++;
        blanks.push(inp);
        d.appendChild(inp);
      }}
    }}

    tracker.totalQuestions += blanks.length;
    parent.appendChild(d);

    if (blanks.length > 0) {{
      var checkBtn = document.createElement('button');
      checkBtn.className = 'dt-check-btn';
      checkBtn.textContent = 'Проверить';
      checkBtn.onclick = function() {{
        checkBtn.disabled = true;
        checkBtn.textContent = 'Проверено';
        blanks.forEach(function(inp) {{
          var val = inp.value.trim().toLowerCase();
          var ok = inp._answers.indexOf(val) !== -1;
          inp.classList.add(ok ? 'correct' : 'wrong');
          inp.readOnly = true;
          if (!ok) {{
            var hint = document.createElement('span');
            hint.style.cssText = 'font-size:11px;color:#16a34a;margin-left:4px';
            hint.textContent = '(' + inp._answers[0] + ')';
            inp.after(hint);
          }}
          tracker.addInteraction(prefix + '_' + inp._idx, 'fill-in', inp.value, ok, 1);
        }});
      }};
      parent.appendChild(checkBtn);
    }}
  }}

  /* ===== slide renderer ===== */
  function renderSlides(slides, parent) {{
    if (!Array.isArray(slides) || !slides.length) return;
    if (slides.length === 1) {{
      var card = document.createElement('div');
      card.className = 'panel-card';
      renderSlideEls(slides[0], card);
      parent.appendChild(card);
      return;
    }}
    var tabs = document.createElement('div');
    tabs.className = 'slide-tabs';
    var pages = [];
    slides.forEach(function(s, i) {{
      var tab = document.createElement('button');
      tab.className = 'slide-tab' + (i === 0 ? ' active' : '');
      tab.textContent = (i + 1);
      tab.onclick = function() {{
        tabs.querySelectorAll('.slide-tab').forEach(function(t) {{ t.classList.remove('active'); }});
        tab.classList.add('active');
        pages.forEach(function(p, j) {{ p.style.display = j === i ? 'block' : 'none'; }});
        tracker.trackView();
      }};
      tabs.appendChild(tab);
      var page = document.createElement('div');
      page.className = 'panel-card';
      page.style.display = i === 0 ? 'block' : 'none';
      renderSlideEls(s, page);
      pages.push(page);
    }});
    parent.appendChild(tabs);
    pages.forEach(function(p) {{ parent.appendChild(p); }});
  }}

  function isAudioRecorderConfig(c) {{
    return !!(
      c &&
      (
        H5P_META.mainLibrary === 'H5P.AudioRecorder' ||
        (c.l10n && c.l10n.recordAnswer && (c.l10n.pause || c.l10n.continue))
      )
    );
  }}

  function renderAudioRecorder(c, parent) {{
    tracker.hasInteractiveContent = true;
    tracker.totalQuestions++;

    var l10n = c.l10n || {{}};
    var readyText = l10n.statusReadyToRecord || 'Press a button below to record your answer.';
    var recordingText = l10n.statusRecording || 'Recording...';
    var pausedText = l10n.statusPaused || 'Recording paused.';
    var finishedText = l10n.statusFinishedRecording || 'You have successfully recorded your answer!';
    var downloadText = l10n.downloadRecording || 'Download this recording or retry.';

    var wrap = document.createElement('div');
    wrap.className = 'panel-card audio-recorder';

    if (c.title) {{
      var heading = document.createElement('h3');
      heading.textContent = c.title;
      wrap.appendChild(heading);
    }}

    var status = document.createElement('div');
    status.className = 'audio-recorder-status';
    status.textContent = readyText;
    wrap.appendChild(status);

    var actions = document.createElement('div');
    actions.className = 'audio-recorder-actions';

    var recordBtn = document.createElement('button');
    recordBtn.textContent = l10n.recordAnswer || 'Record';

    var pauseBtn = document.createElement('button');
    pauseBtn.textContent = l10n.pause || 'Pause';

    var continueBtn = document.createElement('button');
    continueBtn.textContent = l10n.continue || 'Continue';

    var doneBtn = document.createElement('button');
    doneBtn.textContent = l10n.done || 'Done';

    var retryBtn = document.createElement('button');
    retryBtn.textContent = l10n.retry || 'Retry';
    retryBtn.className = 'secondary-btn';

    var downloadBtn = document.createElement('a');
    downloadBtn.textContent = l10n.download || 'Download';
    downloadBtn.className = 'secondary-btn';
    downloadBtn.style.display = 'none';

    actions.appendChild(recordBtn);
    actions.appendChild(pauseBtn);
    actions.appendChild(continueBtn);
    actions.appendChild(doneBtn);
    actions.appendChild(retryBtn);
    actions.appendChild(downloadBtn);
    wrap.appendChild(actions);

    var audio = document.createElement('audio');
    audio.controls = true;
    audio.style.display = 'none';
    wrap.appendChild(audio);

    parent.appendChild(wrap);

    var mediaStream = null;
    var mediaRecorder = null;
    var recordedChunks = [];
    var recordingUrl = '';
    var completed = false;

    function supportsRecording() {{
      return !!(window.MediaRecorder && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
    }}

    function isSecureEnough() {{
      return window.isSecureContext || window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1';
    }}

    function cleanupStream() {{
      if (!mediaStream) return;
      mediaStream.getTracks().forEach(function(track) {{ track.stop(); }});
      mediaStream = null;
    }}

    function revokeRecordingUrl() {{
      if (recordingUrl) {{
        URL.revokeObjectURL(recordingUrl);
        recordingUrl = '';
      }}
    }}

    function setMode(mode) {{
      recordBtn.style.display = mode === 'idle' ? 'inline-flex' : 'none';
      pauseBtn.style.display = mode === 'recording' ? 'inline-flex' : 'none';
      continueBtn.style.display = mode === 'paused' ? 'inline-flex' : 'none';
      doneBtn.style.display = (mode === 'recording' || mode === 'paused') ? 'inline-flex' : 'none';
      retryBtn.style.display = mode === 'finished' ? 'inline-flex' : 'none';
      downloadBtn.style.display = mode === 'finished' ? 'inline-flex' : 'none';
    }}

    function resetRecorder() {{
      if (mediaRecorder && mediaRecorder.state !== 'inactive') {{
        mediaRecorder.stop();
      }}
      cleanupStream();
      revokeRecordingUrl();
      recordedChunks = [];
      mediaRecorder = null;
      audio.removeAttribute('src');
      audio.style.display = 'none';
      downloadBtn.removeAttribute('href');
      downloadBtn.removeAttribute('download');
      status.textContent = readyText;
      setMode('idle');
    }}

    if (!supportsRecording()) {{
      status.textContent = l10n.microphoneNotSupported || 'Microphone recording is not supported in this browser.';
      setMode('idle');
      recordBtn.disabled = true;
      return;
    }}

    setMode('idle');

    recordBtn.onclick = function() {{
      if (!isSecureEnough()) {{
        status.textContent = l10n.insecureNotAllowed || 'Access to microphone requires HTTPS or localhost.';
        return;
      }}

      navigator.mediaDevices.getUserMedia({{ audio: true }})
        .then(function(stream) {{
          mediaStream = stream;
          recordedChunks = [];
          mediaRecorder = new MediaRecorder(stream);

          mediaRecorder.ondataavailable = function(event) {{
            if (event.data && event.data.size > 0) {{
              recordedChunks.push(event.data);
            }}
          }};

          mediaRecorder.onstop = function() {{
            cleanupStream();
            if (!recordedChunks.length) {{
              status.textContent = readyText;
              setMode('idle');
              return;
            }}

            revokeRecordingUrl();
            var mimeType = mediaRecorder && mediaRecorder.mimeType ? mediaRecorder.mimeType : 'audio/webm';
            var blob = new Blob(recordedChunks, {{ type: mimeType }});
            recordingUrl = URL.createObjectURL(blob);
            audio.src = recordingUrl;
            audio.style.display = 'block';
            downloadBtn.href = recordingUrl;
            downloadBtn.download = 'recording.webm';
            status.textContent = downloadText;
            setMode('finished');

            if (!completed) {{
              completed = true;
              tracker.addInteraction('audio_recorder', 'performance', 'recorded', true, 1);
            }}
          }};

          mediaRecorder.start();
          status.textContent = recordingText;
          setMode('recording');
        }})
        .catch(function() {{
          cleanupStream();
          status.textContent = l10n.microphoneInaccessible || 'Microphone is not accessible.';
        }});
    }};

    pauseBtn.onclick = function() {{
      if (!mediaRecorder || mediaRecorder.state !== 'recording') return;
      mediaRecorder.pause();
      status.textContent = pausedText;
      setMode('paused');
    }};

    continueBtn.onclick = function() {{
      if (!mediaRecorder || mediaRecorder.state !== 'paused') return;
      mediaRecorder.resume();
      status.textContent = recordingText;
      setMode('recording');
    }};

    doneBtn.onclick = function() {{
      if (!mediaRecorder || mediaRecorder.state === 'inactive') return;
      status.textContent = finishedText;
      mediaRecorder.stop();
    }};

    retryBtn.onclick = function() {{
      resetRecorder();
    }};
  }}

  function renderSlideEls(slide, card) {{
    var els = slide.elements || [];
    els.forEach(function(el) {{
      if (!el.action || !el.action.params) return;
      var p = el.action.params;
      if (p.text) {{
        card.innerHTML += p.text;
      }} else if (p.file && p.file.path) {{
        var src = 'content/' + p.file.path;
        if (p.file.mime && p.file.mime.indexOf('image') !== -1) {{
          card.innerHTML += '<img src="' + esc(src) + '" style="max-width:100%;border-radius:8px;margin:8px 0">';
        }} else if (p.file.mime && p.file.mime.indexOf('video') !== -1) {{
          card.innerHTML += '<video controls style="width:100%;border-radius:8px;margin:8px 0"><source src="' + esc(src) + '" type="' + p.file.mime + '"></video>';
        }} else if (p.file.mime && p.file.mime.indexOf('audio') !== -1) {{
          card.innerHTML += '<audio controls style="width:100%;margin:8px 0"><source src="' + esc(src) + '" type="' + p.file.mime + '"></audio>';
        }}
      }} else if (p.sources && Array.isArray(p.sources) && p.sources.length) {{
        var f = p.sources[0];
        var src = (f.path && f.path.indexOf('http') === 0) ? f.path : 'content/' + (f.path || '');
        card.innerHTML += '<video controls style="width:100%;border-radius:8px;margin:8px 0"><source src="' + esc(src) + '"></video>';
      }} else {{
        var w = document.createElement('div');
        renderEl(p, w);
        if (w.innerHTML.trim()) card.appendChild(w);
      }}
    }});
    if (!card.innerHTML.trim()) {{
      card.innerHTML = '<span style="color:#94a3b8">Пустой слайд</span>';
    }}
  }}

  /* ===== quiz renderer ===== */
  function renderQuiz(questions, parent) {{
    tracker.totalQuestions += questions.length;
    questions.forEach(function(q, qi) {{
      var block = document.createElement('div');
      block.className = 'question-block';
      var qt = document.createElement('div');
      qt.className = 'q-text';
      qt.innerHTML = q.question || (q.params && q.params.question) || ('Вопрос ' + (qi + 1));
      block.appendChild(qt);
      var answers = q.answers || (q.params && q.params.answers) || [];
      var answered = false;
      answers.forEach(function(a, ai) {{
        var btn = document.createElement('button');
        btn.className = 'option-btn';
        btn.innerHTML = a.text || a;
        btn._ok = !!a.correct;
        btn.onclick = function() {{
          if (answered) return;
          answered = true;
          block.querySelectorAll('.option-btn').forEach(function(b) {{
            b.classList.add('answered');
            if (b._ok) b.classList.add('correct');
          }});
          btn.classList.add(btn._ok ? 'correct' : 'wrong');
          tracker.addInteraction('q_' + qi, 'choice', String(ai), btn._ok, 1);
        }};
        block.appendChild(btn);
      }});
      parent.appendChild(block);
    }});
  }}

  /* ===== media helper ===== */
  function renderMediaObj(params, parent) {{
    if (!params) return;
    var file = params.file;
    if (file && file.path) {{
      var src = 'content/' + file.path;
      if (file.mime && file.mime.indexOf('video') !== -1) {{
        parent.innerHTML += '<video controls style="width:100%;border-radius:10px;margin-bottom:12px"><source src="' + esc(src) + '" type="' + file.mime + '"></video>';
      }} else if (file.mime && file.mime.indexOf('image') !== -1) {{
        parent.innerHTML += '<img src="' + esc(src) + '" style="max-width:100%;border-radius:10px;margin-bottom:12px">';
      }} else if (file.mime && file.mime.indexOf('audio') !== -1) {{
        parent.innerHTML += '<audio controls style="width:100%;margin-bottom:12px"><source src="' + esc(src) + '" type="' + file.mime + '"></audio>';
      }}
    }} else if (params.sources && params.sources.length) {{
      var f = params.sources[0];
      var src = (f.path && f.path.indexOf('http') === 0) ? f.path : 'content/' + (f.path || '');
      parent.innerHTML += '<video controls style="width:100%;border-radius:10px;margin-bottom:12px"><source src="' + esc(src) + '"></video>';
    }}
  }}

  /* ===== generic fallback ===== */
  function renderGeneric(obj, parent) {{
    if (!obj || typeof obj !== 'object') return;
    Object.keys(obj).forEach(function(k) {{
      var v = obj[k];
      if (typeof v === 'string' && v.length > 10 && (v.indexOf('<') !== -1 || v.indexOf('\\n') !== -1)) {{
        var d = document.createElement('div');
        d.className = 'panel-card';
        d.innerHTML = v;
        parent.appendChild(d);
      }} else if (Array.isArray(v)) {{
        v.forEach(function(item) {{ renderGeneric(item, parent); }});
      }} else if (typeof v === 'object') {{
        renderGeneric(v, parent);
      }}
    }});
  }}

  /* ===== helpers ===== */
  function esc(s) {{ return s ? s.replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;').replace(/>/g,'&gt;') : ''; }}
}})();
</script>
</body>
</html>"""

    async def _process_video(self, item: ContentBankItem):
        """Process video file - extract duration, generate thumbnail."""
        try:
            from app.tasks.media import process_video

            # Queue the video processing task
            # Item stays in "processing" status until task completes
            process_video.delay(item.id, item.storage_key)
            logger.info(f"Queued video processing for content {item.id}")

            # Don't mark as ready here - the task will update status when done
            # Return without changing status (keep "processing")
            return

        except Exception as e:
            logger.error(f"Failed to queue video processing: {e}")
            # Fall back to synchronous processing if Celery unavailable
            item.status = "ready"  # Mark as ready without processing

    async def get_content_item(self, content_id: int) -> Optional[ContentBankItem]:
        """Get content item by ID."""
        result = await self.session.execute(
            select(ContentBankItem).where(ContentBankItem.id == content_id)
        )
        return result.scalar_one_or_none()

    async def list_content(
        self,
        content_type: Optional[ContentType] = None,
        status: Optional[str] = None,
        search: Optional[str] = None,
        created_by: Optional[int] = None,
        limit: int = 20,
        offset: int = 0
    ) -> Tuple[List[ContentBankItem], int]:
        """List content items with filters."""
        query = select(ContentBankItem)

        if content_type:
            query = query.where(ContentBankItem.content_type == content_type)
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

        # Count total
        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        # Get page
        query = query.order_by(ContentBankItem.created_at.desc())
        query = query.offset(offset).limit(limit)
        result = await self.session.execute(query)

        return list(result.scalars().all()), total

    async def update_content_item(
        self,
        content_id: int,
        **kwargs
    ) -> Optional[ContentBankItem]:
        """Update content item."""
        item = await self.get_content_item(content_id)
        if not item:
            return None

        if 'tags' in kwargs:
            kwargs['tags'] = json.dumps(kwargs['tags']) if kwargs['tags'] else None

        for field, value in kwargs.items():
            if value is not None:
                setattr(item, field, value)

        item.updated_at = utc_now()

        self.session.add(item)
        await self.session.commit()
        await self.session.refresh(item)

        return item

    async def delete_content_item(self, content_id: int) -> bool:
        """Delete content item and its file."""
        from app.models.course import CourseModule

        item = await self.get_content_item(content_id)
        if not item:
            return False

        # Unlink content from any course modules that reference it
        stmt = select(CourseModule).where(CourseModule.content_id == content_id)
        result = await self.session.execute(stmt)
        modules = result.scalars().all()
        for module in modules:
            module.content_id = None

        # Delete file from storage
        if item.storage_key:
            await storage_service.delete_file(item.storage_key)

        await self.session.delete(item)
        await self.session.commit()

        return True

    async def get_content_url(
        self,
        content_id: int,
        expires_in: int = 3600
    ) -> Optional[str]:
        """Get download/access URL for content."""
        item = await self.get_content_item(content_id)
        if not item:
            return None

        # SCORM/H5P content: return URL to extracted package entry point
        if str(item.content_type) in ('scorm_12', 'scorm_2004', 'SCORM_12', 'SCORM_2004', 'h5p', 'H5P'):
            entry = item.entry_point or 'index.html'
            if not self.has_extracted_entry(item.id, entry) and item.storage_key:
                item = await self.process_uploaded_file(item.id)
                entry = item.entry_point or 'index.html'

            if self.has_extracted_entry(item.id, entry):
                await self.ensure_h5p_wrapper(item)
                return f"/api/v1/scorm-content/{item.id}/{entry}"

        if not item.storage_key:
            return None

        return storage_service.get_download_url(
            item.storage_key,
            expires_in=expires_in,
            filename=item.original_filename
        )

    async def regenerate_h5p_wrappers(self) -> Tuple[int, int, List[str]]:
        """
        Regenerate index.html wrappers for ALL existing H5P content items.
        Returns (success_count, fail_count, errors).
        """
        query = select(ContentBankItem).where(
            ContentBankItem.content_type == ContentType.H5P,
            ContentBankItem.status == "ready"
        )
        result = await self.session.execute(query)
        items = list(result.scalars().all())

        success = 0
        failed = 0
        errors = []

        for item in items:
            try:
                extract_dir = self._get_existing_scorm_extract_dir(item.id)
                if not extract_dir or not extract_dir.is_dir():
                    errors.append(f"ID {item.id}: directory not found at {extract_dir}")
                    failed += 1
                    continue

                self._rewrite_h5p_wrapper(item, extract_dir)
                success += 1
                logger.info(f"Regenerated H5P wrapper for content {item.id}")

            except Exception as e:
                failed += 1
                errors.append(f"ID {item.id}: {str(e)[:200]}")
                logger.error(f"Failed to regenerate H5P wrapper for content {item.id}: {e}")

        return success, failed, errors

    def detect_content_type(
        self,
        filename: str,
        mime_type: Optional[str] = None
    ) -> ContentType:
        """Detect content type from filename/mime."""
        filename_lower = filename.lower()

        # Check extension
        if filename_lower.endswith('.zip'):
            # Could be SCORM or H5P
            return ContentType.SCORM_12  # Default, will be determined during processing

        if filename_lower.endswith('.h5p'):
            return ContentType.H5P

        if any(filename_lower.endswith(ext) for ext in ['.mp4', '.webm', '.mov', '.avi']):
            return ContentType.VIDEO

        if any(filename_lower.endswith(ext) for ext in ['.mp3', '.wav', '.ogg']):
            return ContentType.AUDIO

        if filename_lower.endswith('.pdf'):
            return ContentType.PDF

        if any(filename_lower.endswith(ext) for ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp']):
            return ContentType.IMAGE

        # Check mime type
        if mime_type and mime_type in MIME_TO_CONTENT_TYPE:
            return MIME_TO_CONTENT_TYPE[mime_type]

        return ContentType.OTHER
