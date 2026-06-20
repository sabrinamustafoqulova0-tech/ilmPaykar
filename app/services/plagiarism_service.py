"""
Plagiarism Detection service - submission similarity checking.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
import json
import httpx
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.plagiarism import (
    PlagiarismConfig, PlagiarismReport,
    PlagiarismProvider, PlagiarismReportStatus
)
from app.schemas.advanced_features import (
    PlagiarismConfigCreate, PlagiarismConfigUpdate
)


class PlagiarismService:
    """Service for plagiarism detection operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # Configuration

    async def create_config(
        self,
        data: PlagiarismConfigCreate,
        user_id: int
    ) -> PlagiarismConfig:
        """Create plagiarism detection config."""
        config = PlagiarismConfig(
            provider=data.provider,
            name=data.name,
            api_endpoint=data.api_endpoint,
            api_key_encrypted=data.api_key,  # TODO: encrypt
            similarity_threshold=data.similarity_threshold or 25.0,
            exclude_quotes=data.exclude_quotes,
            exclude_bibliography=data.exclude_bibliography,
            exclude_small_matches=data.exclude_small_matches,
            small_match_threshold=data.small_match_threshold or 10,
            check_internet=data.check_internet,
            check_database=data.check_database,
            check_internal=data.check_internal,
            enabled=False,
            created_by=user_id,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(config)
        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def get_config(self, config_id: int) -> Optional[PlagiarismConfig]:
        """Get config by ID."""
        result = await self.db.execute(
            select(PlagiarismConfig).where(PlagiarismConfig.id == config_id)
        )
        return result.scalar_one_or_none()

    async def get_active_config(self) -> Optional[PlagiarismConfig]:
        """Get active plagiarism config."""
        result = await self.db.execute(
            select(PlagiarismConfig).where(PlagiarismConfig.enabled == True)
        )
        return result.scalar_one_or_none()

    async def get_configs(self) -> List[PlagiarismConfig]:
        """Get all configs."""
        result = await self.db.execute(
            select(PlagiarismConfig).order_by(PlagiarismConfig.created_at.desc())
        )
        return list(result.scalars().all())

    async def update_config(
        self,
        config_id: int,
        data: PlagiarismConfigUpdate
    ) -> Optional[PlagiarismConfig]:
        """Update config."""
        config = await self.get_config(config_id)
        if not config:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(config, key, value)
        config.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def enable_config(self, config_id: int) -> Optional[PlagiarismConfig]:
        """Enable config and disable others."""
        config = await self.get_config(config_id)
        if not config:
            return None

        # Disable other configs
        result = await self.db.execute(
            select(PlagiarismConfig).where(PlagiarismConfig.enabled == True)
        )
        for other_config in result.scalars().all():
            other_config.enabled = False

        config.enabled = True
        config.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def disable_config(self, config_id: int) -> Optional[PlagiarismConfig]:
        """Disable config."""
        config = await self.get_config(config_id)
        if not config:
            return None

        config.enabled = False
        config.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def test_connection(self, config_id: int) -> Dict[str, Any]:
        """Test plagiarism provider connection."""
        config = await self.get_config(config_id)
        if not config:
            return {"success": False, "message": "Config not found"}

        try:
            async with httpx.AsyncClient() as client:
                headers = {"Authorization": f"Bearer {config.api_key_encrypted}"}
                response = await client.get(
                    f"{config.api_endpoint}/status",
                    headers=headers,
                    timeout=10.0
                )

                if response.status_code == 200:
                    return {"success": True, "message": "Connection successful"}
                else:
                    return {"success": False, "message": f"HTTP {response.status_code}"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    # Reports

    async def create_report(
        self,
        submission_id: int,
        user_id: int,
        content: str,
        file_url: Optional[str] = None
    ) -> PlagiarismReport:
        """Create plagiarism check report."""
        config = await self.get_active_config()
        if not config:
            raise ValueError("No active plagiarism config")

        report = PlagiarismReport(
            config_id=config.id,
            submission_id=submission_id,
            user_id=user_id,
            status=PlagiarismReportStatus.PENDING,
            created_at=utc_now()
        )
        self.db.add(report)
        await self.db.commit()
        await self.db.refresh(report)

        # Start async check
        await self._submit_for_check(report, content, file_url)

        return report

    async def _submit_for_check(
        self,
        report: PlagiarismReport,
        content: str,
        file_url: Optional[str] = None
    ) -> None:
        """Submit content for plagiarism check."""
        config = await self.get_config(report.config_id)
        if not config:
            return

        report.status = PlagiarismReportStatus.PROCESSING
        report.processing_started_at = utc_now()
        await self.db.commit()

        try:
            # TODO: Implement actual API call to plagiarism provider
            # For now, simulate a response

            # Mock response
            report.status = PlagiarismReportStatus.COMPLETED
            report.processing_completed_at = utc_now()
            report.similarity_score = 0.0  # Mock score
            report.original_score = 100.0
            report.word_count = len(content.split())
            report.sources_json = json.dumps([])
            report.matches_json = json.dumps([])
            report.report_url = None

            await self.db.commit()

        except Exception as e:
            report.status = PlagiarismReportStatus.FAILED
            report.error_message = str(e)
            await self.db.commit()

    async def get_report(self, report_id: int) -> Optional[PlagiarismReport]:
        """Get report by ID."""
        result = await self.db.execute(
            select(PlagiarismReport).where(PlagiarismReport.id == report_id)
        )
        return result.scalar_one_or_none()

    async def get_submission_report(
        self,
        submission_id: int
    ) -> Optional[PlagiarismReport]:
        """Get report for submission."""
        result = await self.db.execute(
            select(PlagiarismReport)
            .where(PlagiarismReport.submission_id == submission_id)
            .order_by(PlagiarismReport.created_at.desc())
        )
        return result.scalar_one_or_none()

    async def get_user_reports(
        self,
        user_id: int,
        limit: int = 50,
        offset: int = 0
    ) -> List[PlagiarismReport]:
        """Get reports for user."""
        result = await self.db.execute(
            select(PlagiarismReport)
            .where(PlagiarismReport.user_id == user_id)
            .order_by(PlagiarismReport.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_reports(
        self,
        status: Optional[PlagiarismReportStatus] = None,
        min_similarity: Optional[float] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[PlagiarismReport]:
        """Get reports with filtering."""
        query = select(PlagiarismReport)

        if status:
            query = query.where(PlagiarismReport.status == status)
        if min_similarity is not None:
            query = query.where(PlagiarismReport.similarity_score >= min_similarity)

        query = query.order_by(PlagiarismReport.created_at.desc()).offset(offset).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_flagged_reports(
        self,
        limit: int = 50
    ) -> List[PlagiarismReport]:
        """Get reports exceeding similarity threshold."""
        config = await self.get_active_config()
        threshold = config.similarity_threshold if config else 25.0

        result = await self.db.execute(
            select(PlagiarismReport)
            .where(
                PlagiarismReport.status == PlagiarismReportStatus.COMPLETED,
                PlagiarismReport.similarity_score >= threshold
            )
            .order_by(PlagiarismReport.similarity_score.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def retry_report(self, report_id: int) -> Optional[PlagiarismReport]:
        """Retry failed plagiarism check."""
        report = await self.get_report(report_id)
        if not report or report.status not in [PlagiarismReportStatus.FAILED, PlagiarismReportStatus.ERROR]:
            return None

        report.status = PlagiarismReportStatus.PENDING
        report.error_message = None
        await self.db.commit()

        # TODO: Fetch original content and retry
        # await self._submit_for_check(report, content)

        return report

    # Internal similarity check

    async def check_internal_similarity(
        self,
        content: str,
        exclude_submission_id: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Check similarity against internal database."""
        # TODO: Implement text similarity check
        # This would compare against previous submissions

        # For now, return empty list
        return []

    # Statistics

    async def get_stats(self) -> Dict[str, Any]:
        """Get plagiarism check statistics."""
        # Total reports
        total_result = await self.db.execute(
            select(func.count(PlagiarismReport.id))
        )
        total_reports = total_result.scalar() or 0

        # Reports by status
        status_result = await self.db.execute(
            select(
                PlagiarismReport.status,
                func.count(PlagiarismReport.id)
            ).group_by(PlagiarismReport.status)
        )
        status_counts = {row[0]: row[1] for row in status_result.fetchall()}

        # Average similarity
        avg_result = await self.db.execute(
            select(func.avg(PlagiarismReport.similarity_score))
            .where(PlagiarismReport.status == PlagiarismReportStatus.COMPLETED)
        )
        avg_similarity = avg_result.scalar() or 0

        # Flagged count
        config = await self.get_active_config()
        threshold = config.similarity_threshold if config else 25.0

        flagged_result = await self.db.execute(
            select(func.count(PlagiarismReport.id))
            .where(
                PlagiarismReport.status == PlagiarismReportStatus.COMPLETED,
                PlagiarismReport.similarity_score >= threshold
            )
        )
        flagged_count = flagged_result.scalar() or 0

        return {
            "total_reports": total_reports,
            "status_counts": status_counts,
            "average_similarity": round(avg_similarity, 2) if avg_similarity else 0,
            "flagged_count": flagged_count,
            "threshold": threshold
        }
