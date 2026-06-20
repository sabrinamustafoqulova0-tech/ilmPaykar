"""
Celery tasks for news module.
"""

import logging
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="news.publish_scheduled")
def publish_scheduled_posts_task():
    """
    Celery task to publish scheduled posts.
    Should run every minute via celery beat.
    """
    import asyncio
    from app.core.database import async_session_maker
    from app.services.news_scheduler_service import NewsSchedulerService

    async def _run():
        async with async_session_maker() as session:
            service = NewsSchedulerService(session)
            result = await service.publish_scheduled_posts()
            return result

    try:
        result = asyncio.run(_run())

        if result["published_count"] > 0:
            logger.info(
                f"Published {result['published_count']} scheduled posts: {result['published_ids']}"
            )

        if result["failed_count"] > 0:
            logger.error(
                f"Failed to publish {result['failed_count']} posts: {result['failed']}"
            )

        return result

    except Exception as e:
        logger.error(f"Error in publish_scheduled_posts_task: {e}")
        raise


@shared_task(name="news.cleanup_old_views")
def cleanup_old_views_task(days_to_keep: int = 90):
    """
    Cleanup old view records to save space.
    Keeps aggregated counts in posts, removes detail records.
    """
    import asyncio
    from datetime import timedelta
    from sqlmodel import delete
    from app.core.database import async_session_maker
    from app.models.news import NewsView
    from app.utils.datetime_utils import utc_now

    async def _run():
        async with async_session_maker() as session:
            cutoff = utc_now() - timedelta(days=days_to_keep)

            result = await session.execute(
                delete(NewsView).where(NewsView.viewed_at < cutoff)
            )
            await session.commit()

            return result.rowcount

    try:
        deleted = asyncio.run(_run())
        logger.info(f"Cleaned up {deleted} old news view records")
        return {"deleted": deleted}

    except Exception as e:
        logger.error(f"Error in cleanup_old_views_task: {e}")
        raise
