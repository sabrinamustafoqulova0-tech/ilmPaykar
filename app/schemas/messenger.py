"""
Messenger schemas.
"""

from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List
from app.models.messenger import (
    ConversationType, MessageType, TicketStatus, TicketPriority, TicketCategory
)


# ============ Message Schemas ============

class MessageAttachmentRead(BaseModel):
    """Message attachment."""
    id: int
    file_name: str
    file_url: str
    file_size: int
    mime_type: str
    thumbnail_url: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None

    class Config:
        from_attributes = True


class MessageCreate(BaseModel):
    """Create a message."""
    content: str = Field(max_length=4000)
    message_type: MessageType = MessageType.TEXT
    reply_to_id: Optional[int] = None


class MessageRead(BaseModel):
    """Message response."""
    id: int
    conversation_id: int
    sender_id: int
    sender_name: Optional[str] = None
    sender_avatar: Optional[str] = None
    message_type: MessageType
    content: str
    reply_to_id: Optional[int] = None
    reply_preview: Optional[str] = None
    is_edited: bool
    is_deleted: bool
    attachments: List[MessageAttachmentRead] = []
    created_at: datetime

    class Config:
        from_attributes = True


class MessageUpdate(BaseModel):
    """Edit message."""
    content: str = Field(max_length=4000)


# ============ Conversation Schemas ============

class ConversationMemberRead(BaseModel):
    """Conversation member."""
    user_id: int
    user_name: str
    avatar_url: Optional[str] = None
    is_admin: bool
    is_online: bool = False
    last_seen_at: Optional[datetime] = None
    joined_at: datetime

    class Config:
        from_attributes = True


class ConversationCreate(BaseModel):
    """Create conversation."""
    conversation_type: ConversationType = ConversationType.DIRECT
    title: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)
    member_ids: List[int] = Field(min_length=1)


class ConversationRead(BaseModel):
    """Conversation summary."""
    id: int
    conversation_type: ConversationType
    title: Optional[str] = None
    description: Optional[str] = None
    avatar_url: Optional[str] = None

    # For direct chats - other user info
    other_user_id: Optional[int] = None
    other_user_name: Optional[str] = None
    other_user_avatar: Optional[str] = None
    other_user_online: Optional[bool] = None

    # Last message preview
    last_message_preview: Optional[str] = None
    last_message_at: Optional[datetime] = None
    last_message_sender_id: Optional[int] = None

    # Unread count
    unread_count: int = 0

    # Settings
    is_muted: bool = False
    is_archived: bool = False

    # Support ticket (if applicable)
    support_ticket_id: Optional[int] = None
    support_ticket_status: Optional[str] = None

    created_at: datetime

    class Config:
        from_attributes = True


class ConversationDetail(ConversationRead):
    """Conversation with members and messages."""
    members: List[ConversationMemberRead] = []
    messages: List[MessageRead] = []
    has_more_messages: bool = False


class ConversationUpdate(BaseModel):
    """Update conversation (group settings)."""
    title: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)


class ConversationAddMembers(BaseModel):
    """Add members to group."""
    user_ids: List[int]


# ============ Support Ticket Schemas ============

class SupportTicketCreate(BaseModel):
    """Create support ticket."""
    subject: str = Field(max_length=255)
    category: TicketCategory = TicketCategory.OTHER
    priority: TicketPriority = TicketPriority.NORMAL
    message: str = Field(max_length=4000, description="Initial message")
    reference_type: Optional[str] = Field(default=None, max_length=50)
    reference_id: Optional[int] = None


class SupportTicketRead(BaseModel):
    """Support ticket summary."""
    id: int
    ticket_number: str
    subject: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus

    # User info
    user_id: int
    user_name: Optional[str] = None

    # Assignment
    assigned_to: Optional[int] = None
    assigned_name: Optional[str] = None

    # Reference
    reference_type: Optional[str] = None
    reference_id: Optional[int] = None

    # Conversation
    conversation_id: Optional[int] = None
    unread_count: int = 0

    # Timestamps
    created_at: datetime
    first_response_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None

    # Rating
    rating: Optional[int] = None

    class Config:
        from_attributes = True


class SupportTicketDetail(SupportTicketRead):
    """Ticket with conversation."""
    resolution_note: Optional[str] = None
    rating_comment: Optional[str] = None
    messages: List[MessageRead] = []


class SupportTicketUpdate(BaseModel):
    """Update ticket (admin)."""
    status: Optional[TicketStatus] = None
    priority: Optional[TicketPriority] = None
    assigned_to: Optional[int] = None


class SupportTicketResolve(BaseModel):
    """Resolve ticket."""
    resolution_note: str = Field(max_length=1000)


class SupportTicketRate(BaseModel):
    """Rate resolved ticket."""
    rating: int = Field(ge=1, le=5)
    comment: Optional[str] = Field(default=None, max_length=500)


# ============ Queue/Stats Schemas ============

class SupportQueueStats(BaseModel):
    """Support queue statistics."""
    total_open: int
    total_in_progress: int
    total_waiting: int
    my_assigned: int
    avg_response_time_minutes: Optional[float] = None
    avg_resolution_time_hours: Optional[float] = None

    by_category: dict = {}
    by_priority: dict = {}


class TypingStatus(BaseModel):
    """Typing indicator."""
    conversation_id: int
    user_id: int
    user_name: str
    is_typing: bool


class OnlineStatusUpdate(BaseModel):
    """Update online status."""
    is_online: bool
    current_conversation_id: Optional[int] = None


class UnreadSummary(BaseModel):
    """Unread messages summary."""
    total_unread: int
    conversations_with_unread: int
    support_tickets_unread: int
