"""
ML Recommendations Service - course recommendations and predictive analytics.
"""

import json
import logging
import math
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple
from collections import defaultdict

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func, and_, or_

from app.models.ml_analytics import (
    UserCourseInteraction, CourseSimilarity, UserSimilarity,
    CourseRecommendation, UserPrediction, DropoutRiskAlert,
    LearningAnalyticsSummary, MLModelMetadata,
    RecommendationType, RecommendationSource, PredictionType
)
from app.models.user import User
from app.models.course import Course
from app.models.learning_path import Enrollment
from app.models.quiz import QuizAttempt
from app.models.gamification import UserPoints
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


class MLRecommendationsService:
    """Service for ML-based recommendations and predictions."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ User Interactions ============

    async def record_interaction(
        self,
        user_id: int,
        course_id: int,
        interaction_type: str,
        **kwargs
    ) -> UserCourseInteraction:
        """Record user interaction with a course."""
        # Get or create interaction record
        result = await self.session.execute(
            select(UserCourseInteraction).where(
                UserCourseInteraction.user_id == user_id,
                UserCourseInteraction.course_id == course_id
            )
        )
        interaction = result.scalar_one_or_none()

        if not interaction:
            interaction = UserCourseInteraction(
                user_id=user_id,
                course_id=course_id
            )
            self.session.add(interaction)

        now = utc_now()

        if interaction_type == "view":
            interaction.viewed = True
            interaction.view_count += 1
            if not interaction.first_viewed_at:
                interaction.first_viewed_at = now
            interaction.last_accessed_at = now

        elif interaction_type == "enroll":
            interaction.enrolled = True
            interaction.enrolled_at = now

        elif interaction_type == "start":
            interaction.started = True
            interaction.started_at = now

        elif interaction_type == "progress":
            progress = kwargs.get("progress", 0)
            time_spent = kwargs.get("time_spent_minutes", 0)
            interaction.progress_percent = max(interaction.progress_percent, progress)
            interaction.time_spent_minutes += time_spent
            interaction.last_accessed_at = now

        elif interaction_type == "complete":
            interaction.completed = True
            interaction.completed_at = now
            interaction.progress_percent = 100

        elif interaction_type == "rate":
            interaction.rated = True
            interaction.rating_given = kwargs.get("rating")

        elif interaction_type == "bookmark":
            interaction.bookmarked = True

        elif interaction_type == "quiz":
            interaction.quiz_score = kwargs.get("score")

        interaction.updated_at = now
        await self.session.commit()
        await self.session.refresh(interaction)
        return interaction

    # ============ Course Recommendations ============

    async def get_recommendations(
        self,
        user_id: int,
        limit: int = 10,
        include_reasons: bool = True
    ) -> List[Dict]:
        """Get personalized course recommendations for user."""
        # Get active recommendations
        result = await self.session.execute(
            select(CourseRecommendation)
            .where(
                CourseRecommendation.user_id == user_id,
                CourseRecommendation.is_active == True,
                or_(
                    CourseRecommendation.valid_until.is_(None),
                    CourseRecommendation.valid_until > utc_now()
                )
            )
            .order_by(CourseRecommendation.priority_rank)
            .limit(limit)
        )
        recommendations = list(result.scalars().all())

        if len(recommendations) < limit:
            # Generate new recommendations if needed
            new_recs = await self._generate_recommendations(
                user_id,
                limit - len(recommendations)
            )
            recommendations.extend(new_recs)

        # Get course details
        course_ids = [r.course_id for r in recommendations]
        if course_ids:
            courses_result = await self.session.execute(
                select(Course).where(Course.id.in_(course_ids))
            )
            courses = {c.id: c for c in courses_result.scalars().all()}
        else:
            courses = {}

        output = []
        for rec in recommendations:
            course = courses.get(rec.course_id)
            if not course:
                continue

            item = {
                "recommendation_id": rec.id,
                "course_id": rec.course_id,
                "course_title_ru": course.title_ru,
                "course_title_tj": course.title_tj,
                "relevance_score": rec.relevance_score,
                "source": rec.source.value if hasattr(rec.source, 'value') else rec.source,
            }

            if include_reasons:
                item["reason_ru"] = rec.reason_ru
                item["reason_tj"] = rec.reason_tj

            output.append(item)

            # Mark as shown
            rec.shown_at = utc_now()

        await self.session.commit()
        return output

    async def _generate_recommendations(
        self,
        user_id: int,
        limit: int
    ) -> List[CourseRecommendation]:
        """Generate new recommendations for user."""
        recommendations = []

        # 1. Collaborative filtering based recommendations
        cf_recs = await self._collaborative_filtering_recommendations(user_id, limit // 2)
        recommendations.extend(cf_recs)

        # 2. Content-based recommendations
        cb_recs = await self._content_based_recommendations(user_id, limit // 2)
        recommendations.extend(cb_recs)

        # 3. Popularity-based fallback
        if len(recommendations) < limit:
            pop_recs = await self._popularity_recommendations(
                user_id,
                limit - len(recommendations)
            )
            recommendations.extend(pop_recs)

        return recommendations[:limit]

    async def _collaborative_filtering_recommendations(
        self,
        user_id: int,
        limit: int
    ) -> List[CourseRecommendation]:
        """Generate recommendations based on similar users."""
        # Get courses user has completed/liked
        user_courses = await self.session.execute(
            select(UserCourseInteraction.course_id)
            .where(
                UserCourseInteraction.user_id == user_id,
                or_(
                    UserCourseInteraction.completed == True,
                    UserCourseInteraction.rating_given >= 4
                )
            )
        )
        completed_courses = set(r[0] for r in user_courses.all())

        # Find similar users
        similar_users = await self.session.execute(
            select(UserSimilarity)
            .where(UserSimilarity.user_id == user_id)
            .order_by(UserSimilarity.similarity_score.desc())
            .limit(20)
        )
        similar_user_ids = [s.similar_user_id for s in similar_users.scalars().all()]

        if not similar_user_ids:
            return []

        # Get courses liked by similar users but not seen by this user
        recommendations = []
        course_scores = defaultdict(float)

        for similar_user_id in similar_user_ids:
            sim_courses = await self.session.execute(
                select(UserCourseInteraction)
                .where(
                    UserCourseInteraction.user_id == similar_user_id,
                    UserCourseInteraction.completed == True,
                    UserCourseInteraction.course_id.notin_(completed_courses)
                )
            )
            for interaction in sim_courses.scalars().all():
                course_scores[interaction.course_id] += 1

        # Sort and create recommendations
        sorted_courses = sorted(
            course_scores.items(),
            key=lambda x: x[1],
            reverse=True
        )[:limit]

        for course_id, score in sorted_courses:
            rec = CourseRecommendation(
                user_id=user_id,
                course_id=course_id,
                source=RecommendationSource.COLLABORATIVE,
                relevance_score=min(score / 10, 1.0),
                confidence_score=0.7,
                priority_rank=len(recommendations),
                reason_ru="Похожие пользователи прошли этот курс",
                reason_tj="Корбарони шабеҳ ин курсро гузаштаанд",
                reason_code="similar_users_completed",
                valid_until=utc_now() + timedelta(days=7)
            )
            self.session.add(rec)
            recommendations.append(rec)

        await self.session.commit()
        return recommendations

    async def _content_based_recommendations(
        self,
        user_id: int,
        limit: int
    ) -> List[CourseRecommendation]:
        """Generate recommendations based on course content similarity."""
        # Get user's completed/liked courses
        user_courses = await self.session.execute(
            select(UserCourseInteraction.course_id)
            .where(
                UserCourseInteraction.user_id == user_id,
                or_(
                    UserCourseInteraction.completed == True,
                    UserCourseInteraction.rating_given >= 4
                )
            )
        )
        liked_courses = [r[0] for r in user_courses.all()]

        if not liked_courses:
            return []

        # Get similar courses
        similar_courses = await self.session.execute(
            select(CourseSimilarity)
            .where(
                CourseSimilarity.course_id.in_(liked_courses),
                CourseSimilarity.similar_course_id.notin_(liked_courses)
            )
            .order_by(CourseSimilarity.combined_similarity.desc())
            .limit(limit)
        )

        recommendations = []
        seen_courses = set()

        for sim in similar_courses.scalars().all():
            if sim.similar_course_id in seen_courses:
                continue
            seen_courses.add(sim.similar_course_id)

            rec = CourseRecommendation(
                user_id=user_id,
                course_id=sim.similar_course_id,
                source=RecommendationSource.CONTENT_BASED,
                relevance_score=sim.combined_similarity,
                confidence_score=0.8,
                priority_rank=len(recommendations),
                reason_ru="Похож на курсы, которые вам понравились",
                reason_tj="Ба курсҳое, ки ба шумо маъқул шуданд, монанд аст",
                reason_code="similar_to_liked",
                valid_until=utc_now() + timedelta(days=7)
            )
            self.session.add(rec)
            recommendations.append(rec)

        await self.session.commit()
        return recommendations

    async def _popularity_recommendations(
        self,
        user_id: int,
        limit: int
    ) -> List[CourseRecommendation]:
        """Generate recommendations based on course popularity."""
        # Get courses user has already enrolled in
        enrolled = await self.session.execute(
            select(Enrollment.course_id)
            .where(Enrollment.user_id == user_id)
        )
        enrolled_courses = set(r[0] for r in enrolled.all())

        # Get most popular courses
        popular = await self.session.execute(
            select(
                UserCourseInteraction.course_id,
                func.count(UserCourseInteraction.id).label("count")
            )
            .where(UserCourseInteraction.completed == True)
            .group_by(UserCourseInteraction.course_id)
            .order_by(func.count(UserCourseInteraction.id).desc())
            .limit(limit + len(enrolled_courses))
        )

        recommendations = []
        for row in popular.all():
            if row[0] in enrolled_courses:
                continue
            if len(recommendations) >= limit:
                break

            rec = CourseRecommendation(
                user_id=user_id,
                course_id=row[0],
                source=RecommendationSource.POPULARITY,
                relevance_score=0.5,
                confidence_score=0.5,
                priority_rank=len(recommendations) + 100,  # Lower priority
                reason_ru="Популярный курс",
                reason_tj="Курси маъмул",
                reason_code="popular_course",
                valid_until=utc_now() + timedelta(days=7)
            )
            self.session.add(rec)
            recommendations.append(rec)

        await self.session.commit()
        return recommendations

    async def record_recommendation_action(
        self,
        recommendation_id: int,
        action: str,  # clicked, enrolled, dismissed
        feedback: Optional[str] = None
    ) -> Optional[CourseRecommendation]:
        """Record user action on recommendation."""
        result = await self.session.execute(
            select(CourseRecommendation)
            .where(CourseRecommendation.id == recommendation_id)
        )
        rec = result.scalar_one_or_none()
        if not rec:
            return None

        now = utc_now()

        if action == "clicked":
            rec.clicked_at = now
        elif action == "enrolled":
            rec.enrolled_at = now
        elif action == "dismissed":
            rec.dismissed_at = now
            rec.is_active = False

        if feedback:
            rec.feedback = feedback

        rec.updated_at = now
        await self.session.commit()
        await self.session.refresh(rec)
        return rec

    # ============ Similarity Computation ============

    async def compute_course_similarities(self) -> int:
        """Compute and store course similarities (batch job)."""
        # Get all courses with interactions
        courses_result = await self.session.execute(
            select(Course.id).where(Course.is_active == True)
        )
        course_ids = [r[0] for r in courses_result.all()]

        # Build user-course matrix
        interactions = await self.session.execute(
            select(UserCourseInteraction)
            .where(UserCourseInteraction.course_id.in_(course_ids))
        )

        course_users = defaultdict(set)
        for i in interactions.scalars().all():
            if i.completed or i.rating_given and i.rating_given >= 3:
                course_users[i.course_id].add(i.user_id)

        # Compute Jaccard similarity for each pair
        similarities_added = 0
        now = utc_now()

        for i, course1 in enumerate(course_ids):
            for course2 in course_ids[i+1:]:
                users1 = course_users.get(course1, set())
                users2 = course_users.get(course2, set())

                if not users1 or not users2:
                    continue

                intersection = len(users1 & users2)
                union = len(users1 | users2)

                if union > 0:
                    similarity = intersection / union
                    if similarity > 0.1:  # Only store significant similarities
                        sim = CourseSimilarity(
                            course_id=course1,
                            similar_course_id=course2,
                            user_similarity=similarity,
                            combined_similarity=similarity,
                            computed_at=now
                        )
                        self.session.add(sim)
                        similarities_added += 1

        await self.session.commit()
        return similarities_added

    async def compute_user_similarities(self, limit_users: int = 1000) -> int:
        """Compute and store user similarities (batch job)."""
        # Get active users with interactions
        users_result = await self.session.execute(
            select(UserCourseInteraction.user_id)
            .group_by(UserCourseInteraction.user_id)
            .having(func.count(UserCourseInteraction.id) >= 3)
            .limit(limit_users)
        )
        user_ids = [r[0] for r in users_result.all()]

        # Build user-course matrix
        user_courses = {}
        for user_id in user_ids:
            result = await self.session.execute(
                select(UserCourseInteraction.course_id)
                .where(
                    UserCourseInteraction.user_id == user_id,
                    UserCourseInteraction.completed == True
                )
            )
            user_courses[user_id] = set(r[0] for r in result.all())

        # Compute similarities
        similarities_added = 0
        now = utc_now()

        for i, user1 in enumerate(user_ids):
            courses1 = user_courses.get(user1, set())
            if not courses1:
                continue

            for user2 in user_ids[i+1:]:
                courses2 = user_courses.get(user2, set())
                if not courses2:
                    continue

                intersection = len(courses1 & courses2)
                union = len(courses1 | courses2)

                if union > 0:
                    similarity = intersection / union
                    if similarity > 0.2:
                        sim = UserSimilarity(
                            user_id=user1,
                            similar_user_id=user2,
                            similarity_score=similarity,
                            courses_in_common=intersection,
                            computed_at=now
                        )
                        self.session.add(sim)
                        similarities_added += 1

        await self.session.commit()
        return similarities_added

    # ============ Predictive Analytics ============

    async def predict_completion_probability(
        self,
        user_id: int,
        course_id: int
    ) -> Dict:
        """Predict probability of user completing a course."""
        # Get user's historical completion rate
        user_stats = await self.session.execute(
            select(
                func.count(UserCourseInteraction.id).label("total"),
                func.sum(
                    func.cast(UserCourseInteraction.completed, type_=func.integer())
                ).label("completed")
            )
            .where(UserCourseInteraction.user_id == user_id)
        )
        stats = user_stats.first()
        total = stats[0] or 0
        completed = stats[1] or 0

        base_probability = completed / total if total > 0 else 0.5

        # Adjust based on course difficulty (average completion rate)
        course_stats = await self.session.execute(
            select(
                func.count(UserCourseInteraction.id).label("total"),
                func.sum(
                    func.cast(UserCourseInteraction.completed, type_=func.integer())
                ).label("completed")
            )
            .where(UserCourseInteraction.course_id == course_id)
        )
        c_stats = course_stats.first()
        c_total = c_stats[0] or 0
        c_completed = c_stats[1] or 0

        course_rate = c_completed / c_total if c_total > 0 else 0.5

        # Simple weighted average
        predicted = 0.6 * base_probability + 0.4 * course_rate

        # Store prediction
        prediction = UserPrediction(
            user_id=user_id,
            prediction_type=PredictionType.COMPLETION_PROBABILITY,
            target_id=course_id,
            target_type="course",
            predicted_value=predicted,
            confidence=0.7 if total >= 5 else 0.4,
            model_version="1.0",
            valid_until=utc_now() + timedelta(days=30)
        )
        self.session.add(prediction)
        await self.session.commit()

        return {
            "probability": round(predicted, 2),
            "confidence": prediction.confidence,
            "factors": {
                "user_completion_rate": round(base_probability, 2),
                "course_completion_rate": round(course_rate, 2)
            }
        }

    async def assess_dropout_risk(
        self,
        user_id: int,
        enrollment_id: Optional[int] = None
    ) -> Dict:
        """Assess dropout risk for user."""
        risk_factors = []
        risk_score = 0.0

        # Factor 1: Days since last activity
        last_activity = await self.session.execute(
            select(func.max(UserCourseInteraction.last_accessed_at))
            .where(UserCourseInteraction.user_id == user_id)
        )
        last_access = last_activity.scalar()

        if last_access:
            days_inactive = (utc_now() - last_access).days
            if days_inactive > 14:
                risk_factors.append({
                    "factor": "inactivity",
                    "value": days_inactive,
                    "weight": 0.3
                })
                risk_score += 0.3
            elif days_inactive > 7:
                risk_factors.append({
                    "factor": "low_activity",
                    "value": days_inactive,
                    "weight": 0.15
                })
                risk_score += 0.15

        # Factor 2: In-progress courses with no recent progress
        stalled = await self.session.execute(
            select(func.count(Enrollment.id))
            .where(
                Enrollment.user_id == user_id,
                Enrollment.status == "active",
                Enrollment.updated_at < utc_now() - timedelta(days=7)
            )
        )
        stalled_count = stalled.scalar() or 0

        if stalled_count > 0:
            risk_factors.append({
                "factor": "stalled_courses",
                "value": stalled_count,
                "weight": 0.2
            })
            risk_score += min(0.2 * stalled_count, 0.4)

        # Factor 3: Low quiz scores
        recent_quizzes = await self.session.execute(
            select(func.avg(QuizAttempt.score))
            .where(
                QuizAttempt.user_id == user_id,
                QuizAttempt.created_at > utc_now() - timedelta(days=30)
            )
        )
        avg_score = recent_quizzes.scalar()

        if avg_score is not None and avg_score < 60:
            risk_factors.append({
                "factor": "low_quiz_scores",
                "value": avg_score,
                "weight": 0.2
            })
            risk_score += 0.2

        # Determine risk level
        if risk_score >= 0.6:
            risk_level = "critical"
        elif risk_score >= 0.4:
            risk_level = "high"
        elif risk_score >= 0.2:
            risk_level = "medium"
        else:
            risk_level = "low"

        # Create alert if high risk
        if risk_level in ["high", "critical"]:
            alert = DropoutRiskAlert(
                user_id=user_id,
                enrollment_id=enrollment_id,
                risk_score=risk_score,
                risk_level=risk_level,
                risk_factors_json=json.dumps(risk_factors),
                recommended_actions_json=json.dumps(
                    self._get_recommended_actions(risk_factors)
                )
            )
            self.session.add(alert)
            await self.session.commit()

        return {
            "risk_score": round(risk_score, 2),
            "risk_level": risk_level,
            "risk_factors": risk_factors,
            "recommended_actions": self._get_recommended_actions(risk_factors)
        }

    def _get_recommended_actions(self, risk_factors: List[Dict]) -> List[str]:
        """Get recommended actions based on risk factors."""
        actions = []

        for factor in risk_factors:
            if factor["factor"] == "inactivity":
                actions.append("send_reminder_notification")
                actions.append("offer_support_session")
            elif factor["factor"] == "stalled_courses":
                actions.append("simplify_learning_path")
                actions.append("schedule_check_in")
            elif factor["factor"] == "low_quiz_scores":
                actions.append("provide_additional_resources")
                actions.append("suggest_review_materials")

        return list(set(actions))

    async def get_dropout_alerts(
        self,
        risk_level: Optional[str] = None,
        status: str = "active",
        skip: int = 0,
        limit: int = 50
    ) -> List[DropoutRiskAlert]:
        """Get dropout risk alerts for admin review."""
        query = select(DropoutRiskAlert).where(
            DropoutRiskAlert.status == status
        )

        if risk_level:
            query = query.where(DropoutRiskAlert.risk_level == risk_level)

        query = query.order_by(
            DropoutRiskAlert.risk_score.desc()
        ).offset(skip).limit(limit)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def resolve_alert(
        self,
        alert_id: int,
        resolved_by: int,
        notes: Optional[str] = None
    ) -> Optional[DropoutRiskAlert]:
        """Resolve dropout risk alert."""
        result = await self.session.execute(
            select(DropoutRiskAlert).where(DropoutRiskAlert.id == alert_id)
        )
        alert = result.scalar_one_or_none()
        if not alert:
            return None

        alert.status = "resolved"
        alert.resolved_at = utc_now()
        alert.resolved_by = resolved_by
        alert.resolution_notes = notes
        alert.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(alert)
        return alert

    # ============ Learning Analytics Summary ============

    async def compute_user_analytics(
        self,
        user_id: int,
        period: str = "weekly"
    ) -> LearningAnalyticsSummary:
        """Compute learning analytics summary for user."""
        now = utc_now()

        if period == "daily":
            period_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            period_end = period_start + timedelta(days=1)
        elif period == "weekly":
            period_start = now - timedelta(days=now.weekday())
            period_start = period_start.replace(hour=0, minute=0, second=0, microsecond=0)
            period_end = period_start + timedelta(days=7)
        else:  # monthly
            period_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            if now.month == 12:
                period_end = now.replace(year=now.year + 1, month=1, day=1)
            else:
                period_end = now.replace(month=now.month + 1, day=1)

        # Get interactions in period
        interactions = await self.session.execute(
            select(UserCourseInteraction)
            .where(
                UserCourseInteraction.user_id == user_id,
                UserCourseInteraction.updated_at >= period_start,
                UserCourseInteraction.updated_at < period_end
            )
        )
        user_interactions = list(interactions.scalars().all())

        # Calculate metrics
        active_days = len(set(
            i.last_accessed_at.date()
            for i in user_interactions
            if i.last_accessed_at
        ))

        total_time = sum(i.time_spent_minutes for i in user_interactions)
        courses_started = sum(1 for i in user_interactions if i.started)
        courses_completed = sum(1 for i in user_interactions if i.completed)

        # Quiz stats
        quizzes = await self.session.execute(
            select(QuizAttempt)
            .where(
                QuizAttempt.user_id == user_id,
                QuizAttempt.created_at >= period_start,
                QuizAttempt.created_at < period_end
            )
        )
        quiz_list = list(quizzes.scalars().all())
        quizzes_taken = len(quiz_list)
        avg_quiz_score = (
            sum(q.score or 0 for q in quiz_list) / quizzes_taken
            if quizzes_taken > 0 else None
        )

        # Engagement score (0-100)
        engagement_score = min(100, (
            active_days * 10 +
            min(total_time / 60, 10) * 5 +
            courses_completed * 15 +
            quizzes_taken * 5
        ))

        summary = LearningAnalyticsSummary(
            user_id=user_id,
            period=period,
            period_start=period_start,
            period_end=period_end,
            active_days=active_days,
            total_sessions=len(user_interactions),
            total_time_minutes=total_time,
            avg_session_minutes=total_time / len(user_interactions) if user_interactions else 0,
            courses_started=courses_started,
            courses_completed=courses_completed,
            quizzes_taken=quizzes_taken,
            avg_quiz_score=avg_quiz_score,
            engagement_score=engagement_score
        )
        self.session.add(summary)
        await self.session.commit()
        await self.session.refresh(summary)
        return summary

    # ============ Model Metadata ============

    async def get_active_models(self) -> List[MLModelMetadata]:
        """Get active ML models."""
        result = await self.session.execute(
            select(MLModelMetadata).where(MLModelMetadata.is_active == True)
        )
        return list(result.scalars().all())

    async def register_model(
        self,
        model_name: str,
        model_type: str,
        version: str,
        algorithm: str,
        **kwargs
    ) -> MLModelMetadata:
        """Register new ML model."""
        model = MLModelMetadata(
            model_name=model_name,
            model_type=model_type,
            version=version,
            algorithm=algorithm,
            training_date=utc_now(),
            **kwargs
        )
        self.session.add(model)
        await self.session.commit()
        await self.session.refresh(model)
        return model

    # ============ Statistics ============

    async def get_stats(self) -> Dict:
        """Get ML service statistics."""
        # Total recommendations
        total_recs = await self.session.execute(
            select(func.count(CourseRecommendation.id))
        )

        # Clicked recommendations
        clicked = await self.session.execute(
            select(func.count(CourseRecommendation.id))
            .where(CourseRecommendation.clicked_at.isnot(None))
        )

        # Enrolled from recommendations
        enrolled = await self.session.execute(
            select(func.count(CourseRecommendation.id))
            .where(CourseRecommendation.enrolled_at.isnot(None))
        )

        # Active alerts
        alerts = await self.session.execute(
            select(func.count(DropoutRiskAlert.id))
            .where(DropoutRiskAlert.status == "active")
        )

        total = total_recs.scalar() or 0
        click_count = clicked.scalar() or 0
        enroll_count = enrolled.scalar() or 0

        return {
            "total_recommendations": total,
            "click_rate": round(click_count / total, 2) if total > 0 else 0,
            "conversion_rate": round(enroll_count / total, 2) if total > 0 else 0,
            "active_dropout_alerts": alerts.scalar() or 0
        }
