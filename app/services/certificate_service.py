"""
Certificate service - business logic for certificate management.
"""

import json
import secrets
import logging
from datetime import datetime, date
from typing import Optional, List, Tuple

from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func, and_, or_, inspect, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.certificate import Certificate, CertificateTemplate
from app.models.user import User
from app.services.certificate_pdf_service import certificate_pdf_service
from app.core.storage import storage_service
from app.schemas.certificate import (
    CertificateIssueRequest,
    CertificateStats,
    CertificateType,
    CertificateTemplateCreate,
    CertificateTemplateUpdate,
    TemplateSettings,
)

logger = logging.getLogger(__name__)


class CertificateService:
    """Service for certificate management."""

    async def _get_existing_tables(self, db: AsyncSession) -> set[str]:
        """Get existing tables for schema-aware cleanup."""
        connection = await db.connection()
        return await connection.run_sync(
            lambda sync_conn: set(inspect(sync_conn).get_table_names())
        )

    @staticmethod
    def _extract_storage_key_from_url(file_url: Optional[str]) -> Optional[str]:
        """Extract storage key from a stored file URL."""
        if not file_url:
            return None

        if "certificates/" in file_url:
            return "certificates/" + file_url.split("certificates/")[-1].lstrip("/")

        parts = [part for part in file_url.split("/") if part]
        if len(parts) >= 2:
            return f"{parts[-2]}/{parts[-1]}"

        return None

    async def _delete_certificate_file(self, file_url: Optional[str]) -> None:
        """Delete stored certificate file, supporting local dev storage."""
        storage_key = self._extract_storage_key_from_url(file_url)
        if not storage_key:
            return

        if file_url and file_url.startswith("/api/v1/files/"):
            from pathlib import Path

            local_path = Path("/tmp/ilm-storage") / storage_key
            if local_path.exists():
                local_path.unlink()
            return

        deleted = await storage_service.delete_file(storage_key)
        if not deleted:
            logger.warning("Failed to delete certificate file %s", storage_key)

    @staticmethod
    def generate_certificate_number() -> str:
        """Generate unique certificate number."""
        timestamp = utc_now().strftime("%Y%m%d")
        random_part = secrets.token_hex(4).upper()
        return f"CERT-{timestamp}-{random_part}"

    @staticmethod
    def generate_verification_code() -> str:
        """Generate verification code for certificate."""
        return secrets.token_urlsafe(16)

    async def get_certificate_by_id(
        self,
        db: AsyncSession,
        certificate_id: int,
    ) -> Optional[Certificate]:
        """Get certificate by ID."""
        result = await db.execute(
            select(Certificate).where(Certificate.id == certificate_id)
        )
        return result.scalar_one_or_none()

    async def get_certificate_by_number(
        self,
        db: AsyncSession,
        certificate_number: str,
    ) -> Optional[Certificate]:
        """Get certificate by certificate number."""
        result = await db.execute(
            select(Certificate).where(
                Certificate.certificate_number == certificate_number
            )
        )
        return result.scalar_one_or_none()

    async def get_user_certificates(
        self,
        db: AsyncSession,
        user_id: int,
        certificate_type: Optional[str] = None,
        is_valid: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[Certificate], int]:
        """Get certificates for a user."""
        query = select(Certificate).where(Certificate.user_id == user_id)

        if certificate_type:
            query = query.where(Certificate.certificate_type == certificate_type)

        if is_valid is not None:
            query = query.where(Certificate.is_valid == is_valid)

        # Get total count
        count_query = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_query)).scalar() or 0

        # Get paginated results
        query = query.order_by(Certificate.issued_at.desc())
        query = query.offset(offset).limit(limit)

        result = await db.execute(query)
        certificates = result.scalars().all()

        return list(certificates), total

    async def get_all_certificates(
        self,
        db: AsyncSession,
        certificate_type: Optional[str] = None,
        is_valid: Optional[bool] = None,
        user_id: Optional[int] = None,
        issued_from: Optional[date] = None,
        issued_to: Optional[date] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[Certificate], int]:
        """Get all certificates with filters (admin)."""
        query = select(Certificate)

        conditions = []

        if certificate_type:
            conditions.append(Certificate.certificate_type == certificate_type)

        if is_valid is not None:
            conditions.append(Certificate.is_valid == is_valid)

        if user_id:
            conditions.append(Certificate.user_id == user_id)

        if issued_from:
            conditions.append(Certificate.issued_at >= datetime.combine(issued_from, datetime.min.time()))

        if issued_to:
            conditions.append(Certificate.issued_at <= datetime.combine(issued_to, datetime.max.time()))

        if search:
            search_pattern = f"%{search}%"
            conditions.append(
                or_(
                    Certificate.certificate_number.ilike(search_pattern),
                    Certificate.title_ru.ilike(search_pattern),
                    Certificate.title_tj.ilike(search_pattern),
                )
            )

        if conditions:
            query = query.where(and_(*conditions))

        # Get total count
        count_query = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_query)).scalar() or 0

        # Get paginated results
        query = query.order_by(Certificate.issued_at.desc())
        query = query.offset(offset).limit(limit)

        result = await db.execute(query)
        certificates = result.scalars().all()

        return list(certificates), total

    async def issue_certificate(
        self,
        db: AsyncSession,
        request: CertificateIssueRequest,
        generate_pdf: bool = True,
    ) -> Certificate:
        """Issue a new certificate."""
        # Generate unique number and verification code
        certificate_number = self.generate_certificate_number()
        verification_code = self.generate_verification_code()

        # Get template
        template = None
        template_id = getattr(request, 'template_id', None)
        if template_id or generate_pdf:
            template = await self._safe_get_template_for_issue(
                db=db,
                template_id=template_id,
                certificate_type=request.certificate_type.value,
            )

        # Create certificate
        certificate = Certificate(
            user_id=request.user_id,
            certificate_number=certificate_number,
            certificate_type=request.certificate_type.value,
            reference_type=request.reference_type.value,
            reference_id=request.reference_id,
            title_ru=request.title_ru,
            title_tj=request.title_tj,
            valid_until=request.valid_until,
            verification_code=verification_code,
            template_id=template.id if template else None,
            is_valid=True,
        )

        db.add(certificate)
        await db.flush()

        # Generate and upload PDF if requested
        if generate_pdf:
            await self._generate_and_upload_pdf(db, certificate, template)

        await db.commit()
        await db.refresh(certificate)

        return certificate

    async def issue_certificates_bulk(
        self,
        db: AsyncSession,
        user_ids: List[int],
        certificate_type: CertificateType,
        reference_type: str,
        reference_id: int,
        title_ru: str,
        title_tj: str,
        valid_until: Optional[date] = None,
        template_id: Optional[int] = None,
        generate_pdf: bool = True,
    ) -> Tuple[List[str], List[str]]:
        """Issue certificates to multiple users."""
        certificate_numbers = []
        errors = []

        # Get template once for all certificates
        template = None
        if template_id or generate_pdf:
            template = await self._safe_get_template_for_issue(
                db=db,
                template_id=template_id,
                certificate_type=certificate_type.value,
            )

        for user_id in user_ids:
            try:
                certificate_number = self.generate_certificate_number()
                verification_code = self.generate_verification_code()

                certificate = Certificate(
                    user_id=user_id,
                    certificate_number=certificate_number,
                    certificate_type=certificate_type.value,
                    reference_type=reference_type,
                    reference_id=reference_id,
                    title_ru=title_ru,
                    title_tj=title_tj,
                    valid_until=valid_until,
                    verification_code=verification_code,
                    template_id=template.id if template else None,
                    is_valid=True,
                )

                db.add(certificate)
                await db.flush()

                if generate_pdf:
                    await self._generate_and_upload_pdf(db, certificate, template)

                certificate_numbers.append(certificate_number)

            except Exception as e:
                logger.error(f"Failed to issue certificate for user {user_id}: {e}")
                errors.append(f"User {user_id}: {str(e)}")

        await db.commit()
        return certificate_numbers, errors

    async def _generate_and_upload_pdf(
        self,
        db: AsyncSession,
        certificate: Certificate,
        template: Optional[CertificateTemplate] = None,
    ) -> Optional[str]:
        """Generate PDF and upload to storage."""
        try:
            # Get user name
            user_result = await db.execute(
                select(User.full_name).where(User.id == certificate.user_id)
            )
            user_name = user_result.scalar_one_or_none() or "Unknown"

            # Get template if not provided
            if not template and certificate.template_id:
                template = await self.get_template_by_id(db, certificate.template_id)

            # Get template settings and background
            template_settings = None
            background_url = None
            orientation = "landscape"
            width_mm = 297
            height_mm = 210

            if template:
                template_settings = self.get_template_settings(template)
                background_url = template.background_url
                orientation = template.orientation
                width_mm = template.width_mm
                height_mm = template.height_mm

            # Generate PDF
            pdf_bytes = certificate_pdf_service.generate_certificate_pdf(
                certificate_number=certificate.certificate_number,
                user_name=user_name,
                course_title=certificate.title_ru,
                completion_date=certificate.issued_at.date(),
                valid_until=certificate.valid_until,
                verification_code=certificate.verification_code,
                certificate_type=certificate.certificate_type,
                background_url=background_url,
                template_settings=template_settings,
                orientation=orientation,
                width_mm=width_mm,
                height_mm=height_mm,
            )

            # Upload to storage
            filename = f"certificates/{certificate.certificate_number}.pdf"
            pdf_url = await storage_service.upload_bytes(
                pdf_bytes,
                filename,
                content_type="application/pdf",
            )

            # Update certificate with PDF URL
            certificate.pdf_url = pdf_url
            await db.flush()

            return pdf_url

        except Exception as e:
            logger.error(f"Failed to generate PDF for certificate {certificate.certificate_number}: {e}")
            return None

    async def regenerate_pdf(
        self,
        db: AsyncSession,
        certificate_id: int,
        template_id: Optional[int] = None,
    ) -> Optional[str]:
        """Regenerate PDF for a certificate."""
        certificate = await self.get_certificate_by_id(db, certificate_id)
        if not certificate:
            return None

        # Get template
        template = None
        if template_id:
            template = await self.get_template_by_id(db, template_id)
            if template:
                certificate.template_id = template.id
        elif certificate.template_id:
            template = await self.get_template_by_id(db, certificate.template_id)

        pdf_url = await self._generate_and_upload_pdf(db, certificate, template)
        await db.commit()
        return pdf_url

    async def revoke_certificate(
        self,
        db: AsyncSession,
        certificate_id: int,
        reason: Optional[str] = None,
    ) -> Optional[Certificate]:
        """Revoke a certificate."""
        certificate = await self.get_certificate_by_id(db, certificate_id)
        if not certificate:
            return None

        certificate.is_valid = False
        await db.commit()
        await db.refresh(certificate)

        return certificate

    async def delete_certificate(
        self,
        db: AsyncSession,
        certificate_id: int,
    ) -> bool:
        """Delete a certificate and its dependent records."""
        certificate = await self.get_certificate_by_id(db, certificate_id)
        if not certificate:
            return False

        pdf_url = certificate.pdf_url
        existing_tables = await self._get_existing_tables(db)

        cleanup_steps = [
            (
                {"certificate_share_views", "certificate_shares"},
                """
                DELETE FROM certificate_share_views
                WHERE share_id IN (
                    SELECT id FROM certificate_shares WHERE certificate_id = :certificate_id
                )
                """,
            ),
            (
                {"certificate_shares"},
                "DELETE FROM certificate_shares WHERE certificate_id = :certificate_id",
            ),
            (
                {"certificate_renewal_requests"},
                """
                DELETE FROM certificate_renewal_requests
                WHERE certificate_id = :certificate_id OR new_certificate_id = :certificate_id
                """,
            ),
            (
                {"showcase_certificates"},
                "DELETE FROM showcase_certificates WHERE certificate_id = :certificate_id",
            ),
            (
                {"certificate_group_memberships"},
                "DELETE FROM certificate_group_memberships WHERE certificate_id = :certificate_id",
            ),
            (
                {"certificate_expiry_notifications"},
                "DELETE FROM certificate_expiry_notifications WHERE certificate_id = :certificate_id",
            ),
            (
                {"linkedin_certificate_posts"},
                "DELETE FROM linkedin_certificate_posts WHERE certificate_id = :certificate_id",
            ),
            (
                {"portfolio_items"},
                """
                DELETE FROM portfolio_items
                WHERE source_type = 'certificate' AND source_id = :certificate_id
                """,
            ),
        ]

        for required_tables, statement in cleanup_steps:
            if required_tables.issubset(existing_tables):
                await db.execute(text(statement), {"certificate_id": certificate_id})

        await db.delete(certificate)
        await db.commit()

        if pdf_url:
            try:
                await self._delete_certificate_file(pdf_url)
            except Exception:
                logger.exception(
                    "Failed to delete certificate file for certificate %s",
                    certificate_id,
                )

        return True

    async def verify_certificate(
        self,
        db: AsyncSession,
        certificate_number: str,
        verification_code: Optional[str] = None,
    ) -> dict:
        """Verify a certificate and return verification result."""
        certificate = await self.get_certificate_by_number(db, certificate_number)

        if not certificate:
            return {
                "is_valid": False,
                "certificate_number": certificate_number,
                "holder_name": "",
                "title_ru": "",
                "title_tj": "",
                "certificate_type": "",
                "issued_at": None,
                "valid_until": None,
                "issuer": "Paykar",
                "verification_message": "Сертификат не найден / Certificate not found",
            }

        # Get user name
        user_result = await db.execute(
            select(User.full_name).where(User.id == certificate.user_id)
        )
        holder_name = user_result.scalar_one_or_none() or "Unknown"

        # Check if expired
        is_expired = False
        if certificate.valid_until and certificate.valid_until < date.today():
            is_expired = True

        # Determine validity
        is_valid = certificate.is_valid and not is_expired

        # Build verification message
        if not certificate.is_valid:
            message = "Сертификат отозван / Certificate has been revoked"
        elif is_expired:
            message = f"Сертификат истёк {certificate.valid_until} / Certificate expired on {certificate.valid_until}"
        else:
            message = "Сертификат действителен / Certificate is valid"

        return {
            "is_valid": is_valid,
            "certificate_number": certificate.certificate_number,
            "holder_name": holder_name,
            "title_ru": certificate.title_ru,
            "title_tj": certificate.title_tj,
            "certificate_type": certificate.certificate_type,
            "issued_at": certificate.issued_at,
            "valid_until": certificate.valid_until,
            "issuer": "Paykar",
            "verification_message": message,
        }

    async def get_statistics(self, db: AsyncSession) -> CertificateStats:
        """Get certificate statistics."""
        today = date.today()

        # Total issued
        total_result = await db.execute(select(func.count(Certificate.id)))
        total_issued = total_result.scalar() or 0

        # Valid certificates (not revoked and not expired)
        valid_result = await db.execute(
            select(func.count(Certificate.id)).where(
                and_(
                    Certificate.is_valid == True,
                    or_(
                        Certificate.valid_until.is_(None),
                        Certificate.valid_until >= today,
                    ),
                )
            )
        )
        total_valid = valid_result.scalar() or 0

        # Expired
        expired_result = await db.execute(
            select(func.count(Certificate.id)).where(
                and_(
                    Certificate.valid_until.isnot(None),
                    Certificate.valid_until < today,
                )
            )
        )
        total_expired = expired_result.scalar() or 0

        # Revoked
        revoked_result = await db.execute(
            select(func.count(Certificate.id)).where(Certificate.is_valid == False)
        )
        total_revoked = revoked_result.scalar() or 0

        # By type
        type_result = await db.execute(
            select(
                Certificate.certificate_type,
                func.count(Certificate.id),
            ).group_by(Certificate.certificate_type)
        )
        by_type = {row[0]: row[1] for row in type_result.all()}

        # Last 30 days
        from datetime import timedelta

        thirty_days_ago = utc_now() - timedelta(days=30)
        last_30_result = await db.execute(
            select(func.count(Certificate.id)).where(
                Certificate.issued_at >= thirty_days_ago
            )
        )
        issued_last_30_days = last_30_result.scalar() or 0

        # Last 7 days
        seven_days_ago = utc_now() - timedelta(days=7)
        last_7_result = await db.execute(
            select(func.count(Certificate.id)).where(
                Certificate.issued_at >= seven_days_ago
            )
        )
        issued_last_7_days = last_7_result.scalar() or 0

        return CertificateStats(
            total_issued=total_issued,
            total_valid=total_valid,
            total_expired=total_expired,
            total_revoked=total_revoked,
            by_type=by_type,
            issued_last_30_days=issued_last_30_days,
            issued_last_7_days=issued_last_7_days,
        )

    async def get_certificate_pdf(
        self,
        db: AsyncSession,
        certificate_id: int,
    ) -> Optional[bytes]:
        """Get or generate PDF for certificate."""
        certificate = await self.get_certificate_by_id(db, certificate_id)
        if not certificate:
            return None

        # If PDF URL exists, try to get from storage
        if certificate.pdf_url:
            try:
                # Extract storage key from URL
                storage_key = self._extract_storage_key_from_url(certificate.pdf_url)
                if storage_key:
                    pdf_bytes = await storage_service.download_bytes(storage_key)
                    if pdf_bytes:
                        return pdf_bytes
            except Exception as e:
                logger.warning(f"Failed to download existing PDF: {e}")

        # Generate PDF on the fly
        user_result = await db.execute(
            select(User.full_name).where(User.id == certificate.user_id)
        )
        user_name = user_result.scalar_one_or_none() or "Unknown"

        # Get template
        template = None
        template_settings = None
        background_url = None
        orientation = "landscape"
        width_mm = 297
        height_mm = 210

        if certificate.template_id:
            template = await self.get_template_by_id(db, certificate.template_id)
            if template:
                template_settings = self.get_template_settings(template)
                background_url = template.background_url
                orientation = template.orientation
                width_mm = template.width_mm
                height_mm = template.height_mm

        try:
            pdf_bytes = certificate_pdf_service.generate_certificate_pdf(
                certificate_number=certificate.certificate_number,
                user_name=user_name,
                course_title=certificate.title_ru,
                completion_date=certificate.issued_at.date(),
                valid_until=certificate.valid_until,
                verification_code=certificate.verification_code,
                certificate_type=certificate.certificate_type,
                background_url=background_url,
                template_settings=template_settings,
                orientation=orientation,
                width_mm=width_mm,
                height_mm=height_mm,
            )
            return pdf_bytes
        except Exception as e:
            logger.error(f"Failed to generate PDF: {e}")
            return None


    # ============ Template Management ============

    async def create_template(
        self,
        db: AsyncSession,
        data: CertificateTemplateCreate,
        created_by: int,
    ) -> CertificateTemplate:
        """Create a new certificate template."""
        settings_json = None
        if data.settings:
            settings_json = json.dumps(data.settings.model_dump())

        template = CertificateTemplate(
            name_ru=data.name_ru,
            name_tj=data.name_tj,
            description_ru=data.description_ru,
            description_tj=data.description_tj,
            template_type=data.template_type.value,
            orientation=data.orientation.value,
            width_mm=data.width_mm,
            height_mm=data.height_mm,
            settings_json=settings_json,
            is_default=data.is_default,
            created_by=created_by,
        )

        # If this is set as default, unset other defaults of same type
        if data.is_default:
            await db.execute(
                CertificateTemplate.__table__.update()
                .where(
                    and_(
                        CertificateTemplate.template_type == data.template_type.value,
                        CertificateTemplate.is_default == True,
                    )
                )
                .values(is_default=False)
            )

        db.add(template)
        await db.commit()
        await db.refresh(template)

        return template

    async def get_template_by_id(
        self,
        db: AsyncSession,
        template_id: int,
    ) -> Optional[CertificateTemplate]:
        """Get template by ID."""
        result = await db.execute(
            select(CertificateTemplate).where(CertificateTemplate.id == template_id)
        )
        return result.scalar_one_or_none()

    async def get_templates(
        self,
        db: AsyncSession,
        template_type: Optional[str] = None,
        is_active: Optional[bool] = True,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[CertificateTemplate], int]:
        """Get all templates with filters."""
        query = select(CertificateTemplate)

        conditions = []
        if template_type:
            conditions.append(CertificateTemplate.template_type == template_type)
        if is_active is not None:
            conditions.append(CertificateTemplate.is_active == is_active)

        if conditions:
            query = query.where(and_(*conditions))

        # Count
        count_query = select(func.count()).select_from(query.subquery())
        total = (await db.execute(count_query)).scalar() or 0

        # Results
        query = query.order_by(
            CertificateTemplate.is_default.desc(),
            CertificateTemplate.name_ru
        )
        query = query.offset(offset).limit(limit)

        result = await db.execute(query)
        templates = list(result.scalars().all())

        return templates, total

    async def get_default_template(
        self,
        db: AsyncSession,
        template_type: str,
    ) -> Optional[CertificateTemplate]:
        """Get default template for a type."""
        result = await db.execute(
            select(CertificateTemplate).where(
                and_(
                    CertificateTemplate.template_type == template_type,
                    CertificateTemplate.is_default == True,
                    CertificateTemplate.is_active == True,
                )
            )
        )
        return result.scalar_one_or_none()

    async def update_template(
        self,
        db: AsyncSession,
        template_id: int,
        data: CertificateTemplateUpdate,
        updated_by: int,
    ) -> Optional[CertificateTemplate]:
        """Update a template."""
        template = await self.get_template_by_id(db, template_id)
        if not template:
            return None

        update_data = data.model_dump(exclude_unset=True)

        # Handle settings
        if "settings" in update_data and update_data["settings"]:
            update_data["settings_json"] = json.dumps(update_data.pop("settings"))
        elif "settings" in update_data:
            update_data.pop("settings")

        # Handle enums
        if "template_type" in update_data and update_data["template_type"]:
            update_data["template_type"] = update_data["template_type"].value
        if "orientation" in update_data and update_data["orientation"]:
            update_data["orientation"] = update_data["orientation"].value

        # If setting as default, unset others
        if update_data.get("is_default"):
            await db.execute(
                CertificateTemplate.__table__.update()
                .where(
                    and_(
                        CertificateTemplate.template_type == template.template_type,
                        CertificateTemplate.is_default == True,
                        CertificateTemplate.id != template_id,
                    )
                )
                .values(is_default=False)
            )

        for key, value in update_data.items():
            setattr(template, key, value)

        template.updated_by = updated_by
        template.updated_at = utc_now()

        await db.commit()
        await db.refresh(template)

        return template

    async def upload_template_background(
        self,
        db: AsyncSession,
        template_id: int,
        file_content: bytes,
        filename: str,
        content_type: str,
        updated_by: int,
    ) -> Optional[CertificateTemplate]:
        """Upload background image for template."""
        template = await self.get_template_by_id(db, template_id)
        if not template:
            return None

        # Delete old background if exists
        if template.background_storage_key:
            try:
                await storage_service.delete_file(template.background_storage_key)
            except Exception as e:
                logger.warning(f"Failed to delete old background: {e}")

        # Upload new background
        import uuid
        ext = filename.rsplit(".", 1)[-1] if "." in filename else "png"
        storage_key = f"certificate-templates/{template_id}/{uuid.uuid4().hex}.{ext}"

        try:
            background_url = await storage_service.upload_file(
                file_content,
                storage_key,
                content_type,
            )

            template.background_url = background_url
            template.background_storage_key = storage_key
            template.updated_by = updated_by
            template.updated_at = utc_now()

            await db.commit()
            await db.refresh(template)

            return template

        except Exception as e:
            logger.error(f"Failed to upload template background: {e}")
            raise RuntimeError(f"Failed to upload background: {e}")

    async def delete_template(
        self,
        db: AsyncSession,
        template_id: int,
    ) -> bool:
        """Delete a template (soft delete - deactivate)."""
        template = await self.get_template_by_id(db, template_id)
        if not template:
            return False

        template.is_active = False
        template.updated_at = utc_now()

        await db.commit()
        return True

    async def get_template_for_certificate(
        self,
        db: AsyncSession,
        template_id: Optional[int],
        certificate_type: str,
    ) -> Optional[CertificateTemplate]:
        """Get template for certificate - by ID or default for type."""
        if template_id:
            template = await self.get_template_by_id(db, template_id)
            if template and template.is_active:
                return template

        # Fallback to default for type
        return await self.get_default_template(db, certificate_type)

    async def _safe_get_template_for_issue(
        self,
        db: AsyncSession,
        template_id: Optional[int],
        certificate_type: str,
    ) -> Optional[CertificateTemplate]:
        """Best-effort template lookup for issuance flows."""
        try:
            return await self.get_template_for_certificate(db, template_id, certificate_type)
        except Exception as exc:
            await db.rollback()
            logger.warning(
                "Certificate template lookup failed for type %s, falling back to default rendering: %s",
                certificate_type,
                exc,
            )
            return None

    def get_template_settings(self, template: CertificateTemplate) -> Optional[dict]:
        """Parse template settings from JSON."""
        if template.settings_json:
            try:
                return json.loads(template.settings_json)
            except json.JSONDecodeError:
                return None
        return None


# Global service instance
certificate_service = CertificateService()
