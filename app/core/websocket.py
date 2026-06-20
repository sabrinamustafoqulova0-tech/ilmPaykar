"""
WebSocket manager for real-time communication.
Handles connections, broadcasting, and room management.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Optional
from dataclasses import dataclass, field

from fastapi import WebSocket, WebSocketDisconnect
from jose import JWTError, jwt

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class WebSocketConnection:
    """Represents a single WebSocket connection."""
    websocket: WebSocket
    user_id: int
    connected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    rooms: set = field(default_factory=set)


class ConnectionManager:
    """
    Manages WebSocket connections and message broadcasting.

    Features:
    - User-based connections (one user can have multiple connections)
    - Room-based messaging (conversations, channels)
    - Presence tracking (online/offline status)
    - Message broadcasting
    """

    def __init__(self):
        # user_id -> list of connections (user can have multiple devices)
        self.active_connections: dict[int, list[WebSocketConnection]] = {}
        # room_id -> set of user_ids
        self.rooms: dict[str, set[int]] = {}
        # Lock for thread-safe operations
        self._lock = asyncio.Lock()

    async def connect(
        self,
        websocket: WebSocket,
        user_id: int
    ) -> WebSocketConnection:
        """
        Accept a new WebSocket connection.

        Args:
            websocket: The WebSocket instance
            user_id: Authenticated user ID

        Returns:
            WebSocketConnection object
        """
        await websocket.accept()

        connection = WebSocketConnection(
            websocket=websocket,
            user_id=user_id
        )

        async with self._lock:
            if user_id not in self.active_connections:
                self.active_connections[user_id] = []
                # User just came online - notify others
                await self._broadcast_presence(user_id, online=True)

            self.active_connections[user_id].append(connection)

        logger.info(f"WebSocket connected: user_id={user_id}, total_connections={len(self.active_connections)}")

        return connection

    async def disconnect(self, connection: WebSocketConnection):
        """
        Handle WebSocket disconnection.

        Args:
            connection: The connection to remove
        """
        user_id = connection.user_id

        async with self._lock:
            if user_id in self.active_connections:
                # Remove this specific connection
                self.active_connections[user_id] = [
                    c for c in self.active_connections[user_id]
                    if c.websocket != connection.websocket
                ]

                # Remove from all rooms
                for room_id in connection.rooms:
                    if room_id in self.rooms:
                        self.rooms[room_id].discard(user_id)

                # If no more connections, user is offline
                if not self.active_connections[user_id]:
                    del self.active_connections[user_id]
                    await self._broadcast_presence(user_id, online=False)

        logger.info(f"WebSocket disconnected: user_id={user_id}")

    async def join_room(self, connection: WebSocketConnection, room_id: str):
        """
        Add user to a room (e.g., conversation).

        Args:
            connection: The WebSocket connection
            room_id: Room identifier (e.g., "conversation:123")
        """
        async with self._lock:
            if room_id not in self.rooms:
                self.rooms[room_id] = set()

            self.rooms[room_id].add(connection.user_id)
            connection.rooms.add(room_id)

        logger.debug(f"User {connection.user_id} joined room {room_id}")

    async def leave_room(self, connection: WebSocketConnection, room_id: str):
        """
        Remove user from a room.

        Args:
            connection: The WebSocket connection
            room_id: Room identifier
        """
        async with self._lock:
            if room_id in self.rooms:
                self.rooms[room_id].discard(connection.user_id)
                if not self.rooms[room_id]:
                    del self.rooms[room_id]

            connection.rooms.discard(room_id)

        logger.debug(f"User {connection.user_id} left room {room_id}")

    async def send_personal(self, user_id: int, message: dict):
        """
        Send message to specific user (all their connections).

        Args:
            user_id: Target user ID
            message: Message data
        """
        if user_id not in self.active_connections:
            return

        message_json = json.dumps(message, ensure_ascii=False, default=str)

        for connection in self.active_connections[user_id]:
            try:
                await connection.websocket.send_text(message_json)
            except Exception as e:
                logger.error(f"Failed to send to user {user_id}: {e}")

    async def broadcast_to_room(
        self,
        room_id: str,
        message: dict,
        exclude_user: Optional[int] = None
    ):
        """
        Broadcast message to all users in a room.

        Args:
            room_id: Room identifier
            message: Message data
            exclude_user: User ID to exclude (e.g., sender)
        """
        if room_id not in self.rooms:
            return

        message_json = json.dumps(message, ensure_ascii=False, default=str)

        for user_id in self.rooms[room_id]:
            if user_id == exclude_user:
                continue

            if user_id in self.active_connections:
                for connection in self.active_connections[user_id]:
                    try:
                        await connection.websocket.send_text(message_json)
                    except Exception as e:
                        logger.error(f"Failed to broadcast to user {user_id}: {e}")

    async def broadcast_to_users(
        self,
        user_ids: list[int],
        message: dict,
        exclude_user: Optional[int] = None
    ):
        """
        Broadcast message to specific users.

        Args:
            user_ids: List of user IDs
            message: Message data
            exclude_user: User ID to exclude
        """
        message_json = json.dumps(message, ensure_ascii=False, default=str)

        for user_id in user_ids:
            if user_id == exclude_user:
                continue

            if user_id in self.active_connections:
                for connection in self.active_connections[user_id]:
                    try:
                        await connection.websocket.send_text(message_json)
                    except Exception as e:
                        logger.error(f"Failed to send to user {user_id}: {e}")

    async def broadcast_all(self, message: dict, exclude_user: Optional[int] = None):
        """
        Broadcast message to all connected users.

        Args:
            message: Message data
            exclude_user: User ID to exclude
        """
        message_json = json.dumps(message, ensure_ascii=False, default=str)

        for user_id, connections in self.active_connections.items():
            if user_id == exclude_user:
                continue

            for connection in connections:
                try:
                    await connection.websocket.send_text(message_json)
                except Exception as e:
                    logger.error(f"Failed to broadcast to user {user_id}: {e}")

    async def _broadcast_presence(self, user_id: int, online: bool):
        """
        Broadcast user presence change.

        Args:
            user_id: User who changed status
            online: True if came online, False if went offline
        """
        message = {
            "type": "presence",
            "user_id": user_id,
            "online": online,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

        # Broadcast to all connected users
        await self.broadcast_all(message, exclude_user=user_id)

    def is_online(self, user_id: int) -> bool:
        """Check if user is online."""
        return user_id in self.active_connections

    def get_online_users(self) -> list[int]:
        """Get list of online user IDs."""
        return list(self.active_connections.keys())

    def get_room_users(self, room_id: str) -> set[int]:
        """Get users in a room."""
        return self.rooms.get(room_id, set())

    def get_connection_count(self) -> int:
        """Get total number of connections."""
        return sum(len(conns) for conns in self.active_connections.values())


# Global connection manager instance
manager = ConnectionManager()


async def authenticate_websocket(websocket: WebSocket) -> Optional[int]:
    """
    Authenticate WebSocket connection using JWT token.

    Token can be passed via:
    - Query parameter: ?token=xxx
    - First message after connect

    Returns:
        User ID if authenticated, None otherwise
    """
    # Try query parameter first
    token = websocket.query_params.get("token")

    if not token:
        # Wait for token in first message
        try:
            data = await asyncio.wait_for(
                websocket.receive_text(),
                timeout=10.0
            )
            message = json.loads(data)
            token = message.get("token")
        except (asyncio.TimeoutError, json.JSONDecodeError):
            return None

    if not token:
        return None

    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM]
        )

        if payload.get("type") != "access":
            return None

        user_id = payload.get("sub")
        if user_id:
            return int(user_id)

    except JWTError:
        return None

    return None


# WebSocket event types
class WSEventType:
    """WebSocket event type constants."""

    # Presence
    PRESENCE = "presence"
    ONLINE = "online"
    OFFLINE = "offline"

    # Messenger
    NEW_MESSAGE = "new_message"
    MESSAGE_EDITED = "message_edited"
    MESSAGE_DELETED = "message_deleted"
    MESSAGE_READ = "message_read"
    TYPING_START = "typing_start"
    TYPING_STOP = "typing_stop"

    # Notifications
    NOTIFICATION = "notification"
    NOTIFICATION_READ = "notification_read"

    # Progress
    PROGRESS_UPDATE = "progress_update"
    COURSE_COMPLETED = "course_completed"

    # Gamification
    ACHIEVEMENT_UNLOCKED = "achievement_unlocked"
    LEVEL_UP = "level_up"
    POINTS_EARNED = "points_earned"

    # System
    ERROR = "error"
    PING = "ping"
    PONG = "pong"
