"""
WebSocket endpoints for real-time communication.
"""

import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.websocket import (
    manager,
    authenticate_websocket,
    WSEventType,
    WebSocketConnection,
)
from app.core.database import get_session

logger = logging.getLogger(__name__)

router = APIRouter()


@router.websocket("")
async def websocket_endpoint(websocket: WebSocket):
    """
    Main WebSocket endpoint for real-time communication.

    Authentication:
    - Pass JWT token via query parameter: ws://host/api/v1/ws?token=xxx
    - Or send as first message: {"token": "xxx"}

    Supported incoming messages:
    - {"type": "ping"} - Heartbeat
    - {"type": "join_room", "room_id": "conversation:123"}
    - {"type": "leave_room", "room_id": "conversation:123"}
    - {"type": "typing_start", "conversation_id": 123}
    - {"type": "typing_stop", "conversation_id": 123}
    - {"type": "mark_read", "conversation_id": 123, "message_id": 456}

    Outgoing message types:
    - presence: User online/offline status
    - new_message: New message in conversation
    - message_read: Message read receipt
    - typing_start/stop: Typing indicators
    - notification: New notification
    - achievement_unlocked: Gamification event
    - error: Error message
    """
    # Authenticate
    user_id = await authenticate_websocket(websocket)

    if not user_id:
        await websocket.close(code=4001, reason="Authentication required")
        return

    # Connect
    connection = await manager.connect(websocket, user_id)

    try:
        # Send connection confirmation
        await websocket.send_json({
            "type": "connected",
            "user_id": user_id,
            "timestamp": datetime.now(timezone.utc).isoformat()
        })

        # Main message loop
        while True:
            try:
                data = await websocket.receive_text()
                message = json.loads(data)
                await handle_message(connection, message)

            except json.JSONDecodeError:
                await websocket.send_json({
                    "type": WSEventType.ERROR,
                    "error": "Invalid JSON"
                })

    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected: user_id={user_id}")
    except Exception as e:
        logger.error(f"WebSocket error for user {user_id}: {e}")
    finally:
        await manager.disconnect(connection)


async def handle_message(connection: WebSocketConnection, message: dict):
    """
    Handle incoming WebSocket message.

    Args:
        connection: The WebSocket connection
        message: Parsed message data
    """
    msg_type = message.get("type")

    if msg_type == "ping":
        # Heartbeat
        await connection.websocket.send_json({
            "type": "pong",
            "timestamp": datetime.now(timezone.utc).isoformat()
        })

    elif msg_type == "join_room":
        room_id = message.get("room_id")
        if room_id:
            await manager.join_room(connection, room_id)
            await connection.websocket.send_json({
                "type": "room_joined",
                "room_id": room_id
            })

    elif msg_type == "leave_room":
        room_id = message.get("room_id")
        if room_id:
            await manager.leave_room(connection, room_id)
            await connection.websocket.send_json({
                "type": "room_left",
                "room_id": room_id
            })

    elif msg_type == "typing_start":
        conversation_id = message.get("conversation_id")
        if conversation_id:
            room_id = f"conversation:{conversation_id}"
            await manager.broadcast_to_room(
                room_id,
                {
                    "type": WSEventType.TYPING_START,
                    "conversation_id": conversation_id,
                    "user_id": connection.user_id,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                },
                exclude_user=connection.user_id
            )

    elif msg_type == "typing_stop":
        conversation_id = message.get("conversation_id")
        if conversation_id:
            room_id = f"conversation:{conversation_id}"
            await manager.broadcast_to_room(
                room_id,
                {
                    "type": WSEventType.TYPING_STOP,
                    "conversation_id": conversation_id,
                    "user_id": connection.user_id,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                },
                exclude_user=connection.user_id
            )

    elif msg_type == "mark_read":
        conversation_id = message.get("conversation_id")
        message_id = message.get("message_id")
        if conversation_id and message_id:
            room_id = f"conversation:{conversation_id}"
            await manager.broadcast_to_room(
                room_id,
                {
                    "type": WSEventType.MESSAGE_READ,
                    "conversation_id": conversation_id,
                    "message_id": message_id,
                    "user_id": connection.user_id,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                },
                exclude_user=connection.user_id
            )

    elif msg_type == "get_online_users":
        # Return list of online users
        online_users = manager.get_online_users()
        await connection.websocket.send_json({
            "type": "online_users",
            "users": online_users
        })

    else:
        await connection.websocket.send_json({
            "type": WSEventType.ERROR,
            "error": f"Unknown message type: {msg_type}"
        })


# Helper functions for sending WebSocket messages from other parts of the app

async def send_new_message_notification(
    conversation_id: int,
    message_data: dict,
    sender_id: int,
    recipient_ids: list[int]
):
    """
    Send new message notification via WebSocket.

    Args:
        conversation_id: Conversation ID
        message_data: Message data to send
        sender_id: Sender user ID
        recipient_ids: List of recipient user IDs
    """
    event = {
        "type": WSEventType.NEW_MESSAGE,
        "conversation_id": conversation_id,
        "message": message_data,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    await manager.broadcast_to_users(recipient_ids, event, exclude_user=sender_id)


async def send_notification(user_id: int, notification_data: dict):
    """
    Send notification via WebSocket.

    Args:
        user_id: Target user ID
        notification_data: Notification data
    """
    event = {
        "type": WSEventType.NOTIFICATION,
        "notification": notification_data,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    await manager.send_personal(user_id, event)


async def send_achievement_unlocked(user_id: int, achievement_data: dict):
    """
    Send achievement unlock notification.

    Args:
        user_id: User who earned the achievement
        achievement_data: Achievement details
    """
    event = {
        "type": WSEventType.ACHIEVEMENT_UNLOCKED,
        "achievement": achievement_data,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    await manager.send_personal(user_id, event)


async def send_progress_update(user_id: int, progress_data: dict):
    """
    Send progress update notification.

    Args:
        user_id: User ID
        progress_data: Progress details
    """
    event = {
        "type": WSEventType.PROGRESS_UPDATE,
        "progress": progress_data,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    await manager.send_personal(user_id, event)
