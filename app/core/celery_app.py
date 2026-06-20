"""
Celery application configuration.
"""

from celery import Celery

from app.core.config import settings

# Create Celery app
celery_app = Celery(
    "paykar_ilm",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=[
        "app.tasks.notifications",
        "app.tasks.exports",
        "app.tasks.analytics",
        "app.tasks.email",
        "app.tasks.telegram",
        "app.tasks.media",
    ]
)

# Celery configuration
celery_app.conf.update(
    # Task settings
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Dushanbe",
    enable_utc=True,

    # Task execution settings
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,

    # Result backend settings
    result_expires=3600,  # 1 hour

    # Task routing
    task_routes={
        "app.tasks.notifications.*": {"queue": "notifications"},
        "app.tasks.exports.*": {"queue": "exports"},
        "app.tasks.analytics.*": {"queue": "analytics"},
        "app.tasks.email.*": {"queue": "email"},
        "app.tasks.telegram.*": {"queue": "telegram"},
        "app.tasks.media.*": {"queue": "media"},
        "telegram.*": {"queue": "telegram"},
        "tasks.send_email": {"queue": "email"},
        "tasks.check_deadlines": {"queue": "email"},
    },

    # Default queue
    task_default_queue="default",

    # Beat scheduler (for periodic tasks)
    beat_schedule={
        # Process push notification queue every 10 seconds
        "process-push-queue": {
            "task": "app.tasks.notifications.process_push_queue",
            "schedule": 10.0,  # Every 10 seconds
        },
        # Clean up old push queue items weekly (Sunday at 3:00 AM)
        "cleanup-push-queue": {
            "task": "app.tasks.notifications.cleanup_old_push_queue",
            "schedule": {
                "hour": 3,
                "minute": 0,
                "day_of_week": 0,  # Sunday
            },
        },
        # Send daily challenge notifications every day at 9:00 AM
        "send-daily-challenge-reminder": {
            "task": "app.tasks.notifications.send_daily_challenge_reminder",
            "schedule": {
                "hour": 9,
                "minute": 0,
            },
        },
        # Generate daily analytics at midnight
        "generate-daily-analytics": {
            "task": "app.tasks.analytics.generate_daily_stats",
            "schedule": {
                "hour": 0,
                "minute": 5,
            },
        },
        # Check deadlines and send reminders at 9:30 AM
        "check-deadlines": {
            "task": "tasks.check_deadlines",
            "schedule": {
                "hour": 9,
                "minute": 30,
            },
        },
        # Process Telegram notification queue every 15 seconds
        "process-telegram-queue": {
            "task": "telegram.process_notification_queue",
            "schedule": 15.0,
        },
        # Send Telegram daily digest at 8:00 AM
        "send-telegram-daily-digest": {
            "task": "telegram.send_daily_digest",
            "schedule": {
                "hour": 8,
                "minute": 0,
            },
        },
        # Cleanup old Telegram notifications weekly (Sunday at 4:00 AM)
        "cleanup-telegram-notifications": {
            "task": "telegram.cleanup_old_notifications",
            "schedule": {
                "hour": 4,
                "minute": 0,
                "day_of_week": 0,
            },
        },
    },
)


# Optional: Configure task time limits
celery_app.conf.task_time_limit = 300  # 5 minutes hard limit
celery_app.conf.task_soft_time_limit = 240  # 4 minutes soft limit
