"""
Firebase Cloud Messaging (FCM) service for push notifications.
"""

import logging
import json
from typing import Optional, List, Dict, Any
from dataclasses import dataclass

from app.core.config import settings

logger = logging.getLogger(__name__)

# Firebase app instance (initialized lazily)
_firebase_app = None


def _get_firebase_app():
    """Get or initialize Firebase app."""
    global _firebase_app

    if _firebase_app is not None:
        return _firebase_app

    if not settings.FIREBASE_CREDENTIALS_FILE:
        logger.warning("Firebase credentials not configured")
        return None

    try:
        import firebase_admin
        from firebase_admin import credentials

        # Initialize with credentials file
        cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS_FILE)
        _firebase_app = firebase_admin.initialize_app(cred, {
            'projectId': settings.FIREBASE_PROJECT_ID
        })
        logger.info("Firebase app initialized successfully")
        return _firebase_app

    except Exception as e:
        logger.error(f"Failed to initialize Firebase: {e}")
        return None


@dataclass
class PushNotificationResult:
    """Result of sending push notification."""
    success: bool
    token: str
    message_id: Optional[str] = None
    error: Optional[str] = None
    should_deactivate_token: bool = False


class FirebaseService:
    """Service for sending push notifications via Firebase Cloud Messaging."""

    def __init__(self):
        self._app = None

    @property
    def app(self):
        """Lazy-load Firebase app."""
        if self._app is None:
            self._app = _get_firebase_app()
        return self._app

    @property
    def is_available(self) -> bool:
        """Check if Firebase is configured and available."""
        return self.app is not None

    async def send_notification(
        self,
        token: str,
        title: str,
        body: str,
        data: Optional[Dict[str, str]] = None,
        image_url: Optional[str] = None,
        badge: Optional[int] = None,
        sound: str = "default",
        priority: str = "high"
    ) -> PushNotificationResult:
        """
        Send push notification to a single device.

        Args:
            token: FCM device token
            title: Notification title
            body: Notification body
            data: Custom data payload
            image_url: Image URL for rich notification
            badge: iOS badge number
            sound: Notification sound
            priority: Message priority (high, normal)

        Returns:
            PushNotificationResult with success status and details
        """
        if not self.is_available:
            return PushNotificationResult(
                success=False,
                token=token,
                error="Firebase not configured"
            )

        try:
            from firebase_admin import messaging

            # Build Android config
            android_config = messaging.AndroidConfig(
                priority=priority,
                notification=messaging.AndroidNotification(
                    icon="ic_notification",
                    color="#4A90D9",
                    sound=sound,
                    default_sound=True if sound == "default" else False,
                    image=image_url
                )
            )

            # Build iOS (APNs) config
            apns_config = messaging.APNSConfig(
                payload=messaging.APNSPayload(
                    aps=messaging.Aps(
                        sound=sound,
                        badge=badge,
                        mutable_content=True if image_url else False
                    )
                ),
                fcm_options=messaging.APNSFCMOptions(
                    image=image_url
                ) if image_url else None
            )

            # Build web config
            web_config = messaging.WebpushConfig(
                notification=messaging.WebpushNotification(
                    icon="/icon-192x192.png",
                    badge="/badge.png",
                    image=image_url
                )
            )

            # Build notification
            notification = messaging.Notification(
                title=title,
                body=body,
                image=image_url
            )

            # Build message
            message = messaging.Message(
                token=token,
                notification=notification,
                data=data or {},
                android=android_config,
                apns=apns_config,
                webpush=web_config
            )

            # Send
            response = messaging.send(message)

            logger.info(f"Push notification sent: {response}")
            return PushNotificationResult(
                success=True,
                token=token,
                message_id=response
            )

        except Exception as e:
            error_str = str(e)
            logger.error(f"Push notification failed: {error_str}")

            # Check if token should be deactivated
            should_deactivate = self._should_deactivate_token(error_str)

            return PushNotificationResult(
                success=False,
                token=token,
                error=error_str,
                should_deactivate_token=should_deactivate
            )

    async def send_multicast(
        self,
        tokens: List[str],
        title: str,
        body: str,
        data: Optional[Dict[str, str]] = None,
        image_url: Optional[str] = None
    ) -> Dict[str, PushNotificationResult]:
        """
        Send push notification to multiple devices.

        Args:
            tokens: List of FCM device tokens (max 500)
            title: Notification title
            body: Notification body
            data: Custom data payload
            image_url: Image URL for rich notification

        Returns:
            Dict mapping token to PushNotificationResult
        """
        if not self.is_available:
            return {
                token: PushNotificationResult(
                    success=False,
                    token=token,
                    error="Firebase not configured"
                )
                for token in tokens
            }

        if not tokens:
            return {}

        # FCM allows max 500 tokens per multicast
        if len(tokens) > 500:
            logger.warning(f"Truncating {len(tokens)} tokens to 500 for multicast")
            tokens = tokens[:500]

        try:
            from firebase_admin import messaging

            # Build notification
            notification = messaging.Notification(
                title=title,
                body=body,
                image=image_url
            )

            # Build message
            message = messaging.MulticastMessage(
                tokens=tokens,
                notification=notification,
                data=data or {}
            )

            # Send
            response = messaging.send_multicast(message)

            # Process results
            results = {}
            for idx, send_response in enumerate(response.responses):
                token = tokens[idx]
                if send_response.success:
                    results[token] = PushNotificationResult(
                        success=True,
                        token=token,
                        message_id=send_response.message_id
                    )
                else:
                    error_str = str(send_response.exception) if send_response.exception else "Unknown error"
                    results[token] = PushNotificationResult(
                        success=False,
                        token=token,
                        error=error_str,
                        should_deactivate_token=self._should_deactivate_token(error_str)
                    )

            logger.info(
                f"Multicast sent: {response.success_count} success, "
                f"{response.failure_count} failed"
            )
            return results

        except Exception as e:
            logger.error(f"Multicast push failed: {e}")
            return {
                token: PushNotificationResult(
                    success=False,
                    token=token,
                    error=str(e)
                )
                for token in tokens
            }

    async def send_topic(
        self,
        topic: str,
        title: str,
        body: str,
        data: Optional[Dict[str, str]] = None,
        image_url: Optional[str] = None
    ) -> bool:
        """
        Send push notification to a topic.

        Args:
            topic: Topic name (e.g., "news", "store_123")
            title: Notification title
            body: Notification body
            data: Custom data payload
            image_url: Image URL

        Returns:
            True if sent successfully
        """
        if not self.is_available:
            logger.warning("Firebase not available for topic message")
            return False

        try:
            from firebase_admin import messaging

            message = messaging.Message(
                topic=topic,
                notification=messaging.Notification(
                    title=title,
                    body=body,
                    image=image_url
                ),
                data=data or {}
            )

            response = messaging.send(message)
            logger.info(f"Topic notification sent: {response}")
            return True

        except Exception as e:
            logger.error(f"Topic push failed: {e}")
            return False

    async def subscribe_to_topic(
        self,
        tokens: List[str],
        topic: str
    ) -> Dict[str, bool]:
        """
        Subscribe tokens to a topic.

        Args:
            tokens: FCM device tokens
            topic: Topic name

        Returns:
            Dict mapping token to success status
        """
        if not self.is_available:
            return {token: False for token in tokens}

        try:
            from firebase_admin import messaging

            response = messaging.subscribe_to_topic(tokens, topic)

            results = {}
            for idx, error in enumerate(response.errors):
                token = tokens[idx] if idx < len(tokens) else None
                if token:
                    results[token] = error is None

            # Mark successful ones
            for token in tokens:
                if token not in results:
                    results[token] = True

            logger.info(f"Subscribed {response.success_count} tokens to topic {topic}")
            return results

        except Exception as e:
            logger.error(f"Topic subscribe failed: {e}")
            return {token: False for token in tokens}

    async def unsubscribe_from_topic(
        self,
        tokens: List[str],
        topic: str
    ) -> Dict[str, bool]:
        """
        Unsubscribe tokens from a topic.

        Args:
            tokens: FCM device tokens
            topic: Topic name

        Returns:
            Dict mapping token to success status
        """
        if not self.is_available:
            return {token: False for token in tokens}

        try:
            from firebase_admin import messaging

            response = messaging.unsubscribe_from_topic(tokens, topic)

            results = {}
            for idx, error in enumerate(response.errors):
                token = tokens[idx] if idx < len(tokens) else None
                if token:
                    results[token] = error is None

            for token in tokens:
                if token not in results:
                    results[token] = True

            logger.info(f"Unsubscribed {response.success_count} tokens from topic {topic}")
            return results

        except Exception as e:
            logger.error(f"Topic unsubscribe failed: {e}")
            return {token: False for token in tokens}

    def _should_deactivate_token(self, error_message: str) -> bool:
        """
        Check if error indicates token should be deactivated.

        These errors mean the token is no longer valid:
        - Unregistered: App was uninstalled
        - InvalidRegistration: Token format is invalid
        - NotRegistered: Token is no longer valid
        """
        deactivate_errors = [
            "Unregistered",
            "InvalidRegistration",
            "NotRegistered",
            "registration-token-not-registered",
            "invalid-registration-token"
        ]
        return any(err in error_message for err in deactivate_errors)


# Global Firebase service instance
firebase_service = FirebaseService()
