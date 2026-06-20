"""
Messenger models - conversations, messages, support tickets.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User


class ConversationType(str, Enum):
    """Type of conversation."""
    DIRECT = "direct"          # 1-on-1
    GROUP = "group"            # Group chat
    SUPPORT = "support"        # Support ticket


class MessageType(str, Enum):
    """Type of message."""
    TEXT = "text"
    IMAGE = "image"
    FILE = "file"
    SYSTEM = "system"          # System messages (user joined, etc.)


class TicketStatus(str, Enum):
    """Support ticket status."""
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    WAITING_USER = "waiting_user"
    RESOLVED = "resolved"
    CLOSED = "closed"


class TicketPriority(str, Enum):
    """Support ticket priority."""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class TicketCategory(str, Enum):
    """Support ticket category."""
    TECHNICAL = "technical"        # Technical issues
    CONTENT = "content"            # Course content questions
    ACCESS = "access"              # Access/permissions issues
    OTHER = "other"


class Conversation(SQLModel, table=True):
    """Chat conversation (direct or group)."""

    __tablename__ = "conversations"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Type
    conversation_type: ConversationType = Field(default=ConversationType.DIRECT)

    # For group chats
    title: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)
    avatar_url: Optional[str] = Field(default=None, max_length=500)

    # Creator (for groups)
    created_by: Optional[int] = Field(default=None, foreign_key="users.id")

    # Support ticket reference (if type is support)
    support_ticket_id: Optional[int] = Field(default=None, foreign_key="support_tickets.id")

    # Last message info (for sorting/preview)
    last_message_id: Optional[int] = Field(default=None)
    last_message_at: Optional[datetime] = Field(default=None, index=True)
    last_message_preview: Optional[str] = Field(default=None, max_length=100)

    # Settings
    is_archived: bool = Field(default=False)
    is_muted: bool = Field(default=False)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ConversationMember(SQLModel, table=True):
    """Conversation participant."""

    __tablename__ = "conversation_members"

    id: Optional[int] = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="conversations.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)

    # Role in group
    is_admin: bool = Field(default=False)

    # Notification settings
    is_muted: bool = Field(default=False)

    # Archive (per-user)
    is_archived: bool = Field(default=False)

    # Read status
    last_read_message_id: Optional[int] = Field(default=None)
    last_read_at: Optional[datetime] = Field(default=None)
    unread_count: int = Field(default=0)

    # Status
    is_active: bool = Field(default=True)
    left_at: Optional[datetime] = Field(default=None)

    # Timestamps
    joined_at: datetime = Field(default_factory=utc_now)


class Message(SQLModel, table=True):
    """Chat message."""

    __tablename__ = "messages"

    id: Optional[int] = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="conversations.id", index=True)
    sender_id: int = Field(foreign_key="users.id", index=True)

    # Content
    message_type: MessageType = Field(default=MessageType.TEXT)
    content: str = Field(max_length=4000)

    # Reply to
    reply_to_id: Optional[int] = Field(default=None, foreign_key="messages.id")

    # Forwarded from
    forwarded_from_id: Optional[int] = Field(default=None, foreign_key="messages.id")

    # Edit status
    is_edited: bool = Field(default=False)
    edited_at: Optional[datetime] = Field(default=None)

    # Delete status (soft delete)
    is_deleted: bool = Field(default=False)
    deleted_at: Optional[datetime] = Field(default=None)
    deleted_for_all: bool = Field(default=False)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)


class MessageAttachment(SQLModel, table=True):
    """Message attachment (file, image)."""

    __tablename__ = "message_attachments"

    id: Optional[int] = Field(default=None, primary_key=True)
    message_id: int = Field(foreign_key="messages.id", index=True)

    # File info
    file_name: str = Field(max_length=255)
    file_url: str = Field(max_length=500)
    file_size: int = Field(description="Size in bytes")
    mime_type: str = Field(max_length=100)

    # For images
    thumbnail_url: Optional[str] = Field(default=None, max_length=500)
    width: Optional[int] = Field(default=None)
    height: Optional[int] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)


class MessageRead(SQLModel, table=True):
    """Message read status (for detailed read receipts)."""

    __tablename__ = "message_reads"

    id: Optional[int] = Field(default=None, primary_key=True)
    message_id: int = Field(foreign_key="messages.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    read_at: datetime = Field(default_factory=utc_now)


class SupportTicket(SQLModel, table=True):
    """Support ticket for L&D help."""

    __tablename__ = "support_tickets"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Requester
    user_id: int = Field(foreign_key="users.id", index=True)

    # Ticket info
    ticket_number: str = Field(max_length=20, unique=True, index=True)
    subject: str = Field(max_length=255)
    category: TicketCategory = Field(default=TicketCategory.OTHER)
    priority: TicketPriority = Field(default=TicketPriority.NORMAL)

    # Status
    status: TicketStatus = Field(default=TicketStatus.OPEN, index=True)

    # Assignment
    assigned_to: Optional[int] = Field(default=None, foreign_key="users.id")
    assigned_at: Optional[datetime] = Field(default=None)

    # Resolution
    resolved_at: Optional[datetime] = Field(default=None)
    closed_at: Optional[datetime] = Field(default=None)
    resolution_note: Optional[str] = Field(default=None, max_length=1000)

    # Rating (after resolution)
    rating: Optional[int] = Field(default=None, description="1-5 stars")
    rating_comment: Optional[str] = Field(default=None, max_length=500)

    # Reference (if related to course, user, etc.)
    reference_type: Optional[str] = Field(default=None, max_length=50)
    reference_id: Optional[int] = Field(default=None)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)

    # First response time tracking
    first_response_at: Optional[datetime] = Field(default=None)


class TypingIndicator(SQLModel, table=True):
    """Typing indicator (ephemeral, cleaned periodically)."""

    __tablename__ = "typing_indicators"

    id: Optional[int] = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="conversations.id", index=True)
    user_id: int = Field(foreign_key="users.id")
    started_at: datetime = Field(default_factory=utc_now)


class UserOnlineStatus(SQLModel, table=True):
    """User online status."""

    __tablename__ = "user_online_status"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)
    is_online: bool = Field(default=False)
    last_seen_at: datetime = Field(default_factory=utc_now)
    current_conversation_id: Optional[int] = Field(default=None)


class ConversationAttachment(SQLModel, table=True):
    """
    File attachment uploaded to a conversation.
    Can be linked to a message after upload.
    """

    __tablename__ = "conversation_attachments"

    id: Optional[int] = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="conversations.id", index=True)
    uploader_id: int = Field(foreign_key="users.id", index=True)

    # File info
    filename: str = Field(max_length=255)
    file_path: str = Field(max_length=500, description="Path in storage")
    file_url: str = Field(max_length=500)
    file_type: str = Field(max_length=50, description="image, document, video")
    content_type: str = Field(max_length=100, description="MIME type")
    file_size: int = Field(description="Size in bytes")

    # Link to message (after sending)
    message_id: Optional[int] = Field(default=None, foreign_key="messages.id", index=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    deleted_at: Optional[datetime] = Field(default=None)
