"""
Advanced Features API endpoints.

Includes: Peer Assessment, Wiki, Glossary, Activity Restrictions,
Course Templates, Badges, xAPI, LTI, 1C Integration, LDAP, Portfolio,
Competency Framework, Plagiarism, Tenants.
"""

from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import get_current_user, require_permissions
from app.models.user import User
from app.models.role import Permissions
from app.schemas.advanced_features import *

router = APIRouter()


def PeerAssessmentService(*args, **kwargs):
    from app.services.peer_assessment_service import PeerAssessmentService as _PeerAssessmentService

    return _PeerAssessmentService(*args, **kwargs)


def WikiService(*args, **kwargs):
    from app.services.wiki_service import WikiService as _WikiService

    return _WikiService(*args, **kwargs)


def GlossaryService(*args, **kwargs):
    from app.services.glossary_service import GlossaryService as _GlossaryService

    return _GlossaryService(*args, **kwargs)


def CourseTemplateService(*args, **kwargs):
    from app.services.course_template_service import CourseTemplateService as _CourseTemplateService

    return _CourseTemplateService(*args, **kwargs)


def BadgeService(*args, **kwargs):
    from app.services.badge_service import BadgeService as _BadgeService

    return _BadgeService(*args, **kwargs)


def PortfolioService(*args, **kwargs):
    from app.services.portfolio_service import PortfolioService as _PortfolioService

    return _PortfolioService(*args, **kwargs)


def Integration1CService(*args, **kwargs):
    from app.services.advanced_integrations_service import Integration1CService as _Integration1CService

    return _Integration1CService(*args, **kwargs)


def LDAPService(*args, **kwargs):
    from app.services.advanced_integrations_service import LDAPService as _LDAPService

    return _LDAPService(*args, **kwargs)


def XAPIService(*args, **kwargs):
    from app.services.xapi_service import XAPIService as _XAPIService

    return _XAPIService(*args, **kwargs)


def LTIService(*args, **kwargs):
    from app.services.lti_service import LTIService as _LTIService

    return _LTIService(*args, **kwargs)


def CompetencyService(*args, **kwargs):
    from app.services.competency_service import CompetencyService as _CompetencyService

    return _CompetencyService(*args, **kwargs)


def PlagiarismService(*args, **kwargs):
    from app.services.plagiarism_service import PlagiarismService as _PlagiarismService

    return _PlagiarismService(*args, **kwargs)


def TenantService(*args, **kwargs):
    from app.services.tenant_service import TenantService as _TenantService

    return _TenantService(*args, **kwargs)


def ActivityRestrictionService(*args, **kwargs):
    from app.services.activity_restriction_service import ActivityRestrictionService as _ActivityRestrictionService

    return _ActivityRestrictionService(*args, **kwargs)


# ============================================================================
# PEER ASSESSMENT
# ============================================================================

@router.post("/peer-assessment/configs", response_model=PeerAssessmentConfigResponse)
async def create_peer_config(
    data: PeerAssessmentConfigCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Create peer assessment configuration for an assignment."""
    service = PeerAssessmentService(db)
    return await service.create_config(data)


@router.get("/peer-assessment/configs/{config_id}", response_model=PeerAssessmentConfigResponse)
async def get_peer_config(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get peer assessment config."""
    service = PeerAssessmentService(db)
    config = await service.get_config(config_id)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return config


@router.patch("/peer-assessment/configs/{config_id}", response_model=PeerAssessmentConfigResponse)
async def update_peer_config(
    config_id: int,
    data: PeerAssessmentConfigUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Update peer assessment config."""
    service = PeerAssessmentService(db)
    config = await service.update_config(config_id, data)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return config


@router.post("/peer-assessment/configs/{config_id}/assign")
async def assign_peer_reviews(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Assign peer reviews for all submissions."""
    service = PeerAssessmentService(db)
    reviews = await service.assign_reviews(config_id)
    return {"assigned_count": len(reviews)}


@router.get("/peer-assessment/pending", response_model=List[PeerReviewResponse])
async def get_pending_reviews(
    assignment_id: Optional[int] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get pending reviews for current user."""
    service = PeerAssessmentService(db)
    return await service.get_pending_reviews(current_user.id, assignment_id)


@router.post("/peer-assessment/reviews/{review_id}/submit", response_model=PeerReviewResponse)
async def submit_peer_review(
    review_id: int,
    data: PeerReviewSubmit,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Submit a peer review."""
    service = PeerAssessmentService(db)
    review = await service.submit_review(review_id, current_user.id, data)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found or not assigned to you")
    return review


@router.get("/peer-assessment/submissions/{submission_id}/reviews", response_model=List[PeerReviewResponse])
async def get_submission_reviews(
    submission_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get all reviews for a submission."""
    service = PeerAssessmentService(db)
    return await service.get_reviews_for_submission(submission_id)


@router.get("/peer-assessment/submissions/{submission_id}/grade")
async def get_peer_grade(
    submission_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get calculated peer grade for a submission."""
    service = PeerAssessmentService(db)
    grade = await service.calculate_peer_grade(submission_id)
    return {"grade": grade}


# ============================================================================
# WIKI
# ============================================================================

@router.post("/wikis", response_model=WikiResponse)
async def create_wiki(
    data: WikiCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Create a new wiki."""
    service = WikiService(db)
    return await service.create_wiki(data, current_user.id)


@router.get("/wikis/{wiki_id}", response_model=WikiResponse)
async def get_wiki(
    wiki_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get wiki by ID."""
    service = WikiService(db)
    wiki = await service.get_wiki(wiki_id)
    if not wiki:
        raise HTTPException(status_code=404, detail="Wiki not found")
    return wiki


@router.get("/courses/{course_id}/wikis", response_model=List[WikiResponse])
async def get_course_wikis(
    course_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get wikis for a course."""
    service = WikiService(db)
    return await service.get_wikis_by_course(course_id)


@router.patch("/wikis/{wiki_id}", response_model=WikiResponse)
async def update_wiki(
    wiki_id: int,
    data: WikiUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Update wiki."""
    service = WikiService(db)
    wiki = await service.update_wiki(wiki_id, data)
    if not wiki:
        raise HTTPException(status_code=404, detail="Wiki not found")
    return wiki


@router.delete("/wikis/{wiki_id}")
async def delete_wiki(
    wiki_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Delete wiki."""
    service = WikiService(db)
    if not await service.delete_wiki(wiki_id):
        raise HTTPException(status_code=404, detail="Wiki not found")
    return {"success": True}


@router.post("/wikis/pages", response_model=WikiPageResponse)
async def create_wiki_page(
    data: WikiPageCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Create a wiki page."""
    service = WikiService(db)
    return await service.create_page(data, current_user.id)


@router.get("/wikis/{wiki_id}/pages", response_model=List[WikiPageResponse])
async def get_wiki_pages(
    wiki_id: int,
    parent_id: Optional[int] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get pages for a wiki."""
    service = WikiService(db)
    return await service.get_pages(wiki_id, parent_id)


@router.get("/wikis/pages/{page_id}", response_model=WikiPageResponse)
async def get_wiki_page(
    page_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get wiki page."""
    service = WikiService(db)
    page = await service.get_page(page_id)
    if not page:
        raise HTTPException(status_code=404, detail="Page not found")
    await service.increment_view_count(page_id)
    return page


@router.patch("/wikis/pages/{page_id}", response_model=WikiPageResponse)
async def update_wiki_page(
    page_id: int,
    data: WikiPageUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Update wiki page."""
    service = WikiService(db)
    page = await service.update_page(page_id, data, current_user.id)
    if not page:
        raise HTTPException(status_code=404, detail="Page not found or locked")
    return page


@router.delete("/wikis/pages/{page_id}")
async def delete_wiki_page(
    page_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Delete wiki page."""
    service = WikiService(db)
    if not await service.delete_page(page_id):
        raise HTTPException(status_code=404, detail="Page not found")
    return {"success": True}


@router.post("/wikis/pages/{page_id}/lock")
async def lock_wiki_page(
    page_id: int,
    duration_minutes: int = 30,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Lock a wiki page for editing."""
    service = WikiService(db)
    if not await service.lock_page(page_id, current_user.id, duration_minutes):
        raise HTTPException(status_code=409, detail="Page is already locked")
    return {"success": True}


@router.post("/wikis/pages/{page_id}/unlock")
async def unlock_wiki_page(
    page_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Unlock a wiki page."""
    service = WikiService(db)
    if not await service.unlock_page(page_id, current_user.id):
        raise HTTPException(status_code=403, detail="Cannot unlock page")
    return {"success": True}


@router.get("/wikis/pages/{page_id}/versions", response_model=List[WikiPageVersionResponse])
async def get_page_versions(
    page_id: int,
    limit: int = 50,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get version history for a page."""
    service = WikiService(db)
    return await service.get_page_versions(page_id, limit)


@router.post("/wikis/pages/{page_id}/revert/{version_number}", response_model=WikiPageResponse)
async def revert_page_version(
    page_id: int,
    version_number: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Revert page to a specific version."""
    service = WikiService(db)
    page = await service.revert_to_version(page_id, version_number, current_user.id)
    if not page:
        raise HTTPException(status_code=404, detail="Version not found")
    return page


# ============================================================================
# GLOSSARY
# ============================================================================

@router.post("/glossaries", response_model=GlossaryResponse)
async def create_glossary(
    data: GlossaryCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Create a glossary."""
    service = GlossaryService(db)
    return await service.create_glossary(data, current_user.id)


@router.get("/glossaries/{glossary_id}", response_model=GlossaryResponse)
async def get_glossary(
    glossary_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get glossary."""
    service = GlossaryService(db)
    glossary = await service.get_glossary(glossary_id)
    if not glossary:
        raise HTTPException(status_code=404, detail="Glossary not found")
    return glossary


@router.get("/courses/{course_id}/glossaries", response_model=List[GlossaryResponse])
async def get_course_glossaries(
    course_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get glossaries for a course."""
    service = GlossaryService(db)
    return await service.get_glossaries_by_course(course_id)


@router.get("/glossaries/global", response_model=List[GlossaryResponse])
async def get_global_glossaries(
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get global glossaries."""
    service = GlossaryService(db)
    return await service.get_global_glossaries()


@router.patch("/glossaries/{glossary_id}", response_model=GlossaryResponse)
async def update_glossary(
    glossary_id: int,
    data: GlossaryUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Update glossary."""
    service = GlossaryService(db)
    glossary = await service.update_glossary(glossary_id, data)
    if not glossary:
        raise HTTPException(status_code=404, detail="Glossary not found")
    return glossary


@router.delete("/glossaries/{glossary_id}")
async def delete_glossary(
    glossary_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Delete glossary."""
    service = GlossaryService(db)
    if not await service.delete_glossary(glossary_id):
        raise HTTPException(status_code=404, detail="Glossary not found")
    return {"success": True}


@router.post("/glossaries/{glossary_id}/categories")
async def create_glossary_category(
    glossary_id: int,
    data: GlossaryCategoryCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Create glossary category."""
    service = GlossaryService(db)
    data.glossary_id = glossary_id
    return await service.create_category(data)


@router.get("/glossaries/{glossary_id}/categories")
async def get_glossary_categories(
    glossary_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get glossary categories."""
    service = GlossaryService(db)
    return await service.get_categories(glossary_id)


@router.post("/glossaries/{glossary_id}/entries", response_model=GlossaryEntryResponse)
async def create_glossary_entry(
    glossary_id: int,
    data: GlossaryEntryCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Create glossary entry."""
    service = GlossaryService(db)
    data.glossary_id = glossary_id
    return await service.create_entry(data, current_user.id)


@router.get("/glossaries/{glossary_id}/entries", response_model=List[GlossaryEntryResponse])
async def get_glossary_entries(
    glossary_id: int,
    category_id: Optional[int] = None,
    letter: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get glossary entries."""
    service = GlossaryService(db)
    return await service.get_entries(
        glossary_id, category_id, letter, True, search, limit, offset
    )


@router.get("/glossaries/entries/{entry_id}", response_model=GlossaryEntryResponse)
async def get_glossary_entry(
    entry_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get glossary entry."""
    service = GlossaryService(db)
    entry = await service.get_entry(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    await service.increment_view_count(entry_id)
    return entry


@router.patch("/glossaries/entries/{entry_id}", response_model=GlossaryEntryResponse)
async def update_glossary_entry(
    entry_id: int,
    data: GlossaryEntryUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Update glossary entry."""
    service = GlossaryService(db)
    entry = await service.update_entry(entry_id, data, current_user.id)
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


@router.delete("/glossaries/entries/{entry_id}")
async def delete_glossary_entry(
    entry_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Delete glossary entry."""
    service = GlossaryService(db)
    if not await service.delete_entry(entry_id):
        raise HTTPException(status_code=404, detail="Entry not found")
    return {"success": True}


@router.post("/glossaries/entries/{entry_id}/approve")
async def approve_glossary_entry(
    entry_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Approve glossary entry."""
    service = GlossaryService(db)
    entry = await service.approve_entry(entry_id, current_user.id)
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    return {"success": True}


@router.get("/glossaries/pending", response_model=List[GlossaryEntryResponse])
async def get_pending_entries(
    glossary_id: Optional[int] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Get entries pending approval."""
    service = GlossaryService(db)
    return await service.get_pending_entries(glossary_id)


# ============================================================================
# COURSE TEMPLATES
# ============================================================================

@router.post("/course-templates", response_model=CourseTemplateResponse)
async def create_course_template(
    data: CourseTemplateCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Create course template."""
    service = CourseTemplateService(db)
    return await service.create_template(data, current_user.id)


@router.get("/course-templates", response_model=List[CourseTemplateResponse])
async def get_course_templates(
    category: Optional[str] = None,
    is_public: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get course templates."""
    service = CourseTemplateService(db)
    return await service.get_templates(category, is_public, None, limit, offset)


@router.get("/course-templates/my", response_model=List[CourseTemplateResponse])
async def get_my_templates(
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get my course templates."""
    service = CourseTemplateService(db)
    return await service.get_templates(None, None, current_user.id, limit, offset)


@router.get("/course-templates/{template_id}", response_model=CourseTemplateResponse)
async def get_course_template(
    template_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get course template."""
    service = CourseTemplateService(db)
    template = await service.get_template(template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return template


@router.patch("/course-templates/{template_id}", response_model=CourseTemplateResponse)
async def update_course_template(
    template_id: int,
    data: CourseTemplateUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Update course template."""
    service = CourseTemplateService(db)
    template = await service.update_template(template_id, data)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return template


@router.delete("/course-templates/{template_id}")
async def delete_course_template(
    template_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Delete course template."""
    service = CourseTemplateService(db)
    if not await service.delete_template(template_id):
        raise HTTPException(status_code=404, detail="Template not found")
    return {"success": True}


@router.post("/course-templates/{template_id}/create-course")
async def create_course_from_template(
    template_id: int,
    title_ru: str,
    title_tj: str,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Create course from template."""
    service = CourseTemplateService(db)
    course = await service.create_course_from_template(
        template_id, title_ru, title_tj, current_user.id
    )
    if not course:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"course_id": course.id}


@router.post("/courses/{course_id}/duplicate")
async def duplicate_course(
    course_id: int,
    new_title_ru: str,
    new_title_tj: str,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Duplicate a course."""
    service = CourseTemplateService(db)
    data = CourseDuplicateRequest(
        course_id=course_id,
        new_title_ru=new_title_ru,
        new_title_tj=new_title_tj
    )
    course = await service.duplicate_course(data, current_user.id)
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    return {"course_id": course.id}


@router.post("/courses/{course_id}/backup", response_model=CourseBackupResponse)
async def create_course_backup(
    course_id: int,
    data: CourseBackupCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Create course backup."""
    service = CourseTemplateService(db)
    data.course_id = course_id
    return await service.create_backup(data, current_user.id)


@router.get("/courses/{course_id}/backups", response_model=List[CourseBackupResponse])
async def get_course_backups(
    course_id: int,
    limit: int = 20,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Get course backups."""
    service = CourseTemplateService(db)
    return await service.get_backups(course_id, limit)


# ============================================================================
# BADGES
# ============================================================================

@router.post("/badges/templates", response_model=BadgeTemplateResponse)
async def create_badge_template(
    data: BadgeTemplateCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Create badge template."""
    service = BadgeService(db)
    return await service.create_template(data, current_user.id)


@router.get("/badges/templates", response_model=List[BadgeTemplateResponse])
async def get_badge_templates(
    is_active: Optional[bool] = True,
    course_id: Optional[int] = None,
    learning_path_id: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get badge templates."""
    service = BadgeService(db)
    return await service.get_templates(
        is_active, course_id, learning_path_id, limit, offset
    )


@router.get("/badges/templates/{template_id}", response_model=BadgeTemplateResponse)
async def get_badge_template(
    template_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get badge template."""
    service = BadgeService(db)
    template = await service.get_template(template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return template


@router.patch("/badges/templates/{template_id}", response_model=BadgeTemplateResponse)
async def update_badge_template(
    template_id: int,
    data: BadgeTemplateUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Update badge template."""
    service = BadgeService(db)
    template = await service.update_template(template_id, data)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return template


@router.delete("/badges/templates/{template_id}")
async def delete_badge_template(
    template_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Delete badge template."""
    service = BadgeService(db)
    if not await service.delete_template(template_id):
        raise HTTPException(status_code=404, detail="Template not found")
    return {"success": True}


@router.post("/badges/templates/{template_id}/issue", response_model=BadgeIssuedResponse)
async def issue_badge(
    template_id: int,
    data: BadgeIssueRequest,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Issue badge to a user."""
    service = BadgeService(db)
    badge = await service.issue_badge(
        template_id, data, current_user.id, "manual", None
    )
    if not badge:
        raise HTTPException(status_code=400, detail="Badge already issued or template inactive")
    return badge


@router.get("/badges/my", response_model=List[BadgeIssuedResponse])
async def get_my_badges(
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get my badges."""
    service = BadgeService(db)
    return await service.get_user_badges(current_user.id, False, limit, offset)


@router.get("/badges/users/{user_id}", response_model=List[BadgeIssuedResponse])
async def get_user_badges(
    user_id: int,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get user badges."""
    service = BadgeService(db)
    return await service.get_user_badges(user_id, False, limit, offset)


@router.get("/badges/{uid}/assertion.json")
async def get_badge_assertion(
    uid: str,
    db: AsyncSession = Depends(get_session)
):
    """Get OpenBadge assertion (public endpoint)."""
    service = BadgeService(db)
    badge = await service.get_issued_badge_by_uid(uid)
    if not badge or badge.revoked:
        raise HTTPException(status_code=404, detail="Badge not found")
    import json
    return json.loads(badge.assertion_json) if badge.assertion_json else {}


@router.post("/badges/{badge_id}/revoke")
async def revoke_badge(
    badge_id: int,
    reason: str,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Revoke issued badge."""
    service = BadgeService(db)
    badge = await service.revoke_badge(badge_id, reason)
    if not badge:
        raise HTTPException(status_code=404, detail="Badge not found")
    return {"success": True}


@router.patch("/badges/{badge_id}/visibility")
async def update_badge_visibility(
    badge_id: int,
    visibility: str,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Update badge visibility."""
    service = BadgeService(db)
    badge = await service.update_visibility(badge_id, current_user.id, visibility)
    if not badge:
        raise HTTPException(status_code=404, detail="Badge not found")
    return {"success": True}


@router.post("/badges/{badge_id}/share")
async def share_badge(
    badge_id: int,
    data: BadgeShareRequest,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Share badge to external platform."""
    service = BadgeService(db)
    badge = await service.share_badge(badge_id, current_user.id, data)
    if not badge:
        raise HTTPException(status_code=404, detail="Badge not found")
    return {"success": True}


# ============================================================================
# PORTFOLIO
# ============================================================================

@router.post("/portfolios", response_model=PortfolioResponse)
async def create_portfolio(
    data: PortfolioCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Create portfolio."""
    service = PortfolioService(db)
    return await service.create_portfolio(data, current_user.id)


@router.get("/portfolios/my", response_model=List[PortfolioResponse])
async def get_my_portfolios(
    limit: int = 20,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get my portfolios."""
    service = PortfolioService(db)
    return await service.get_user_portfolios(current_user.id, limit, offset)


@router.get("/portfolios/public", response_model=List[PortfolioResponse])
async def get_public_portfolios(
    limit: int = 20,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get public portfolios."""
    service = PortfolioService(db)
    return await service.get_public_portfolios(limit, offset)


@router.get("/portfolios/{portfolio_id}", response_model=PortfolioResponse)
async def get_portfolio(
    portfolio_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get portfolio."""
    service = PortfolioService(db)
    portfolio = await service.get_portfolio(portfolio_id)
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    # Check access
    if portfolio.user_id != current_user.id:
        if portfolio.visibility == "private":
            raise HTTPException(status_code=403, detail="Access denied")

    await service.increment_view_count(portfolio_id)
    return portfolio


@router.get("/portfolios/shared/{token}", response_model=PortfolioResponse)
async def get_shared_portfolio(
    token: str,
    db: AsyncSession = Depends(get_session)
):
    """Get portfolio by share token (public endpoint)."""
    service = PortfolioService(db)
    portfolio = await service.get_portfolio_by_token(token)
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found or link expired")
    await service.increment_view_count(portfolio.id)
    return portfolio


@router.patch("/portfolios/{portfolio_id}", response_model=PortfolioResponse)
async def update_portfolio(
    portfolio_id: int,
    data: PortfolioUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Update portfolio."""
    service = PortfolioService(db)
    portfolio = await service.update_portfolio(portfolio_id, current_user.id, data)
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return portfolio


@router.delete("/portfolios/{portfolio_id}")
async def delete_portfolio(
    portfolio_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Delete portfolio."""
    service = PortfolioService(db)
    if not await service.delete_portfolio(portfolio_id, current_user.id):
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return {"success": True}


@router.post("/portfolios/{portfolio_id}/set-default")
async def set_default_portfolio(
    portfolio_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Set portfolio as default."""
    service = PortfolioService(db)
    portfolio = await service.set_default(portfolio_id, current_user.id)
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return {"success": True}


@router.post("/portfolios/{portfolio_id}/share-link")
async def generate_share_link(
    portfolio_id: int,
    expires_days: Optional[int] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Generate share link for portfolio."""
    service = PortfolioService(db)
    token = await service.generate_share_token(portfolio_id, current_user.id, expires_days)
    if not token:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return {"share_token": token, "share_url": f"/portfolios/shared/{token}"}


@router.post("/portfolios/{portfolio_id}/items", response_model=PortfolioItemResponse)
async def create_portfolio_item(
    portfolio_id: int,
    data: PortfolioItemCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Create portfolio item."""
    service = PortfolioService(db)
    data.portfolio_id = portfolio_id
    item = await service.create_item(data, current_user.id)
    if not item:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return item


@router.get("/portfolios/{portfolio_id}/items", response_model=List[PortfolioItemResponse])
async def get_portfolio_items(
    portfolio_id: int,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get portfolio items."""
    service = PortfolioService(db)
    return await service.get_items(portfolio_id, limit, offset)


@router.patch("/portfolios/items/{item_id}", response_model=PortfolioItemResponse)
async def update_portfolio_item(
    item_id: int,
    data: PortfolioItemUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Update portfolio item."""
    service = PortfolioService(db)
    item = await service.update_item(item_id, current_user.id, data)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@router.delete("/portfolios/items/{item_id}")
async def delete_portfolio_item(
    item_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Delete portfolio item."""
    service = PortfolioService(db)
    if not await service.delete_item(item_id, current_user.id):
        raise HTTPException(status_code=404, detail="Item not found")
    return {"success": True}


@router.post("/portfolios/{portfolio_id}/share")
async def share_portfolio(
    portfolio_id: int,
    data: PortfolioShareRequest,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Share portfolio with user or email."""
    service = PortfolioService(db)
    share = await service.share_portfolio(portfolio_id, current_user.id, data)
    if not share:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return {"success": True}


@router.get("/portfolios/shared-with-me", response_model=List[PortfolioResponse])
async def get_shared_with_me(
    limit: int = 20,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get portfolios shared with me."""
    service = PortfolioService(db)
    shares = await service.get_shared_with_me(current_user.id, limit, offset)
    portfolios = []
    for share in shares:
        portfolio = await service.get_portfolio(share.portfolio_id)
        if portfolio:
            portfolios.append(portfolio)
    return portfolios


# ============================================================================
# 1C INTEGRATION
# ============================================================================

@router.post("/admin/integrations/1c/configs", response_model=Integration1CConfigResponse)
async def create_1c_config(
    data: Integration1CConfigCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Create 1C integration config."""
    service = Integration1CService(db)
    return await service.create_config(data, current_user.id)


@router.get("/admin/integrations/1c/configs", response_model=List[Integration1CConfigResponse])
async def get_1c_configs(
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get all 1C configs."""
    service = Integration1CService(db)
    return await service.get_configs()


@router.get("/admin/integrations/1c/configs/{config_id}", response_model=Integration1CConfigResponse)
async def get_1c_config(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get 1C config."""
    service = Integration1CService(db)
    config = await service.get_config(config_id)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return config


@router.patch("/admin/integrations/1c/configs/{config_id}", response_model=Integration1CConfigResponse)
async def update_1c_config(
    config_id: int,
    data: Integration1CConfigUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Update 1C config."""
    service = Integration1CService(db)
    config = await service.update_config(config_id, data)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return config


@router.post("/admin/integrations/1c/configs/{config_id}/test")
async def test_1c_connection(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Test 1C connection."""
    service = Integration1CService(db)
    return await service.test_connection(config_id)


@router.post("/admin/integrations/1c/configs/{config_id}/sync", response_model=Integration1CSyncLogResponse)
async def sync_1c(
    config_id: int,
    data: Integration1CSyncRequest = Integration1CSyncRequest(),
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Start 1C sync."""
    service = Integration1CService(db)
    return await service.sync(config_id, data, current_user.id)


@router.get("/admin/integrations/1c/configs/{config_id}/logs", response_model=List[Integration1CSyncLogResponse])
async def get_1c_sync_logs(
    config_id: int,
    limit: int = 50,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get 1C sync logs."""
    service = Integration1CService(db)
    return await service.get_sync_logs(config_id, limit)


# ============================================================================
# LDAP INTEGRATION
# ============================================================================

@router.post("/admin/integrations/ldap/configs", response_model=LDAPConfigResponse)
async def create_ldap_config(
    data: LDAPConfigCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Create LDAP config."""
    service = LDAPService(db)
    return await service.create_config(data, current_user.id)


@router.get("/admin/integrations/ldap/configs", response_model=List[LDAPConfigResponse])
async def get_ldap_configs(
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get all LDAP configs."""
    service = LDAPService(db)
    return await service.get_configs()


@router.get("/admin/integrations/ldap/configs/{config_id}", response_model=LDAPConfigResponse)
async def get_ldap_config(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get LDAP config."""
    service = LDAPService(db)
    config = await service.get_config(config_id)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return config


@router.patch("/admin/integrations/ldap/configs/{config_id}", response_model=LDAPConfigResponse)
async def update_ldap_config(
    config_id: int,
    data: LDAPConfigUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Update LDAP config."""
    service = LDAPService(db)
    config = await service.update_config(config_id, data)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return config


@router.post("/admin/integrations/ldap/configs/{config_id}/test", response_model=LDAPTestResponse)
async def test_ldap_connection(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Test LDAP connection."""
    service = LDAPService(db)
    return await service.test_connection(config_id)


@router.get("/admin/integrations/ldap/configs/{config_id}/preview")
async def preview_ldap_users(
    config_id: int,
    limit: int = 10,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Preview LDAP users."""
    service = LDAPService(db)
    return await service.preview_users(config_id, limit)


@router.post("/admin/integrations/ldap/configs/{config_id}/sync", response_model=LDAPSyncLogResponse)
async def sync_ldap(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Start LDAP sync."""
    service = LDAPService(db)
    return await service.sync(config_id, current_user.id)


@router.get("/admin/integrations/ldap/configs/{config_id}/logs", response_model=List[LDAPSyncLogResponse])
async def get_ldap_sync_logs(
    config_id: int,
    limit: int = 50,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get LDAP sync logs."""
    service = LDAPService(db)
    return await service.get_sync_logs(config_id, limit)


# ============================================================================
# xAPI / LEARNING RECORD STORE
# ============================================================================

@router.post("/xapi/statements", response_model=XAPIStatementResponse)
async def store_xapi_statement(
    data: XAPIStatementCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Store an xAPI statement."""
    service = XAPIService(db)
    data.user_id = current_user.id
    return await service.store_statement(data)


@router.post("/xapi/statements/batch")
async def store_xapi_statements_batch(
    statements: List[XAPIStatementCreate],
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Store multiple xAPI statements."""
    service = XAPIService(db)
    for stmt in statements:
        stmt.user_id = current_user.id
    ids = await service.store_statements_batch(statements)
    return {"statement_ids": ids}


@router.get("/xapi/statements/{statement_id}", response_model=XAPIStatementResponse)
async def get_xapi_statement(
    statement_id: str,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get xAPI statement by ID."""
    service = XAPIService(db)
    statement = await service.get_statement(statement_id)
    if not statement:
        raise HTTPException(status_code=404, detail="Statement not found")
    return statement


@router.get("/xapi/statements", response_model=List[XAPIStatementResponse])
async def query_xapi_statements(
    verb: Optional[str] = None,
    activity: Optional[str] = None,
    since: Optional[str] = None,
    until: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Query xAPI statements."""
    service = XAPIService(db)
    from datetime import datetime
    since_dt = datetime.fromisoformat(since) if since else None
    until_dt = datetime.fromisoformat(until) if until else None
    return await service.query_statements(
        verb=verb,
        activity=activity,
        since=since_dt,
        until=until_dt,
        user_id=current_user.id,
        limit=limit,
        offset=offset
    )


@router.get("/xapi/my-activity")
async def get_my_xapi_activity(
    since: Optional[str] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get my activity summary."""
    service = XAPIService(db)
    from datetime import datetime
    since_dt = datetime.fromisoformat(since) if since else None
    return await service.get_user_activity_summary(current_user.id, since_dt)


@router.get("/xapi/courses/{course_id}/activity")
async def get_course_xapi_activity(
    course_id: int,
    since: Optional[str] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Get course activity summary."""
    service = XAPIService(db)
    from datetime import datetime
    since_dt = datetime.fromisoformat(since) if since else None
    return await service.get_course_activity_summary(course_id, since_dt)


# State API
@router.put("/xapi/activities/state")
async def set_xapi_state(
    activity_id: str,
    state_id: str,
    state_data: str,
    registration: Optional[str] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Set xAPI state document."""
    service = XAPIService(db)
    import json
    agent_json = json.dumps({"account": {"name": str(current_user.id)}})
    await service.set_state(activity_id, agent_json, state_id, state_data, registration)
    return {"success": True}


@router.get("/xapi/activities/state")
async def get_xapi_state(
    activity_id: str,
    state_id: str,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get xAPI state document."""
    service = XAPIService(db)
    import json
    agent_json = json.dumps({"account": {"name": str(current_user.id)}})
    state = await service.get_state(activity_id, agent_json, state_id)
    if not state:
        raise HTTPException(status_code=404, detail="State not found")
    return {"state_data": state.state_data}


@router.delete("/xapi/activities/state")
async def delete_xapi_state(
    activity_id: str,
    state_id: str,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Delete xAPI state document."""
    service = XAPIService(db)
    import json
    agent_json = json.dumps({"account": {"name": str(current_user.id)}})
    if not await service.delete_state(activity_id, agent_json, state_id):
        raise HTTPException(status_code=404, detail="State not found")
    return {"success": True}


# ============================================================================
# LTI 1.3 INTEGRATION
# ============================================================================

@router.post("/admin/lti/tools", response_model=LTIToolResponse)
async def create_lti_tool(
    data: LTIToolCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Register LTI tool."""
    service = LTIService(db)
    return await service.create_tool(data, current_user.id)


@router.get("/admin/lti/tools", response_model=List[LTIToolResponse])
async def get_lti_tools(
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get registered LTI tools."""
    service = LTIService(db)
    from app.models.lti import LTIToolStatus
    status_enum = LTIToolStatus(status) if status else None
    return await service.get_tools(status_enum, limit, offset)


@router.get("/admin/lti/tools/{tool_id}", response_model=LTIToolResponse)
async def get_lti_tool(
    tool_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get LTI tool."""
    service = LTIService(db)
    tool = await service.get_tool(tool_id)
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    return tool


@router.patch("/admin/lti/tools/{tool_id}", response_model=LTIToolResponse)
async def update_lti_tool(
    tool_id: int,
    data: LTIToolUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Update LTI tool."""
    service = LTIService(db)
    tool = await service.update_tool(tool_id, data)
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    return tool


@router.delete("/admin/lti/tools/{tool_id}")
async def delete_lti_tool(
    tool_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Delete LTI tool."""
    service = LTIService(db)
    if not await service.delete_tool(tool_id):
        raise HTTPException(status_code=404, detail="Tool not found")
    return {"success": True}


@router.post("/admin/lti/tools/{tool_id}/deactivate")
async def deactivate_lti_tool(
    tool_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Deactivate LTI tool."""
    service = LTIService(db)
    tool = await service.deactivate_tool(tool_id)
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    return {"success": True}


@router.get("/admin/lti/tools/{tool_id}/stats")
async def get_lti_tool_stats(
    tool_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get LTI tool statistics."""
    service = LTIService(db)
    return await service.get_tool_stats(tool_id)


@router.post("/lti/launch/{tool_id}")
async def create_lti_launch(
    tool_id: int,
    course_id: Optional[int] = None,
    module_id: Optional[int] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Create LTI launch."""
    service = LTIService(db)
    launch = await service.create_launch(
        tool_id, current_user.id, course_id, module_id
    )
    return {
        "launch_id": launch.launch_id,
        "state": launch.state,
        "target_link_uri": launch.target_link_uri
    }


@router.get("/lti/launches/my", response_model=List[LTILaunchResponse])
async def get_my_lti_launches(
    tool_id: Optional[int] = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get my LTI launches."""
    service = LTIService(db)
    return await service.get_user_launches(current_user.id, tool_id, limit)


# ============================================================================
# COMPETENCY FRAMEWORK
# ============================================================================

@router.post("/competencies/frameworks", response_model=CompetencyFrameworkResponse)
async def create_competency_framework(
    data: CompetencyFrameworkCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Create competency framework."""
    service = CompetencyService(db)
    return await service.create_framework(data, current_user.id)


@router.get("/competencies/frameworks", response_model=List[CompetencyFrameworkResponse])
async def get_competency_frameworks(
    is_active: Optional[bool] = True,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get competency frameworks."""
    service = CompetencyService(db)
    return await service.get_frameworks(is_active, limit, offset)


@router.get("/competencies/frameworks/{framework_id}", response_model=CompetencyFrameworkResponse)
async def get_competency_framework(
    framework_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get competency framework."""
    service = CompetencyService(db)
    framework = await service.get_framework(framework_id)
    if not framework:
        raise HTTPException(status_code=404, detail="Framework not found")
    return framework


@router.patch("/competencies/frameworks/{framework_id}", response_model=CompetencyFrameworkResponse)
async def update_competency_framework(
    framework_id: int,
    data: CompetencyFrameworkUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Update competency framework."""
    service = CompetencyService(db)
    framework = await service.update_framework(framework_id, data)
    if not framework:
        raise HTTPException(status_code=404, detail="Framework not found")
    return framework


@router.delete("/competencies/frameworks/{framework_id}")
async def delete_competency_framework(
    framework_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Delete competency framework."""
    service = CompetencyService(db)
    if not await service.delete_framework(framework_id):
        raise HTTPException(status_code=404, detail="Framework not found")
    return {"success": True}


@router.get("/competencies/frameworks/{framework_id}/tree")
async def get_competency_tree(
    framework_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get competency tree for framework."""
    service = CompetencyService(db)
    return await service.get_competency_tree(framework_id)


@router.get("/competencies/frameworks/{framework_id}/stats")
async def get_framework_stats(
    framework_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get framework statistics."""
    service = CompetencyService(db)
    return await service.get_framework_stats(framework_id)


@router.post("/competencies", response_model=CompetencyResponse)
async def create_competency(
    data: CompetencyCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Create competency."""
    service = CompetencyService(db)
    return await service.create_competency(data, current_user.id)


@router.get("/competencies", response_model=List[CompetencyResponse])
async def get_competencies(
    framework_id: Optional[int] = None,
    parent_id: Optional[int] = None,
    limit: int = 100,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get competencies."""
    service = CompetencyService(db)
    return await service.get_competencies(framework_id, parent_id, True, limit, offset)


@router.get("/competencies/{competency_id}", response_model=CompetencyResponse)
async def get_competency(
    competency_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get competency."""
    service = CompetencyService(db)
    competency = await service.get_competency(competency_id)
    if not competency:
        raise HTTPException(status_code=404, detail="Competency not found")
    return competency


@router.patch("/competencies/{competency_id}", response_model=CompetencyResponse)
async def update_competency(
    competency_id: int,
    data: CompetencyUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Update competency."""
    service = CompetencyService(db)
    competency = await service.update_competency(competency_id, data)
    if not competency:
        raise HTTPException(status_code=404, detail="Competency not found")
    return competency


@router.delete("/competencies/{competency_id}")
async def delete_competency(
    competency_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Delete competency."""
    service = CompetencyService(db)
    if not await service.delete_competency(competency_id):
        raise HTTPException(status_code=404, detail="Competency not found")
    return {"success": True}


# User Competencies
@router.get("/competencies/my", response_model=List[UserCompetencyResponse])
async def get_my_competencies(
    framework_id: Optional[int] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get my competencies."""
    service = CompetencyService(db)
    return await service.get_user_competencies(current_user.id, framework_id)


@router.post("/competencies/users/{user_id}/assess", response_model=UserCompetencyResponse)
async def assess_user_competency(
    user_id: int,
    data: UserCompetencyAssess,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Assess user competency."""
    service = CompetencyService(db)
    data.user_id = user_id
    return await service.assess_user_competency(data, current_user.id)


@router.get("/competencies/users/{user_id}", response_model=List[UserCompetencyResponse])
async def get_user_competencies(
    user_id: int,
    framework_id: Optional[int] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get user competencies."""
    service = CompetencyService(db)
    return await service.get_user_competencies(user_id, framework_id)


@router.get("/competencies/users/{user_id}/gaps")
async def get_user_competency_gaps(
    user_id: int,
    framework_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get user competency gaps."""
    service = CompetencyService(db)
    return await service.get_user_competency_gaps(user_id, framework_id)


# Learning Plans
@router.post("/competencies/learning-plans", response_model=LearningPlanResponse)
async def create_learning_plan(
    data: LearningPlanCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Create learning plan."""
    service = CompetencyService(db)
    return await service.create_learning_plan(data, current_user.id)


@router.get("/competencies/learning-plans/my", response_model=List[LearningPlanResponse])
async def get_my_learning_plans(
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get my learning plans."""
    service = CompetencyService(db)
    return await service.get_user_learning_plans(current_user.id)


@router.get("/competencies/learning-plans/{plan_id}", response_model=LearningPlanResponse)
async def get_learning_plan(
    plan_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get learning plan."""
    service = CompetencyService(db)
    plan = await service.get_learning_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Learning plan not found")
    return plan


@router.post("/competencies/learning-plans/{plan_id}/activate")
async def activate_learning_plan(
    plan_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Activate learning plan."""
    service = CompetencyService(db)
    plan = await service.activate_learning_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Learning plan not found")
    return {"success": True}


@router.post("/competencies/learning-plans/{plan_id}/complete")
async def complete_learning_plan(
    plan_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Complete learning plan."""
    service = CompetencyService(db)
    plan = await service.complete_learning_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Learning plan not found")
    return {"success": True}


# Course-Competency Mapping
@router.post("/competencies/courses/{course_id}/map")
async def map_course_competency(
    course_id: int,
    competency_id: int,
    target_level: int,
    is_primary: bool = False,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Map course to competency."""
    service = CompetencyService(db)
    await service.map_course_to_competency(course_id, competency_id, target_level, is_primary)
    return {"success": True}


@router.get("/competencies/courses/{course_id}")
async def get_course_competencies_list(
    course_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get competencies for course."""
    service = CompetencyService(db)
    return await service.get_course_competencies(course_id)


@router.delete("/competencies/courses/{course_id}/map/{competency_id}")
async def remove_course_competency_mapping(
    course_id: int,
    competency_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Remove course-competency mapping."""
    service = CompetencyService(db)
    if not await service.remove_course_competency_mapping(course_id, competency_id):
        raise HTTPException(status_code=404, detail="Mapping not found")
    return {"success": True}


# ============================================================================
# PLAGIARISM DETECTION
# ============================================================================

@router.post("/admin/plagiarism/configs", response_model=PlagiarismConfigResponse)
async def create_plagiarism_config(
    data: PlagiarismConfigCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Create plagiarism detection config."""
    service = PlagiarismService(db)
    return await service.create_config(data, current_user.id)


@router.get("/admin/plagiarism/configs", response_model=List[PlagiarismConfigResponse])
async def get_plagiarism_configs(
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get plagiarism configs."""
    service = PlagiarismService(db)
    return await service.get_configs()


@router.get("/admin/plagiarism/configs/{config_id}", response_model=PlagiarismConfigResponse)
async def get_plagiarism_config(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get plagiarism config."""
    service = PlagiarismService(db)
    config = await service.get_config(config_id)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return config


@router.patch("/admin/plagiarism/configs/{config_id}", response_model=PlagiarismConfigResponse)
async def update_plagiarism_config(
    config_id: int,
    data: PlagiarismConfigUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Update plagiarism config."""
    service = PlagiarismService(db)
    config = await service.update_config(config_id, data)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return config


@router.post("/admin/plagiarism/configs/{config_id}/enable")
async def enable_plagiarism_config(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Enable plagiarism config."""
    service = PlagiarismService(db)
    config = await service.enable_config(config_id)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return {"success": True}


@router.post("/admin/plagiarism/configs/{config_id}/disable")
async def disable_plagiarism_config(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Disable plagiarism config."""
    service = PlagiarismService(db)
    config = await service.disable_config(config_id)
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")
    return {"success": True}


@router.post("/admin/plagiarism/configs/{config_id}/test")
async def test_plagiarism_connection(
    config_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Test plagiarism provider connection."""
    service = PlagiarismService(db)
    return await service.test_connection(config_id)


@router.post("/plagiarism/check", response_model=PlagiarismReportResponse)
async def create_plagiarism_check(
    submission_id: int,
    content: str,
    file_url: Optional[str] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Create plagiarism check for submission."""
    service = PlagiarismService(db)
    return await service.create_report(submission_id, current_user.id, content, file_url)


@router.get("/plagiarism/reports/{report_id}", response_model=PlagiarismReportResponse)
async def get_plagiarism_report(
    report_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get plagiarism report."""
    service = PlagiarismService(db)
    report = await service.get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@router.get("/plagiarism/submissions/{submission_id}/report", response_model=PlagiarismReportResponse)
async def get_submission_plagiarism_report(
    submission_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get plagiarism report for submission."""
    service = PlagiarismService(db)
    report = await service.get_submission_report(submission_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@router.get("/plagiarism/reports", response_model=List[PlagiarismReportResponse])
async def get_plagiarism_reports(
    status: Optional[str] = None,
    min_similarity: Optional[float] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Get plagiarism reports."""
    service = PlagiarismService(db)
    from app.models.plagiarism import ReportStatus
    status_enum = ReportStatus(status) if status else None
    return await service.get_reports(status_enum, min_similarity, limit, offset)


@router.get("/plagiarism/flagged", response_model=List[PlagiarismReportResponse])
async def get_flagged_plagiarism_reports(
    limit: int = 50,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Get flagged plagiarism reports (above threshold)."""
    service = PlagiarismService(db)
    return await service.get_flagged_reports(limit)


@router.get("/admin/plagiarism/stats")
async def get_plagiarism_stats(
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get plagiarism statistics."""
    service = PlagiarismService(db)
    return await service.get_stats()


# ============================================================================
# MULTI-TENANCY
# ============================================================================

@router.post("/admin/tenants", response_model=TenantResponse)
async def create_tenant(
    data: TenantCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Create tenant."""
    service = TenantService(db)
    return await service.create_tenant(data, current_user.id)


@router.get("/admin/tenants", response_model=List[TenantResponse])
async def get_tenants(
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get tenants."""
    service = TenantService(db)
    from app.models.tenants import TenantStatus
    status_enum = TenantStatus(status) if status else None
    return await service.get_tenants(status_enum, limit, offset)


@router.get("/admin/tenants/{tenant_id}", response_model=TenantResponse)
async def get_tenant(
    tenant_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get tenant."""
    service = TenantService(db)
    tenant = await service.get_tenant(tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


@router.patch("/admin/tenants/{tenant_id}", response_model=TenantResponse)
async def update_tenant(
    tenant_id: int,
    data: TenantUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Update tenant."""
    service = TenantService(db)
    tenant = await service.update_tenant(tenant_id, data)
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


@router.post("/admin/tenants/{tenant_id}/suspend")
async def suspend_tenant(
    tenant_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Suspend tenant."""
    service = TenantService(db)
    tenant = await service.suspend_tenant(tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return {"success": True}


@router.post("/admin/tenants/{tenant_id}/activate")
async def activate_tenant(
    tenant_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Activate tenant."""
    service = TenantService(db)
    tenant = await service.activate_tenant(tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return {"success": True}


@router.delete("/admin/tenants/{tenant_id}")
async def delete_tenant_endpoint(
    tenant_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Delete tenant."""
    service = TenantService(db)
    if not await service.delete_tenant(tenant_id):
        raise HTTPException(status_code=404, detail="Tenant not found")
    return {"success": True}


@router.get("/admin/tenants/{tenant_id}/usage")
async def get_tenant_usage(
    tenant_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get tenant usage statistics."""
    service = TenantService(db)
    return await service.get_usage(tenant_id)


@router.post("/admin/tenants/{tenant_id}/admins")
async def add_tenant_admin(
    tenant_id: int,
    user_id: int,
    role: str = "admin",
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Add admin to tenant."""
    service = TenantService(db)
    await service.add_admin(tenant_id, user_id, role)
    return {"success": True}


@router.delete("/admin/tenants/{tenant_id}/admins/{user_id}")
async def remove_tenant_admin(
    tenant_id: int,
    user_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Remove admin from tenant."""
    service = TenantService(db)
    if not await service.remove_admin(tenant_id, user_id):
        raise HTTPException(status_code=404, detail="Admin not found")
    return {"success": True}


@router.get("/admin/tenants/{tenant_id}/admins")
async def get_tenant_admins(
    tenant_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get tenant admins."""
    service = TenantService(db)
    return await service.get_admins(tenant_id)


@router.post("/admin/tenants/{tenant_id}/api-keys")
async def create_tenant_api_key(
    tenant_id: int,
    name: str,
    permissions: Optional[List[str]] = None,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Create API key for tenant."""
    service = TenantService(db)
    api_key = await service.create_api_key(tenant_id, name, permissions, current_user.id)
    return {"key": api_key.full_key, "key_prefix": api_key.key_prefix}


@router.get("/admin/tenants/{tenant_id}/api-keys")
async def get_tenant_api_keys(
    tenant_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get tenant API keys."""
    service = TenantService(db)
    return await service.get_api_keys(tenant_id)


@router.delete("/admin/tenants/api-keys/{key_id}")
async def revoke_tenant_api_key(
    key_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Revoke tenant API key."""
    service = TenantService(db)
    if not await service.revoke_api_key(key_id):
        raise HTTPException(status_code=404, detail="API key not found")
    return {"success": True}


@router.get("/admin/tenants/stats")
async def get_tenants_stats(
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.SYSTEM_ADMIN]))
):
    """Get multi-tenant statistics."""
    service = TenantService(db)
    return await service.get_stats()


# ============================================================================
# ACTIVITY RESTRICTIONS (CONDITIONAL ACTIVITIES)
# ============================================================================

@router.post("/modules/{module_id}/restrictions", response_model=ActivityRestrictionResponse)
async def create_activity_restriction(
    module_id: int,
    data: ActivityRestrictionCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Create activity restriction."""
    service = ActivityRestrictionService(db)
    data.module_id = module_id
    return await service.create_restriction(data, current_user.id)


@router.get("/modules/{module_id}/restrictions", response_model=List[ActivityRestrictionResponse])
async def get_module_restrictions(
    module_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get module restrictions."""
    service = ActivityRestrictionService(db)
    return await service.get_module_restrictions(module_id)


@router.get("/restrictions/{restriction_id}", response_model=ActivityRestrictionResponse)
async def get_activity_restriction(
    restriction_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get activity restriction."""
    service = ActivityRestrictionService(db)
    restriction = await service.get_restriction(restriction_id)
    if not restriction:
        raise HTTPException(status_code=404, detail="Restriction not found")
    return restriction


@router.patch("/restrictions/{restriction_id}", response_model=ActivityRestrictionResponse)
async def update_activity_restriction(
    restriction_id: int,
    data: ActivityRestrictionUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Update activity restriction."""
    service = ActivityRestrictionService(db)
    restriction = await service.update_restriction(restriction_id, data)
    if not restriction:
        raise HTTPException(status_code=404, detail="Restriction not found")
    return restriction


@router.delete("/restrictions/{restriction_id}")
async def delete_activity_restriction(
    restriction_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Delete activity restriction."""
    service = ActivityRestrictionService(db)
    if not await service.delete_restriction(restriction_id):
        raise HTTPException(status_code=404, detail="Restriction not found")
    return {"success": True}


@router.post("/restrictions/{restriction_id}/rules", response_model=ActivityRestrictionRuleResponse)
async def add_restriction_rule(
    restriction_id: int,
    data: ActivityRestrictionRuleCreate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Add rule to restriction."""
    service = ActivityRestrictionService(db)
    return await service.add_rule(restriction_id, data)


@router.get("/restrictions/{restriction_id}/rules", response_model=List[ActivityRestrictionRuleResponse])
async def get_restriction_rules(
    restriction_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Get restriction rules."""
    service = ActivityRestrictionService(db)
    return await service.get_restriction_rules(restriction_id)


@router.delete("/restrictions/rules/{rule_id}")
async def delete_restriction_rule(
    rule_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permissions([Permissions.MANAGE_COURSES]))
):
    """Delete restriction rule."""
    service = ActivityRestrictionService(db)
    if not await service.delete_rule(rule_id):
        raise HTTPException(status_code=404, detail="Rule not found")
    return {"success": True}


@router.post("/modules/{module_id}/check-access")
async def check_module_access(
    module_id: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Check if current user can access module."""
    service = ActivityRestrictionService(db)
    # Build user context (this would normally be fetched from other services)
    user_context = {
        "completed_modules": [],
        "grades": {},
        "groups": [],
        "roles": [],
        "profile": {}
    }
    return await service.check_access(module_id, current_user.id, user_context)
