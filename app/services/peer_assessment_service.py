"""
Peer Assessment service - peer review functionality.
"""

from datetime import datetime
from typing import Optional, List
from app.utils.datetime_utils import utc_now
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.peer_assessment import (
    PeerAssessmentConfig, PeerReview, PeerReviewAppeal,
    PeerReviewStatus, AppealStatus
)
from app.models.quiz import AssignmentSubmission
from app.schemas.advanced_features import (
    PeerAssessmentConfigCreate, PeerAssessmentConfigUpdate,
    PeerReviewSubmit, PeerReviewAppealCreate, PeerReviewAppealResolve
)


class PeerAssessmentService:
    """Service for peer assessment operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_config(
        self,
        data: PeerAssessmentConfigCreate
    ) -> PeerAssessmentConfig:
        """Create peer assessment configuration for an assignment."""
        config = PeerAssessmentConfig(
            assignment_id=data.assignment_id,
            anonymous=data.anonymous,
            min_reviews_per_submission=data.min_reviews_per_submission,
            max_reviews_per_reviewer=data.max_reviews_per_reviewer,
            review_deadline_days=data.review_deadline_days,
            self_assessment_enabled=data.self_assessment_enabled,
            rubric_json=data.rubric_json,
            grading_strategy=data.grading_strategy,
            peer_weight_percent=data.peer_weight_percent,
            instructions_ru=data.instructions_ru,
            instructions_tj=data.instructions_tj,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.db.add(config)
        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def get_config(self, config_id: int) -> Optional[PeerAssessmentConfig]:
        """Get config by ID."""
        result = await self.db.execute(
            select(PeerAssessmentConfig).where(PeerAssessmentConfig.id == config_id)
        )
        return result.scalar_one_or_none()

    async def get_config_by_assignment(self, assignment_id: int) -> Optional[PeerAssessmentConfig]:
        """Get config by assignment ID."""
        result = await self.db.execute(
            select(PeerAssessmentConfig).where(
                PeerAssessmentConfig.assignment_id == assignment_id
            )
        )
        return result.scalar_one_or_none()

    async def update_config(
        self,
        config_id: int,
        data: PeerAssessmentConfigUpdate
    ) -> Optional[PeerAssessmentConfig]:
        """Update peer assessment config."""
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

    async def assign_reviews(
        self,
        config_id: int
    ) -> List[PeerReview]:
        """Assign peer reviews for all submissions."""
        config = await self.get_config(config_id)
        if not config:
            return []

        # Get all submissions for this assignment
        result = await self.db.execute(
            select(AssignmentSubmission).where(
                AssignmentSubmission.assignment_id == config.assignment_id
            )
        )
        submissions = result.scalars().all()

        if len(submissions) < 2:
            return []

        reviews = []
        submission_ids = [s.id for s in submissions]
        user_ids = [s.user_id for s in submissions]

        # Simple round-robin assignment
        for i, submission in enumerate(submissions):
            reviewer_count = 0
            for j in range(1, len(submissions)):
                if reviewer_count >= config.min_reviews_per_submission:
                    break

                reviewer_idx = (i + j) % len(submissions)
                reviewer_submission = submissions[reviewer_idx]

                # Don't assign self-review unless enabled
                if reviewer_submission.user_id == submission.user_id:
                    if not config.self_assessment_enabled:
                        continue

                review = PeerReview(
                    config_id=config.id,
                    submission_id=submission.id,
                    reviewer_user_id=reviewer_submission.user_id,
                    status=PeerReviewStatus.PENDING,
                    is_self_review=(reviewer_submission.user_id == submission.user_id),
                    created_at=utc_now(),
                    updated_at=utc_now()
                )
                self.db.add(review)
                reviews.append(review)
                reviewer_count += 1

        await self.db.commit()
        return reviews

    async def get_pending_reviews(
        self,
        user_id: int,
        assignment_id: Optional[int] = None
    ) -> List[PeerReview]:
        """Get pending reviews assigned to a user."""
        query = select(PeerReview).join(PeerAssessmentConfig).where(
            PeerReview.reviewer_user_id == user_id,
            PeerReview.status == PeerReviewStatus.PENDING
        )

        if assignment_id:
            query = query.where(PeerAssessmentConfig.assignment_id == assignment_id)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def submit_review(
        self,
        review_id: int,
        user_id: int,
        data: PeerReviewSubmit
    ) -> Optional[PeerReview]:
        """Submit a peer review."""
        result = await self.db.execute(
            select(PeerReview).where(
                PeerReview.id == review_id,
                PeerReview.reviewer_user_id == user_id
            )
        )
        review = result.scalar_one_or_none()

        if not review:
            return None

        review.scores_json = data.scores_json
        review.total_score = data.total_score
        review.feedback_text = data.feedback_text
        review.status = PeerReviewStatus.COMPLETED
        review.completed_at = utc_now()
        review.updated_at = utc_now()

        await self.db.commit()
        await self.db.refresh(review)
        return review

    async def get_reviews_for_submission(
        self,
        submission_id: int
    ) -> List[PeerReview]:
        """Get all reviews for a submission."""
        result = await self.db.execute(
            select(PeerReview).where(
                PeerReview.submission_id == submission_id,
                PeerReview.status == PeerReviewStatus.COMPLETED
            )
        )
        return list(result.scalars().all())

    async def calculate_peer_grade(
        self,
        submission_id: int
    ) -> Optional[float]:
        """Calculate aggregate peer grade for a submission."""
        reviews = await self.get_reviews_for_submission(submission_id)
        if not reviews:
            return None

        scores = [r.total_score for r in reviews if r.total_score is not None]
        if not scores:
            return None

        # Get config for grading strategy
        config_id = reviews[0].config_id
        config = await self.get_config(config_id)

        if config.grading_strategy == "average":
            return sum(scores) / len(scores)
        elif config.grading_strategy == "median":
            sorted_scores = sorted(scores)
            n = len(sorted_scores)
            if n % 2 == 0:
                return (sorted_scores[n//2 - 1] + sorted_scores[n//2]) / 2
            return sorted_scores[n//2]
        elif config.grading_strategy == "highest":
            return max(scores)
        elif config.grading_strategy == "lowest":
            return min(scores)

        return sum(scores) / len(scores)

    async def create_appeal(
        self,
        user_id: int,
        data: PeerReviewAppealCreate
    ) -> PeerReviewAppeal:
        """Create an appeal against a peer review."""
        appeal = PeerReviewAppeal(
            peer_review_id=data.peer_review_id,
            appellant_user_id=user_id,
            reason=data.reason,
            status=AppealStatus.PENDING,
            created_at=utc_now()
        )
        self.db.add(appeal)
        await self.db.commit()
        await self.db.refresh(appeal)
        return appeal

    async def resolve_appeal(
        self,
        appeal_id: int,
        resolved_by: int,
        data: PeerReviewAppealResolve
    ) -> Optional[PeerReviewAppeal]:
        """Resolve an appeal."""
        result = await self.db.execute(
            select(PeerReviewAppeal).where(PeerReviewAppeal.id == appeal_id)
        )
        appeal = result.scalar_one_or_none()

        if not appeal:
            return None

        appeal.status = data.status
        appeal.resolution = data.resolution
        appeal.resolved_by = resolved_by
        appeal.resolved_at = utc_now()

        await self.db.commit()
        await self.db.refresh(appeal)
        return appeal
