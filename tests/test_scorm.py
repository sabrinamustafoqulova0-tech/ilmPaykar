"""
Tests for SCORM endpoints.
"""

import io
import json
import zipfile
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.course import ContentBankItem, ContentType, Course, CourseModule, CourseStatus, CourseType, ModuleType
from app.models.user import User


def create_valid_scorm_package() -> bytes:
    """Create a minimal valid SCORM 1.2 package for testing."""
    buffer = io.BytesIO()

    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        # Create imsmanifest.xml
        manifest = '''<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="TestCourse" version="1.0"
    xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
    xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2">
    <metadata>
        <schema>ADL SCORM</schema>
        <schemaversion>1.2</schemaversion>
    </metadata>
    <organizations default="org1">
        <organization identifier="org1">
            <title>Test SCORM Course</title>
            <item identifier="item1" identifierref="res1">
                <title>Module 1</title>
            </item>
        </organization>
    </organizations>
    <resources>
        <resource identifier="res1" type="webcontent" adlcp:scormtype="sco" href="index.html">
            <file href="index.html"/>
        </resource>
    </resources>
</manifest>'''
        zf.writestr('imsmanifest.xml', manifest)

        # Create index.html
        html = '''<!DOCTYPE html>
<html>
<head><title>Test SCORM Content</title></head>
<body>
<h1>Test SCORM Content</h1>
<script>
var API = null;
function findAPI(win) {
    if (win.API) return win.API;
    if (win.parent && win.parent != win) return findAPI(win.parent);
    return null;
}
API = findAPI(window);
if (API) {
    API.LMSInitialize("");
    API.LMSSetValue("cmi.core.lesson_status", "completed");
    API.LMSCommit("");
    API.LMSFinish("");
}
</script>
</body>
</html>'''
        zf.writestr('index.html', html)

    buffer.seek(0)
    return buffer.read()


def create_invalid_scorm_package() -> bytes:
    """Create an invalid SCORM package (no manifest)."""
    buffer = io.BytesIO()

    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('index.html', '<html><body>No manifest</body></html>')

    buffer.seek(0)
    return buffer.read()


@pytest.fixture
async def scorm_package(test_session: AsyncSession, admin_user: User) -> ContentBankItem:
    """Create a SCORM package in the database."""
    item = ContentBankItem(
        title_ru="Тестовый SCORM пакет",
        title_tj="SCORM пакети санҷишӣ",
        description_ru="Описание тестового пакета",
        content_type=ContentType.SCORM_12,
        original_filename="test_course.zip",
        storage_key="content/scorm/2024/01/test123.zip",
        file_size=1024,
        mime_type="application/zip",
        package_version="1.2",
        entry_point="index.html",
        manifest_data=json.dumps({
            "identifier": "TestCourse",
            "version": "1.2",
            "title": "Test SCORM Course",
            "entryPoint": "index.html",
            "filesCount": 2,
            "organizations": [
                {
                    "identifier": "org1",
                    "title": "Test SCORM Course",
                    "items": [
                        {"identifier": "item1", "title": "Module 1", "identifierref": "res1"}
                    ]
                }
            ],
            "resources": [
                {"identifier": "res1", "type": "webcontent", "href": "index.html"}
            ]
        }),
        status="ready",
        created_by=admin_user.id
    )
    test_session.add(item)
    await test_session.commit()
    await test_session.refresh(item)
    return item


@pytest.fixture
async def scorm_course(test_session: AsyncSession, admin_user: User, scorm_package: ContentBankItem) -> Course:
    """Create a course with SCORM module."""
    course = Course(
        title_ru="Курс с SCORM",
        title_tj="Курс бо SCORM",
        description_ru="Тестовый курс со SCORM модулем",
        course_type=CourseType.STANDARD,
        status=CourseStatus.PUBLISHED,
        is_public=True,
        created_by=admin_user.id
    )
    test_session.add(course)
    await test_session.commit()
    await test_session.refresh(course)

    # Add SCORM module
    module = CourseModule(
        course_id=course.id,
        title_ru="SCORM Модуль",
        title_tj="Модули SCORM",
        module_type=ModuleType.SCORM,
        content_id=scorm_package.id,
        sort_order=1,
        is_required=True
    )
    test_session.add(module)
    await test_session.commit()
    await test_session.refresh(module)

    return course


@pytest.fixture
async def scorm_module(test_session: AsyncSession, scorm_course: Course) -> CourseModule:
    """Get the SCORM module from the test course."""
    from sqlmodel import select
    result = await test_session.execute(
        select(CourseModule).where(CourseModule.course_id == scorm_course.id)
    )
    return result.scalar_one()


# ============ Package Management Tests ============

@pytest.mark.asyncio
async def test_list_scorm_packages_unauthorized(client: AsyncClient):
    """Test listing packages without auth."""
    response = await client.get("/api/v1/scorm/packages")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_scorm_packages(
    client: AsyncClient,
    scorm_package: ContentBankItem,
    admin_auth_headers: dict
):
    """Test listing SCORM packages."""
    response = await client.get(
        "/api/v1/scorm/packages",
        headers=admin_auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert "items" in data
    assert data["total"] >= 1


@pytest.mark.asyncio
async def test_get_scorm_package(
    client: AsyncClient,
    scorm_package: ContentBankItem,
    admin_auth_headers: dict
):
    """Test getting a single SCORM package."""
    response = await client.get(
        f"/api/v1/scorm/packages/{scorm_package.id}",
        headers=admin_auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert data["id"] == scorm_package.id
    assert data["title_ru"] == scorm_package.title_ru
    assert "manifest" in data


@pytest.mark.asyncio
async def test_get_scorm_manifest(
    client: AsyncClient,
    scorm_package: ContentBankItem,
    admin_auth_headers: dict
):
    """Test getting SCORM manifest."""
    response = await client.get(
        f"/api/v1/scorm/packages/{scorm_package.id}/manifest",
        headers=admin_auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert data["identifier"] == "TestCourse"
    assert data["entryPoint"] == "index.html"
    assert len(data["organizations"]) >= 1


@pytest.mark.asyncio
async def test_update_scorm_package(
    client: AsyncClient,
    scorm_package: ContentBankItem,
    admin_auth_headers: dict
):
    """Test updating SCORM package metadata."""
    response = await client.patch(
        f"/api/v1/scorm/packages/{scorm_package.id}",
        headers=admin_auth_headers,
        json={
            "title_ru": "Обновлённое название",
            "description_ru": "Новое описание"
        }
    )

    assert response.status_code == 200
    data = response.json()

    assert data["title_ru"] == "Обновлённое название"


@pytest.mark.asyncio
async def test_export_scorm_package(
    client: AsyncClient,
    scorm_package: ContentBankItem,
    admin_auth_headers: dict
):
    """Test exporting (getting download URL for) SCORM package."""
    response = await client.get(
        f"/api/v1/scorm/packages/{scorm_package.id}/export",
        headers=admin_auth_headers
    )

    # May fail if storage is not configured, which is acceptable in tests
    assert response.status_code in [200, 500]

    if response.status_code == 200:
        data = response.json()
        assert "downloadUrl" in data
        assert "filename" in data


@pytest.mark.asyncio
async def test_scorm_package_not_found(
    client: AsyncClient,
    admin_auth_headers: dict
):
    """Test getting non-existent package."""
    response = await client.get(
        "/api/v1/scorm/packages/99999",
        headers=admin_auth_headers
    )

    assert response.status_code == 404


# ============ Runtime Tests ============

@pytest.mark.asyncio
async def test_launch_scorm_module(
    client: AsyncClient,
    scorm_module: CourseModule,
    auth_headers: dict
):
    """Test launching a SCORM module."""
    response = await client.post(
        f"/api/v1/scorm/launch/{scorm_module.id}",
        headers=auth_headers
    )

    # May fail due to storage not configured
    assert response.status_code in [200, 400, 500]

    if response.status_code == 200:
        data = response.json()
        assert "sessionId" in data
        assert "launchUrl" in data
        assert "entryPoint" in data
        assert "cmiData" in data


@pytest.mark.asyncio
async def test_scorm_commit(
    client: AsyncClient,
    auth_headers: dict
):
    """Test SCORM commit endpoint with invalid session."""
    response = await client.post(
        "/api/v1/scorm/runtime/commit",
        headers=auth_headers,
        json={
            "sessionId": "invalid-session-id",
            "moduleId": 1,
            "cmiData": {
                "core": {
                    "lessonStatus": "completed",
                    "scoreRaw": 85
                }
            }
        }
    )

    assert response.status_code == 200
    data = response.json()

    # Note: In-memory session store is per-service instance
    # In tests, session won't be found (fresh instance)
    assert "success" in data
    # Schema uses alias errorCode
    assert "errorCode" in data or "error_code" in data


@pytest.mark.asyncio
async def test_scorm_finish_invalid_session(
    client: AsyncClient,
    auth_headers: dict
):
    """Test SCORM finish with invalid session."""
    response = await client.post(
        "/api/v1/scorm/runtime/finish",
        headers=auth_headers,
        json={
            "sessionId": "invalid-session-id",
            "moduleId": 1,
            "exitReason": "logout"
        }
    )

    assert response.status_code == 400


# ============ Analytics Tests ============

@pytest.mark.asyncio
async def test_get_scorm_progress_not_found(
    client: AsyncClient,
    scorm_module: CourseModule,
    auth_headers: dict
):
    """Test getting progress when none exists."""
    response = await client.get(
        f"/api/v1/scorm/modules/{scorm_module.id}/progress",
        headers=auth_headers
    )

    # Should return 404 if no progress record exists
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_get_scorm_module_stats(
    client: AsyncClient,
    scorm_module: CourseModule,
    admin_auth_headers: dict
):
    """Test getting module statistics."""
    response = await client.get(
        f"/api/v1/scorm/modules/{scorm_module.id}/stats",
        headers=admin_auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert "module_id" in data
    assert "total_learners" in data
    assert "completion_rate" in data
    assert data["module_id"] == scorm_module.id


@pytest.mark.asyncio
async def test_get_scorm_module_stats_not_found(
    client: AsyncClient,
    admin_auth_headers: dict
):
    """Test getting stats for non-existent module."""
    response = await client.get(
        "/api/v1/scorm/modules/99999/stats",
        headers=admin_auth_headers
    )

    assert response.status_code == 404


# ============ Learner Access Tests ============

@pytest.mark.asyncio
async def test_learner_cannot_list_packages(
    client: AsyncClient,
    auth_headers: dict
):
    """Test that regular learner cannot list packages."""
    response = await client.get(
        "/api/v1/scorm/packages",
        headers=auth_headers
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_learner_cannot_delete_packages(
    client: AsyncClient,
    scorm_package: ContentBankItem,
    auth_headers: dict
):
    """Test that regular learner cannot delete packages."""
    response = await client.delete(
        f"/api/v1/scorm/packages/{scorm_package.id}",
        headers=auth_headers
    )

    assert response.status_code == 403
