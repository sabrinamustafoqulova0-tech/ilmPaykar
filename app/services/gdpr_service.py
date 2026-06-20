"""
GDPR Service - data export, deletion, and consent management.
"""

import json
import hashlib
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, and_, or_

from app.models.gdpr import (
    GDPRRequest, UserConsent, DataRetentionPolicy, DataProcessingLog,
    AnonymizedUserData, GDPRRequestType, GDPRRequestStatus, ConsentType
)
from app.models.user import User
from app.models.learning_path import Enrollment
from app.models.quiz import QuizAttempt
from app.models.gamification import UserPoints, PointTransaction, UserAchievement
from app.models.notifications import Notification
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)

# GDPR deadline: 30 days to process requests
GDPR_DEADLINE_DAYS = 30


class GDPRService:
    """Service for GDPR compliance operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Data Requests ============

    async def create_request(
        self,
        user_id: int,
        request_type: GDPRRequestType,
        reason: Optional[str] = None,
        specific_data: Optional[Dict] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> GDPRRequest:
        """Create GDPR data request."""
        deadline = utc_now() + timedelta(days=GDPR_DEADLINE_DAYS)

        request = GDPRRequest(
            user_id=user_id,
            request_type=request_type,
            reason=reason,
            specific_data=json.dumps(specific_data) if specific_data else None,
            deadline_at=deadline,
            ip_address=ip_address,
            user_agent=user_agent
        )
        self.session.add(request)
        await self.session.commit()
        await self.session.refresh(request)

        # Log the request
        await self._log_processing(
            action="request_created",
            data_category="gdpr_request",
            affected_user_id=user_id,
            gdpr_request_id=request.id,
            details={"request_type": request_type.value}
        )

        return request

    async def get_request(self, request_id: int) -> Optional[GDPRRequest]:
        """Get GDPR request by ID."""
        result = await self.session.execute(
            select(GDPRRequest).where(GDPRRequest.id == request_id)
        )
        return result.scalar_one_or_none()

    async def get_user_requests(
        self,
        user_id: int,
        skip: int = 0,
        limit: int = 20
    ) -> List[GDPRRequest]:
        """Get all requests for user."""
        result = await self.session.execute(
            select(GDPRRequest)
            .where(GDPRRequest.user_id == user_id)
            .order_by(GDPRRequest.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_pending_requests(
        self,
        skip: int = 0,
        limit: int = 50
    ) -> List[GDPRRequest]:
        """Get pending GDPR requests for admin review."""
        result = await self.session.execute(
            select(GDPRRequest)
            .where(GDPRRequest.status.in_([
                GDPRRequestStatus.PENDING,
                GDPRRequestStatus.IN_PROGRESS
            ]))
            .order_by(GDPRRequest.deadline_at)
            .offset(skip)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def assign_request(
        self,
        request_id: int,
        assigned_to: int
    ) -> Optional[GDPRRequest]:
        """Assign request to admin for processing."""
        request = await self.get_request(request_id)
        if not request:
            return None

        request.assigned_to = assigned_to
        request.status = GDPRRequestStatus.IN_PROGRESS
        request.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(request)
        return request

    async def verify_identity(
        self,
        request_id: int,
        verified_by: int,
        verification_method: str
    ) -> Optional[GDPRRequest]:
        """Mark identity as verified for GDPR request."""
        request = await self.get_request(request_id)
        if not request:
            return None

        request.verified_identity = True
        request.verification_method = verification_method
        request.verified_at = utc_now()
        request.verified_by = verified_by
        request.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(request)
        return request

    # ============ Data Export ============

    async def export_user_data(
        self,
        request_id: int,
        performed_by: int
    ) -> Dict:
        """Export all user data for GDPR data portability."""
        request = await self.get_request(request_id)
        if not request:
            raise ValueError("Request not found")

        if not request.verified_identity:
            raise ValueError("Identity not verified")

        user_id = request.user_id

        # Collect all user data
        data = {
            "export_date": utc_now().isoformat(),
            "request_id": request_id,
            "user": await self._export_user_profile(user_id),
            "consents": await self._export_consents(user_id),
            "enrollments": await self._export_enrollments(user_id),
            "quiz_attempts": await self._export_quiz_attempts(user_id),
            "gamification": await self._export_gamification(user_id),
            "notifications": await self._export_notifications(user_id),
        }

        # Log the export
        await self._log_processing(
            action="export",
            data_category="all_user_data",
            affected_user_id=user_id,
            performed_by=performed_by,
            gdpr_request_id=request_id,
            details={"tables_exported": list(data.keys())}
        )

        # Update request status
        request.status = GDPRRequestStatus.COMPLETED
        request.processed_at = utc_now()
        request.updated_at = utc_now()

        await self.session.commit()

        return data

    async def _export_user_profile(self, user_id: int) -> Optional[Dict]:
        """Export user profile data."""
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        if not user:
            return None

        return {
            "id": user.id,
            "phone": user.phone,
            "full_name": user.full_name,
            "email": user.email,
            "store_id": user.store_id,
            "created_at": user.created_at.isoformat() if user.created_at else None,
        }

    async def _export_consents(self, user_id: int) -> List[Dict]:
        """Export user consent records."""
        result = await self.session.execute(
            select(UserConsent).where(UserConsent.user_id == user_id)
        )
        consents = result.scalars().all()
        return [
            {
                "type": c.consent_type.value,
                "granted": c.granted,
                "granted_at": c.granted_at.isoformat() if c.granted_at else None,
                "revoked_at": c.revoked_at.isoformat() if c.revoked_at else None,
            }
            for c in consents
        ]

    async def _export_enrollments(self, user_id: int) -> List[Dict]:
        """Export enrollment data."""
        result = await self.session.execute(
            select(Enrollment).where(Enrollment.user_id == user_id)
        )
        enrollments = result.scalars().all()
        return [
            {
                "course_id": e.course_id,
                "status": e.status,
                "progress": e.progress,
                "enrolled_at": e.enrolled_at.isoformat() if e.enrolled_at else None,
                "completed_at": e.completed_at.isoformat() if e.completed_at else None,
            }
            for e in enrollments
        ]

    async def _export_quiz_attempts(self, user_id: int) -> List[Dict]:
        """Export quiz attempt data."""
        result = await self.session.execute(
            select(QuizAttempt).where(QuizAttempt.user_id == user_id)
        )
        attempts = result.scalars().all()
        return [
            {
                "quiz_id": a.quiz_id,
                "score": a.score,
                "passed": a.passed,
                "started_at": a.started_at.isoformat() if a.started_at else None,
                "finished_at": a.finished_at.isoformat() if a.finished_at else None,
            }
            for a in attempts
        ]

    async def _export_gamification(self, user_id: int) -> Dict:
        """Export gamification data."""
        # Points
        points_result = await self.session.execute(
            select(UserPoints).where(UserPoints.user_id == user_id)
        )
        points = points_result.scalar_one_or_none()

        # Transactions
        trans_result = await self.session.execute(
            select(PointTransaction)
            .where(PointTransaction.user_id == user_id)
            .limit(1000)
        )
        transactions = trans_result.scalars().all()

        # Achievements
        ach_result = await self.session.execute(
            select(UserAchievement).where(UserAchievement.user_id == user_id)
        )
        achievements = ach_result.scalars().all()

        return {
            "points": {
                "total_earned": points.total_earned if points else 0,
                "current_balance": points.current_balance if points else 0,
            },
            "transactions": [
                {
                    "type": t.transaction_type.value if hasattr(t.transaction_type, 'value') else t.transaction_type,
                    "points": t.points,
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                }
                for t in transactions
            ],
            "achievements": [
                {
                    "achievement_id": a.achievement_id,
                    "earned_at": a.earned_at.isoformat() if a.earned_at else None,
                }
                for a in achievements
            ]
        }

    async def _export_notifications(self, user_id: int) -> List[Dict]:
        """Export notification data."""
        result = await self.session.execute(
            select(Notification)
            .where(Notification.user_id == user_id)
            .limit(1000)
        )
        notifications = result.scalars().all()
        return [
            {
                "type": n.notification_type.value if hasattr(n.notification_type, 'value') else n.notification_type,
                "title": n.title_ru,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in notifications
        ]

    # ============ Data Deletion ============

    async def delete_user_data(
        self,
        request_id: int,
        performed_by: int
    ) -> Dict:
        """Delete/anonymize user data for GDPR right to be forgotten."""
        request = await self.get_request(request_id)
        if not request:
            raise ValueError("Request not found")

        if not request.verified_identity:
            raise ValueError("Identity not verified")

        user_id = request.user_id

        # Get user for anonymization
        user_result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = user_result.scalar_one_or_none()
        if not user:
            raise ValueError("User not found")

        # Create anonymized record
        user_hash = hashlib.sha256(str(user_id).encode()).hexdigest()

        # Calculate aggregated stats before deletion
        points_result = await self.session.execute(
            select(UserPoints).where(UserPoints.user_id == user_id)
        )
        points = points_result.scalar_one_or_none()

        enrollments_result = await self.session.execute(
            select(func.count(Enrollment.id))
            .where(Enrollment.user_id == user_id, Enrollment.status == "completed")
        )
        completed_courses = enrollments_result.scalar() or 0

        anonymized = AnonymizedUserData(
            original_user_hash=user_hash,
            store_id=user.store_id,
            role_category="learner",
            total_courses_completed=completed_courses,
            total_learning_hours=0,  # Would calculate from progress
            average_quiz_score=None,
            deletion_reason=request.reason
        )
        self.session.add(anonymized)

        # Delete user data from various tables
        deleted_records = {}

        # Delete notifications
        notif_result = await self.session.execute(
            select(Notification).where(Notification.user_id == user_id)
        )
        notifications = notif_result.scalars().all()
        for n in notifications:
            await self.session.delete(n)
        deleted_records["notifications"] = len(notifications)

        # Delete point transactions
        trans_result = await self.session.execute(
            select(PointTransaction).where(PointTransaction.user_id == user_id)
        )
        transactions = trans_result.scalars().all()
        for t in transactions:
            await self.session.delete(t)
        deleted_records["point_transactions"] = len(transactions)

        # Delete user points
        if points:
            await self.session.delete(points)
            deleted_records["user_points"] = 1

        # Delete achievements
        ach_result = await self.session.execute(
            select(UserAchievement).where(UserAchievement.user_id == user_id)
        )
        achievements = ach_result.scalars().all()
        for a in achievements:
            await self.session.delete(a)
        deleted_records["achievements"] = len(achievements)

        # Anonymize user record (keep for foreign key integrity)
        user.phone = f"deleted_{user_hash[:16]}"
        user.full_name = "Deleted User"
        user.email = None
        user.is_active = False
        user.updated_at = utc_now()

        # Delete consents
        consent_result = await self.session.execute(
            select(UserConsent).where(UserConsent.user_id == user_id)
        )
        consents = consent_result.scalars().all()
        for c in consents:
            await self.session.delete(c)
        deleted_records["consents"] = len(consents)

        # Log the deletion
        await self._log_processing(
            action="delete",
            data_category="all_user_data",
            affected_user_id=user_id,
            performed_by=performed_by,
            gdpr_request_id=request_id,
            details={"records_deleted": deleted_records}
        )

        # Update request
        request.status = GDPRRequestStatus.COMPLETED
        request.processed_at = utc_now()
        request.result_notes = json.dumps(deleted_records)
        request.updated_at = utc_now()

        await self.session.commit()

        return {
            "status": "completed",
            "anonymized_hash": user_hash,
            "records_deleted": deleted_records
        }

    # ============ Consent Management ============

    async def get_user_consents(self, user_id: int) -> List[UserConsent]:
        """Get all consents for user."""
        result = await self.session.execute(
            select(UserConsent).where(UserConsent.user_id == user_id)
        )
        return list(result.scalars().all())

    async def get_consent(
        self,
        user_id: int,
        consent_type: ConsentType
    ) -> Optional[UserConsent]:
        """Get specific consent for user."""
        result = await self.session.execute(
            select(UserConsent).where(
                UserConsent.user_id == user_id,
                UserConsent.consent_type == consent_type
            )
        )
        return result.scalar_one_or_none()

    async def grant_consent(
        self,
        user_id: int,
        consent_type: ConsentType,
        version: str = "1.0",
        consent_text: Optional[str] = None,
        source: str = "web",
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> UserConsent:
        """Grant user consent."""
        consent = await self.get_consent(user_id, consent_type)

        if consent:
            consent.granted = True
            consent.version = version
            consent.consent_text = consent_text
            consent.granted_at = utc_now()
            consent.revoked_at = None
            consent.source = source
            consent.ip_address = ip_address
            consent.user_agent = user_agent
            consent.updated_at = utc_now()
        else:
            consent = UserConsent(
                user_id=user_id,
                consent_type=consent_type,
                granted=True,
                version=version,
                consent_text=consent_text,
                granted_at=utc_now(),
                source=source,
                ip_address=ip_address,
                user_agent=user_agent
            )
            self.session.add(consent)

        await self._log_processing(
            action="consent_granted",
            data_category="consent",
            affected_user_id=user_id,
            details={"consent_type": consent_type.value, "version": version}
        )

        await self.session.commit()
        await self.session.refresh(consent)
        return consent

    async def revoke_consent(
        self,
        user_id: int,
        consent_type: ConsentType
    ) -> Optional[UserConsent]:
        """Revoke user consent."""
        consent = await self.get_consent(user_id, consent_type)
        if not consent:
            return None

        consent.granted = False
        consent.revoked_at = utc_now()
        consent.updated_at = utc_now()

        await self._log_processing(
            action="consent_revoked",
            data_category="consent",
            affected_user_id=user_id,
            details={"consent_type": consent_type.value}
        )

        await self.session.commit()
        await self.session.refresh(consent)
        return consent

    async def check_consent(
        self,
        user_id: int,
        consent_type: ConsentType
    ) -> bool:
        """Check if user has granted specific consent."""
        consent = await self.get_consent(user_id, consent_type)
        return consent is not None and consent.granted

    # ============ Data Retention ============

    async def get_retention_policies(self) -> List[DataRetentionPolicy]:
        """Get all data retention policies."""
        result = await self.session.execute(
            select(DataRetentionPolicy)
            .where(DataRetentionPolicy.is_active == True)
            .order_by(DataRetentionPolicy.data_category)
        )
        return list(result.scalars().all())

    async def create_retention_policy(
        self,
        name: str,
        data_category: str,
        retention_days: int,
        action: str = "anonymize",
        table_name: Optional[str] = None,
        is_automated: bool = False
    ) -> DataRetentionPolicy:
        """Create data retention policy."""
        policy = DataRetentionPolicy(
            name=name,
            data_category=data_category,
            table_name=table_name,
            retention_days=retention_days,
            action=action,
            is_automated=is_automated
        )
        self.session.add(policy)
        await self.session.commit()
        await self.session.refresh(policy)
        return policy

    async def run_retention_policy(self, policy_id: int) -> Dict:
        """Run a retention policy (delete/anonymize old data)."""
        policy_result = await self.session.execute(
            select(DataRetentionPolicy)
            .where(DataRetentionPolicy.id == policy_id)
        )
        policy = policy_result.scalar_one_or_none()
        if not policy:
            raise ValueError("Policy not found")

        cutoff_date = utc_now() - timedelta(days=policy.retention_days)
        records_affected = 0

        # Implementation would depend on specific data category
        # This is a placeholder for the pattern

        policy.last_run_at = utc_now()
        policy.next_run_at = utc_now() + timedelta(days=7)

        await self._log_processing(
            action=policy.action,
            data_category=policy.data_category,
            performed_by_system=True,
            details={
                "policy_id": policy_id,
                "cutoff_date": cutoff_date.isoformat(),
                "records_affected": records_affected
            }
        )

        await self.session.commit()

        return {
            "policy_id": policy_id,
            "records_affected": records_affected,
            "next_run_at": policy.next_run_at.isoformat()
        }

    # ============ Processing Log ============

    async def _log_processing(
        self,
        action: str,
        data_category: str,
        affected_user_id: Optional[int] = None,
        performed_by: Optional[int] = None,
        performed_by_system: bool = False,
        gdpr_request_id: Optional[int] = None,
        records_affected: int = 0,
        details: Optional[Dict] = None,
        legal_basis: Optional[str] = None
    ):
        """Log data processing activity."""
        log = DataProcessingLog(
            action=action,
            data_category=data_category,
            affected_user_id=affected_user_id,
            performed_by=performed_by,
            performed_by_system=performed_by_system,
            gdpr_request_id=gdpr_request_id,
            records_affected=records_affected,
            details_json=json.dumps(details) if details else None,
            legal_basis=legal_basis
        )
        self.session.add(log)

    async def get_processing_logs(
        self,
        user_id: Optional[int] = None,
        action: Optional[str] = None,
        skip: int = 0,
        limit: int = 100
    ) -> List[DataProcessingLog]:
        """Get processing logs for audit."""
        query = select(DataProcessingLog)

        if user_id:
            query = query.where(DataProcessingLog.affected_user_id == user_id)
        if action:
            query = query.where(DataProcessingLog.action == action)

        query = query.order_by(DataProcessingLog.created_at.desc())
        query = query.offset(skip).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    # ============ Statistics ============

    async def get_stats(self) -> Dict:
        """Get GDPR compliance statistics."""
        # Pending requests
        pending = await self.session.execute(
            select(func.count(GDPRRequest.id))
            .where(GDPRRequest.status == GDPRRequestStatus.PENDING)
        )
        pending_count = pending.scalar() or 0

        # Overdue requests
        overdue = await self.session.execute(
            select(func.count(GDPRRequest.id))
            .where(
                GDPRRequest.status.in_([
                    GDPRRequestStatus.PENDING,
                    GDPRRequestStatus.IN_PROGRESS
                ]),
                GDPRRequest.deadline_at < utc_now()
            )
        )
        overdue_count = overdue.scalar() or 0

        # Completed this month
        month_start = utc_now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        completed = await self.session.execute(
            select(func.count(GDPRRequest.id))
            .where(
                GDPRRequest.status == GDPRRequestStatus.COMPLETED,
                GDPRRequest.processed_at >= month_start
            )
        )
        completed_this_month = completed.scalar() or 0

        return {
            "pending_requests": pending_count,
            "overdue_requests": overdue_count,
            "completed_this_month": completed_this_month,
            "compliance_status": "warning" if overdue_count > 0 else "ok"
        }
