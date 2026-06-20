"""
Feedback & Reviews service.
"""

import json
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from sqlmodel import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feedback import (
    CourseReview, ReviewHelpful, ReviewReport as ReviewReportModel,
    InstructorRating, PlatformFeedback, NPSSurvey, NPSResponse,
    SatisfactionPulse, ReviewStatus, FeedbackStatus, NPSCategory
)
from app.schemas.feedback import (
    CourseReviewCreate, CourseReviewUpdate, CourseReviewRead, CourseReviewSummary,
    ReviewModeration, ReviewResponse, ReviewReport,
    InstructorRatingCreate, InstructorRatingSummary,
    PlatformFeedbackCreate, PlatformFeedbackUpdate, FeedbackStats,
    NPSSurveyCreate, NPSSurveyUpdate, NPSResponseCreate, NPSAnalytics,
    SatisfactionPulseCreate
)
from app.utils.datetime_utils import utc_now


class FeedbackService:
    """Feedback & Reviews service."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # ============ Course Reviews ============

    async def create_review(
        self,
        user_id: int,
        data: CourseReviewCreate
    ) -> CourseReview:
        """Create course review."""
        # Check if already reviewed
        existing = await self.db.execute(
            select(CourseReview).where(
                CourseReview.course_id == data.course_id,
                CourseReview.user_id == user_id
            )
        )
        if existing.scalar_one_or_none():
            raise ValueError("You have already reviewed this course")

        review = CourseReview(
            course_id=data.course_id,
            user_id=user_id,
            overall_rating=data.overall_rating,
            content_rating=data.content_rating,
            difficulty_rating=data.difficulty_rating,
            usefulness_rating=data.usefulness_rating,
            title=data.title,
            review_text=data.review_text,
            pros=data.pros,
            cons=data.cons,
            is_anonymous=data.is_anonymous,
            status="pending"
        )
        self.db.add(review)
        await self.db.commit()
        await self.db.refresh(review)
        return review

    async def get_course_reviews(
        self,
        course_id: int,
        status: Optional[ReviewStatus] = None,
        skip: int = 0,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Get reviews for a course."""
        query = select(CourseReview).where(CourseReview.course_id == course_id)

        if status:
            query = query.where(CourseReview.status == status)
        else:
            query = query.where(CourseReview.status == "approved")

        query = query.order_by(CourseReview.created_at.desc()).offset(skip).limit(limit)

        result = await self.db.execute(query)
        reviews = result.scalars().all()

        # Get user names (for non-anonymous)
        user_ids = [r.user_id for r in reviews if not r.is_anonymous]
        user_names = await self._get_user_names(user_ids)

        return [
            {
                **r.__dict__,
                "user_name": user_names.get(r.user_id) if not r.is_anonymous else None
            }
            for r in reviews
        ]

    async def get_review(self, review_id: int) -> CourseReview:
        """Get review by ID."""
        result = await self.db.execute(
            select(CourseReview).where(CourseReview.id == review_id)
        )
        review = result.scalar_one_or_none()
        if not review:
            raise ValueError("Review not found")
        return review

    async def update_review(
        self,
        review_id: int,
        user_id: int,
        data: CourseReviewUpdate
    ) -> CourseReview:
        """Update own review."""
        result = await self.db.execute(
            select(CourseReview).where(
                CourseReview.id == review_id,
                CourseReview.user_id == user_id
            )
        )
        review = result.scalar_one_or_none()
        if not review:
            raise ValueError("Review not found")

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(review, key, value)

        review.status = "pending"  # Re-moderate on edit
        review.updated_at = utc_now()
        self.db.add(review)
        await self.db.commit()
        await self.db.refresh(review)
        return review

    async def delete_review(self, review_id: int, user_id: int):
        """Delete own review."""
        result = await self.db.execute(
            select(CourseReview).where(
                CourseReview.id == review_id,
                CourseReview.user_id == user_id
            )
        )
        review = result.scalar_one_or_none()
        if review:
            await self.db.delete(review)
            await self.db.commit()

    async def moderate_review(
        self,
        review_id: int,
        admin_id: int,
        data: ReviewModeration
    ) -> CourseReview:
        """Moderate review (admin)."""
        review = await self.get_review(review_id)

        review.status = data.status
        review.moderated_by = admin_id
        review.moderated_at = utc_now()
        if data.rejection_reason:
            review.rejection_reason = data.rejection_reason

        review.updated_at = utc_now()
        self.db.add(review)
        await self.db.commit()
        await self.db.refresh(review)
        return review

    async def respond_to_review(
        self,
        review_id: int,
        admin_id: int,
        data: ReviewResponse
    ) -> CourseReview:
        """Respond to review (admin/instructor)."""
        review = await self.get_review(review_id)

        review.response_text = data.response_text
        review.response_by = admin_id
        review.response_at = utc_now()
        review.updated_at = utc_now()

        self.db.add(review)
        await self.db.commit()
        await self.db.refresh(review)
        return review

    async def mark_helpful(
        self,
        review_id: int,
        user_id: int,
        is_helpful: bool = True
    ):
        """Mark review as helpful/not helpful."""
        # Check existing
        result = await self.db.execute(
            select(ReviewHelpful).where(
                ReviewHelpful.review_id == review_id,
                ReviewHelpful.user_id == user_id
            )
        )
        existing = result.scalar_one_or_none()

        review = await self.get_review(review_id)

        if existing:
            if existing.is_helpful != is_helpful:
                existing.is_helpful = is_helpful
                if is_helpful:
                    review.helpful_count += 2  # Swing from -1 to +1
                else:
                    review.helpful_count -= 2
                self.db.add(existing)
        else:
            helpful = ReviewHelpful(
                review_id=review_id,
                user_id=user_id,
                is_helpful=is_helpful
            )
            self.db.add(helpful)
            if is_helpful:
                review.helpful_count += 1
            else:
                review.helpful_count -= 1

        self.db.add(review)
        await self.db.commit()

    async def report_review(
        self,
        review_id: int,
        user_id: int,
        data: ReviewReport
    ):
        """Report inappropriate review."""
        # Check existing
        result = await self.db.execute(
            select(ReviewReportModel).where(
                ReviewReportModel.review_id == review_id,
                ReviewReportModel.user_id == user_id
            )
        )
        if result.scalar_one_or_none():
            raise ValueError("You have already reported this review")

        report = ReviewReportModel(
            review_id=review_id,
            user_id=user_id,
            reason=data.reason,
            description=data.description
        )
        self.db.add(report)

        # Increment report count
        review = await self.get_review(review_id)
        review.reported_count += 1
        self.db.add(review)

        await self.db.commit()

    async def get_course_review_summary(self, course_id: int) -> CourseReviewSummary:
        """Get review summary for course."""
        result = await self.db.execute(
            select(
                func.count(CourseReview.id),
                func.avg(CourseReview.overall_rating),
                func.avg(CourseReview.content_rating),
                func.avg(CourseReview.difficulty_rating),
                func.avg(CourseReview.usefulness_rating)
            ).where(
                CourseReview.course_id == course_id,
                CourseReview.status == "approved"
            )
        )
        row = result.first()

        # Rating distribution
        dist_result = await self.db.execute(
            select(CourseReview.overall_rating, func.count(CourseReview.id))
            .where(
                CourseReview.course_id == course_id,
                CourseReview.status == "approved"
            )
            .group_by(CourseReview.overall_rating)
        )
        distribution = {i: 0 for i in range(1, 6)}
        for rating, count in dist_result.all():
            distribution[rating] = count

        # Recent reviews
        recent = await self.get_course_reviews(course_id, limit=5)

        return CourseReviewSummary(
            course_id=course_id,
            total_reviews=row[0] or 0,
            avg_overall=round(row[1] or 0, 2),
            avg_content=round(row[2], 2) if row[2] else None,
            avg_difficulty=round(row[3], 2) if row[3] else None,
            avg_usefulness=round(row[4], 2) if row[4] else None,
            rating_distribution=distribution,
            recent_reviews=recent
        )

    # ============ Instructor Ratings ============

    async def create_instructor_rating(
        self,
        user_id: int,
        data: InstructorRatingCreate
    ) -> InstructorRating:
        """Create instructor rating."""
        rating = InstructorRating(
            instructor_id=data.instructor_id,
            user_id=user_id,
            course_id=data.course_id,
            overall_rating=data.overall_rating,
            knowledge_rating=data.knowledge_rating,
            presentation_rating=data.presentation_rating,
            engagement_rating=data.engagement_rating,
            responsiveness_rating=data.responsiveness_rating,
            comment=data.comment,
            is_anonymous=data.is_anonymous
        )
        self.db.add(rating)
        await self.db.commit()
        await self.db.refresh(rating)
        return rating

    async def get_instructor_summary(
        self,
        instructor_id: int
    ) -> InstructorRatingSummary:
        """Get instructor rating summary."""
        result = await self.db.execute(
            select(
                func.count(InstructorRating.id),
                func.avg(InstructorRating.overall_rating),
                func.avg(InstructorRating.knowledge_rating),
                func.avg(InstructorRating.presentation_rating),
                func.avg(InstructorRating.engagement_rating),
                func.avg(InstructorRating.responsiveness_rating)
            ).where(InstructorRating.instructor_id == instructor_id)
        )
        row = result.first()

        # Rating distribution
        dist_result = await self.db.execute(
            select(InstructorRating.overall_rating, func.count(InstructorRating.id))
            .where(InstructorRating.instructor_id == instructor_id)
            .group_by(InstructorRating.overall_rating)
        )
        distribution = {i: 0 for i in range(1, 6)}
        for rating, count in dist_result.all():
            distribution[rating] = count

        # Get instructor name
        instructor_name = (await self._get_user_names([instructor_id])).get(instructor_id, "Unknown")

        return InstructorRatingSummary(
            instructor_id=instructor_id,
            instructor_name=instructor_name,
            total_ratings=row[0] or 0,
            avg_overall=round(row[1] or 0, 2),
            avg_knowledge=round(row[2], 2) if row[2] else None,
            avg_presentation=round(row[3], 2) if row[3] else None,
            avg_engagement=round(row[4], 2) if row[4] else None,
            avg_responsiveness=round(row[5], 2) if row[5] else None,
            rating_distribution=distribution
        )

    # ============ Platform Feedback ============

    async def create_feedback(
        self,
        user_id: int,
        data: PlatformFeedbackCreate
    ) -> PlatformFeedback:
        """Create platform feedback."""
        feedback = PlatformFeedback(
            user_id=user_id,
            feedback_type=data.feedback_type,
            category=data.category,
            subject=data.subject,
            description=data.description,
            screenshot_url=data.screenshot_url,
            page_url=data.page_url
        )
        self.db.add(feedback)
        await self.db.commit()
        await self.db.refresh(feedback)
        return feedback

    async def get_feedback_list(
        self,
        status: Optional[FeedbackStatus] = None,
        feedback_type: Optional[str] = None,
        skip: int = 0,
        limit: int = 20
    ) -> List[PlatformFeedback]:
        """Get feedback list (admin)."""
        query = select(PlatformFeedback)

        if status:
            query = query.where(PlatformFeedback.status == status)
        if feedback_type:
            query = query.where(PlatformFeedback.feedback_type == feedback_type)

        query = query.order_by(
            PlatformFeedback.priority.desc(),
            PlatformFeedback.created_at.desc()
        ).offset(skip).limit(limit)

        result = await self.db.execute(query)
        return result.scalars().all()

    async def update_feedback(
        self,
        feedback_id: int,
        data: PlatformFeedbackUpdate
    ) -> PlatformFeedback:
        """Update feedback (admin)."""
        result = await self.db.execute(
            select(PlatformFeedback).where(PlatformFeedback.id == feedback_id)
        )
        feedback = result.scalar_one_or_none()
        if not feedback:
            raise ValueError("Feedback not found")

        update_data = data.model_dump(exclude_unset=True)

        if "assigned_to" in update_data and update_data["assigned_to"]:
            feedback.assigned_at = utc_now()

        if "status" in update_data:
            if update_data["status"] == "resolved":
                feedback.resolved_at = utc_now()

        for key, value in update_data.items():
            setattr(feedback, key, value)

        feedback.updated_at = utc_now()
        self.db.add(feedback)
        await self.db.commit()
        await self.db.refresh(feedback)
        return feedback

    async def get_feedback_stats(self) -> FeedbackStats:
        """Get feedback statistics."""
        # Total
        total_result = await self.db.execute(
            select(func.count(PlatformFeedback.id))
        )
        total = total_result.scalar() or 0

        # By type
        type_result = await self.db.execute(
            select(PlatformFeedback.feedback_type, func.count(PlatformFeedback.id))
            .group_by(PlatformFeedback.feedback_type)
        )
        by_type = {t.value: c for t, c in type_result.all()}

        # By status
        status_result = await self.db.execute(
            select(PlatformFeedback.status, func.count(PlatformFeedback.id))
            .group_by(PlatformFeedback.status)
        )
        by_status = {s.value: c for s, c in status_result.all()}

        # Pending count
        pending = by_status.get("new", 0) + by_status.get("in_progress", 0)

        # Resolved today
        today = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
        resolved_result = await self.db.execute(
            select(func.count(PlatformFeedback.id)).where(
                PlatformFeedback.resolved_at >= today
            )
        )
        resolved_today = resolved_result.scalar() or 0

        return FeedbackStats(
            total_feedback=total,
            by_type=by_type,
            by_status=by_status,
            pending_count=pending,
            resolved_today=resolved_today
        )

    # ============ NPS ============

    async def create_nps_survey(
        self,
        created_by: int,
        data: NPSSurveyCreate
    ) -> NPSSurvey:
        """Create NPS survey."""
        survey = NPSSurvey(
            name=data.name,
            description=data.description,
            question_ru=data.question_ru,
            question_tj=data.question_tj,
            target_roles_json=json.dumps(data.target_roles) if data.target_roles else None,
            target_stores_json=json.dumps(data.target_stores) if data.target_stores else None,
            min_courses_completed=data.min_courses_completed,
            min_days_active=data.min_days_active,
            start_date=data.start_date,
            end_date=data.end_date,
            created_by=created_by
        )
        self.db.add(survey)
        await self.db.commit()
        await self.db.refresh(survey)
        return survey

    async def get_active_survey_for_user(
        self,
        user_id: int,
        language: str = "ru"
    ) -> Optional[Dict[str, Any]]:
        """Get active NPS survey for user."""
        now = utc_now()

        result = await self.db.execute(
            select(NPSSurvey).where(
                NPSSurvey.is_active == True,
                or_(NPSSurvey.start_date == None, NPSSurvey.start_date <= now),
                or_(NPSSurvey.end_date == None, NPSSurvey.end_date >= now)
            ).order_by(NPSSurvey.created_at.desc())
        )
        surveys = result.scalars().all()

        for survey in surveys:
            # Check if user already responded
            response_result = await self.db.execute(
                select(NPSResponse).where(
                    NPSResponse.survey_id == survey.id,
                    NPSResponse.user_id == user_id
                )
            )
            if response_result.scalar_one_or_none():
                continue

            # TODO: Check targeting (roles, stores, courses completed, days active)

            return {
                "id": survey.id,
                "name": survey.name,
                "question": survey.question_tj if language == "tj" and survey.question_tj else survey.question_ru
            }

        return None

    async def submit_nps_response(
        self,
        survey_id: int,
        user_id: int,
        data: NPSResponseCreate
    ) -> NPSResponse:
        """Submit NPS response."""
        # Determine category
        if data.score <= 6:
            category = "detractor"
        elif data.score <= 8:
            category = "passive"
        else:
            category = "promoter"

        response = NPSResponse(
            survey_id=survey_id,
            user_id=user_id,
            score=data.score,
            category=category,
            reason=data.reason,
            suggestions=data.suggestions
        )
        self.db.add(response)

        # Update survey stats
        survey_result = await self.db.execute(
            select(NPSSurvey).where(NPSSurvey.id == survey_id)
        )
        survey = survey_result.scalar_one_or_none()
        if survey:
            survey.total_responses += 1
            if category == "promoter":
                survey.promoters_count += 1
            elif category == "passive":
                survey.passives_count += 1
            else:
                survey.detractors_count += 1

            # Calculate NPS score
            if survey.total_responses > 0:
                promoter_pct = (survey.promoters_count / survey.total_responses) * 100
                detractor_pct = (survey.detractors_count / survey.total_responses) * 100
                survey.nps_score = round(promoter_pct - detractor_pct, 1)

            survey.updated_at = utc_now()
            self.db.add(survey)

        await self.db.commit()
        await self.db.refresh(response)
        return response

    async def get_nps_analytics(self, survey_id: int) -> NPSAnalytics:
        """Get NPS analytics for survey."""
        result = await self.db.execute(
            select(NPSSurvey).where(NPSSurvey.id == survey_id)
        )
        survey = result.scalar_one_or_none()
        if not survey:
            raise ValueError("Survey not found")

        # Score distribution
        dist_result = await self.db.execute(
            select(NPSResponse.score, func.count(NPSResponse.id))
            .where(NPSResponse.survey_id == survey_id)
            .group_by(NPSResponse.score)
        )
        distribution = {i: 0 for i in range(11)}
        for score, count in dist_result.all():
            distribution[score] = count

        return NPSAnalytics(
            survey_id=survey.id,
            survey_name=survey.name,
            total_responses=survey.total_responses,
            nps_score=survey.nps_score or 0,
            promoters=survey.promoters_count,
            passives=survey.passives_count,
            detractors=survey.detractors_count,
            score_distribution=distribution
        )

    # ============ Satisfaction Pulse ============

    async def create_pulse(
        self,
        user_id: int,
        data: SatisfactionPulseCreate
    ) -> SatisfactionPulse:
        """Create satisfaction pulse."""
        pulse = SatisfactionPulse(
            user_id=user_id,
            context_type=data.context_type,
            context_id=data.context_id,
            rating=data.rating,
            emoji=data.emoji,
            comment=data.comment
        )
        self.db.add(pulse)
        await self.db.commit()
        await self.db.refresh(pulse)
        return pulse

    # ============ Helpers ============

    async def _get_user_names(self, user_ids: List[int]) -> Dict[int, str]:
        """Get user names by IDs."""
        if not user_ids:
            return {}

        from app.models.user import User
        result = await self.db.execute(
            select(User.id, User.full_name).where(User.id.in_(user_ids))
        )
        return {uid: name for uid, name in result.all()}
