"""
Messenger service - conversations, messages, support tickets.
"""

import random
import string
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple
from app.utils.datetime_utils import utc_now
from sqlmodel import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.messenger import (
    Conversation, ConversationMember, Message, MessageAttachment,
    MessageRead, SupportTicket, TypingIndicator, UserOnlineStatus,
    ConversationAttachment,
    ConversationType, MessageType, TicketStatus, TicketPriority, TicketCategory
)
from app.models.user import User


class MessengerService:
    """Service for managing messenger."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Conversations ============

    async def get_user_conversations(
        self,
        user_id: int,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """Get user's conversations with last message preview."""
        # Get conversations where user is a member
        query = select(Conversation, ConversationMember).join(
            ConversationMember,
            ConversationMember.conversation_id == Conversation.id
        ).where(
            ConversationMember.user_id == user_id,
            ConversationMember.is_active == True
        )

        if not include_archived:
            query = query.where(ConversationMember.is_archived == False)

        query = query.order_by(Conversation.last_message_at.desc().nullslast())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        rows = result.all()

        conversations = []
        for conv, member in rows:
            conv_data = await self._build_conversation_response(conv, member, user_id)
            conversations.append(conv_data)

        return conversations

    async def get_conversation(
        self,
        conversation_id: int,
        user_id: int
    ) -> Optional[Dict[str, Any]]:
        """Get conversation details with member check."""
        # Verify user is a member
        member = await self._get_member(conversation_id, user_id)
        if not member or not member.is_active:
            return None

        # Get conversation
        query = select(Conversation).where(Conversation.id == conversation_id)
        result = await self.session.execute(query)
        conv = result.scalar_one_or_none()

        if not conv:
            return None

        return await self._build_conversation_response(conv, member, user_id)

    async def create_direct_conversation(
        self,
        user_id: int,
        other_user_id: int
    ) -> Tuple[Conversation, bool]:
        """Create or get existing direct conversation."""
        # Check if conversation already exists
        existing = await self._find_direct_conversation(user_id, other_user_id)
        if existing:
            return existing, False

        # Create new conversation
        conv = Conversation(
            conversation_type=ConversationType.DIRECT,
            created_by=user_id
        )
        self.session.add(conv)
        await self.session.flush()

        # Add both members
        for uid in [user_id, other_user_id]:
            member = ConversationMember(
                conversation_id=conv.id,
                user_id=uid,
                is_admin=False
            )
            self.session.add(member)

        await self.session.commit()
        await self.session.refresh(conv)

        return conv, True

    async def create_group_conversation(
        self,
        creator_id: int,
        title: str,
        member_ids: List[int],
        description: Optional[str] = None
    ) -> Conversation:
        """Create group conversation."""
        conv = Conversation(
            conversation_type=ConversationType.GROUP,
            title=title,
            description=description,
            created_by=creator_id
        )
        self.session.add(conv)
        await self.session.flush()

        # Add creator as admin
        creator_member = ConversationMember(
            conversation_id=conv.id,
            user_id=creator_id,
            is_admin=True
        )
        self.session.add(creator_member)

        # Add other members
        for uid in member_ids:
            if uid != creator_id:
                member = ConversationMember(
                    conversation_id=conv.id,
                    user_id=uid,
                    is_admin=False
                )
                self.session.add(member)

        # Add system message
        system_msg = Message(
            conversation_id=conv.id,
            sender_id=creator_id,
            message_type=MessageType.SYSTEM,
            content="Группа создана"
        )
        self.session.add(system_msg)

        await self.session.commit()
        await self.session.refresh(conv)

        return conv

    async def update_conversation(
        self,
        conversation_id: int,
        user_id: int,
        title: Optional[str] = None,
        description: Optional[str] = None
    ) -> Optional[Conversation]:
        """Update group conversation (admin only)."""
        member = await self._get_member(conversation_id, user_id)
        if not member or not member.is_admin:
            return None

        query = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.conversation_type == ConversationType.GROUP
        )
        result = await self.session.execute(query)
        conv = result.scalar_one_or_none()

        if not conv:
            return None

        if title is not None:
            conv.title = title
        if description is not None:
            conv.description = description

        conv.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(conv)

        return conv

    async def add_members(
        self,
        conversation_id: int,
        admin_user_id: int,
        new_user_ids: List[int]
    ) -> bool:
        """Add members to group (admin only)."""
        member = await self._get_member(conversation_id, admin_user_id)
        if not member or not member.is_admin:
            return False

        for uid in new_user_ids:
            existing = await self._get_member(conversation_id, uid)
            if existing:
                if not existing.is_active:
                    existing.is_active = True
                    existing.left_at = None
                continue

            new_member = ConversationMember(
                conversation_id=conversation_id,
                user_id=uid,
                is_admin=False
            )
            self.session.add(new_member)

        await self.session.commit()
        return True

    async def remove_member(
        self,
        conversation_id: int,
        admin_user_id: int,
        remove_user_id: int
    ) -> bool:
        """Remove member from group (admin only, or self-leave)."""
        if admin_user_id != remove_user_id:
            admin_member = await self._get_member(conversation_id, admin_user_id)
            if not admin_member or not admin_member.is_admin:
                return False

        member = await self._get_member(conversation_id, remove_user_id)
        if not member:
            return False

        member.is_active = False
        member.left_at = utc_now()
        await self.session.commit()

        return True

    async def archive_conversation(
        self,
        conversation_id: int,
        user_id: int,
        archive: bool = True
    ) -> bool:
        """Archive/unarchive conversation for user (per-user)."""
        member = await self._get_member(conversation_id, user_id)
        if not member or not member.is_active:
            return False

        member.is_archived = archive
        await self.session.commit()
        return True

    async def mute_conversation(
        self,
        conversation_id: int,
        user_id: int,
        mute: bool = True
    ) -> bool:
        """Mute/unmute conversation notifications."""
        member = await self._get_member(conversation_id, user_id)
        if not member:
            return False

        member.is_muted = mute
        await self.session.commit()
        return True

    # ============ Messages ============

    async def get_messages(
        self,
        conversation_id: int,
        user_id: int,
        before_id: Optional[int] = None,
        limit: int = 50
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """Get messages with pagination (cursor-based)."""
        member = await self._get_member(conversation_id, user_id)
        if not member or not member.is_active:
            return [], False

        query = select(Message).where(
            Message.conversation_id == conversation_id,
            Message.is_deleted == False
        )

        if before_id:
            query = query.where(Message.id < before_id)

        # Get one extra to check if there are more
        query = query.order_by(Message.created_at.desc()).limit(limit + 1)

        result = await self.session.execute(query)
        messages = list(result.scalars().all())

        has_more = len(messages) > limit
        if has_more:
            messages = messages[:limit]

        # Reverse to get chronological order
        messages.reverse()

        # Batch-load sender info and attachments to avoid N+1
        sender_ids = list({msg.sender_id for msg in messages})
        user_query = select(User).where(User.id.in_(sender_ids))
        user_result = await self.session.execute(user_query)
        users_by_id = {u.id: u for u in user_result.scalars().all()}

        msg_ids = [msg.id for msg in messages]
        reply_ids = [msg.reply_to_id for msg in messages if msg.reply_to_id]

        # Batch-load old attachments
        old_att_query = select(MessageAttachment).where(MessageAttachment.message_id.in_(msg_ids))
        old_att_result = await self.session.execute(old_att_query)
        old_atts_by_msg: Dict[int, list] = {}
        for a in old_att_result.scalars().all():
            old_atts_by_msg.setdefault(a.message_id, []).append(a)

        # Batch-load new attachments
        new_att_query = select(ConversationAttachment).where(
            ConversationAttachment.message_id.in_(msg_ids),
            ConversationAttachment.deleted_at.is_(None)
        )
        new_att_result = await self.session.execute(new_att_query)
        new_atts_by_msg: Dict[int, list] = {}
        for a in new_att_result.scalars().all():
            new_atts_by_msg.setdefault(a.message_id, []).append(a)

        # Batch-load reply previews
        reply_previews: Dict[int, str] = {}
        if reply_ids:
            reply_query = select(Message.id, Message.content).where(Message.id.in_(reply_ids))
            reply_result = await self.session.execute(reply_query)
            for row in reply_result.all():
                reply_previews[row[0]] = row[1][:100] if row[1] else None

        message_list = []
        for msg in messages:
            msg_data = self._build_message_response_from_cache(
                msg, users_by_id, old_atts_by_msg, new_atts_by_msg, reply_previews
            )
            message_list.append(msg_data)

        return message_list, has_more

    async def send_message(
        self,
        conversation_id: int,
        sender_id: int,
        content: str,
        message_type: MessageType = MessageType.TEXT,
        reply_to_id: Optional[int] = None,
        attachment_ids: Optional[List[int]] = None
    ) -> Optional[Message]:
        """Send a message with optional attachments."""
        member = await self._get_member(conversation_id, sender_id)
        if not member or not member.is_active:
            return None

        # Determine message type based on attachments if not specified
        if attachment_ids and message_type == MessageType.TEXT:
            # Get first attachment to determine type
            att_query = select(ConversationAttachment).where(
                ConversationAttachment.id == attachment_ids[0]
            )
            att_result = await self.session.execute(att_query)
            first_att = att_result.scalar_one_or_none()
            if first_att:
                if first_att.file_type == "image":
                    message_type = MessageType.IMAGE
                else:
                    message_type = MessageType.FILE

        # Create message
        message = Message(
            conversation_id=conversation_id,
            sender_id=sender_id,
            message_type=message_type,
            content=content,
            reply_to_id=reply_to_id
        )
        self.session.add(message)
        await self.session.flush()

        # Link attachments to message
        if attachment_ids:
            await self.link_attachments_to_message(message.id, attachment_ids)

        # Update conversation
        await self._update_conversation_last_message(conversation_id, message)

        # Increment unread for other members
        await self._increment_unread(conversation_id, sender_id)

        # Track first_response_at for support tickets
        await self._track_support_first_response(conversation_id, sender_id)

        await self.session.commit()
        await self.session.refresh(message)

        return message

    async def edit_message(
        self,
        message_id: int,
        user_id: int,
        new_content: str
    ) -> Optional[Message]:
        """Edit own message."""
        query = select(Message).where(
            Message.id == message_id,
            Message.sender_id == user_id,
            Message.is_deleted == False
        )
        result = await self.session.execute(query)
        message = result.scalar_one_or_none()

        if not message:
            return None

        # Can only edit within 24 hours
        if utc_now() - message.created_at > timedelta(hours=24):
            return None

        message.content = new_content
        message.is_edited = True
        message.edited_at = utc_now()

        await self.session.commit()
        await self.session.refresh(message)

        return message

    async def delete_message(
        self,
        message_id: int,
        user_id: int,
        for_all: bool = False
    ) -> bool:
        """Delete message (soft delete)."""
        query = select(Message).where(Message.id == message_id)
        result = await self.session.execute(query)
        message = result.scalar_one_or_none()

        if not message:
            return False

        # Check conversation membership
        member = await self._get_member(message.conversation_id, user_id)
        if not member or not member.is_active:
            return False

        # Only sender can delete
        if message.sender_id != user_id:
            return False

        message.is_deleted = True
        message.deleted_at = utc_now()
        message.deleted_for_all = for_all

        await self.session.commit()
        return True

    async def mark_as_read(
        self,
        conversation_id: int,
        user_id: int,
        up_to_message_id: Optional[int] = None
    ) -> int:
        """Mark messages as read."""
        member = await self._get_member(conversation_id, user_id)
        if not member:
            return 0

        # Get last message if not specified
        if not up_to_message_id:
            query = select(Message.id).where(
                Message.conversation_id == conversation_id
            ).order_by(Message.created_at.desc()).limit(1)
            result = await self.session.execute(query)
            row = result.first()
            if row:
                up_to_message_id = row[0]

        if not up_to_message_id:
            return 0

        # Update member read status
        member.last_read_message_id = up_to_message_id
        member.last_read_at = utc_now()
        old_unread = member.unread_count
        member.unread_count = 0

        await self.session.commit()
        return old_unread

    async def add_attachment(
        self,
        message_id: int,
        file_name: str,
        file_url: str,
        file_size: int,
        mime_type: str,
        thumbnail_url: Optional[str] = None,
        width: Optional[int] = None,
        height: Optional[int] = None
    ) -> MessageAttachment:
        """Add attachment to message."""
        attachment = MessageAttachment(
            message_id=message_id,
            file_name=file_name,
            file_url=file_url,
            file_size=file_size,
            mime_type=mime_type,
            thumbnail_url=thumbnail_url,
            width=width,
            height=height
        )
        self.session.add(attachment)
        await self.session.commit()
        await self.session.refresh(attachment)
        return attachment

    # ============ Support Tickets ============

    async def create_support_ticket(
        self,
        user_id: int,
        subject: str,
        message: str,
        category: TicketCategory = TicketCategory.OTHER,
        priority: TicketPriority = TicketPriority.NORMAL,
        reference_type: Optional[str] = None,
        reference_id: Optional[int] = None
    ) -> SupportTicket:
        """Create support ticket with conversation."""
        # Generate ticket number
        ticket_number = await self._generate_ticket_number()

        # Create ticket
        ticket = SupportTicket(
            user_id=user_id,
            ticket_number=ticket_number,
            subject=subject,
            category=category,
            priority=priority,
            reference_type=reference_type,
            reference_id=reference_id
        )
        self.session.add(ticket)
        await self.session.flush()

        # Create support conversation
        conv = Conversation(
            conversation_type=ConversationType.SUPPORT,
            title=f"[{ticket_number}] {subject}",
            created_by=user_id,
            support_ticket_id=ticket.id
        )
        self.session.add(conv)
        await self.session.flush()

        # Add user as member
        member = ConversationMember(
            conversation_id=conv.id,
            user_id=user_id,
            is_admin=False
        )
        self.session.add(member)

        # Send initial message
        msg = Message(
            conversation_id=conv.id,
            sender_id=user_id,
            message_type=MessageType.TEXT,
            content=message
        )
        self.session.add(msg)

        # Update conversation
        await self.session.flush()
        conv.last_message_id = msg.id
        conv.last_message_at = msg.created_at
        conv.last_message_preview = message[:100]

        await self.session.commit()
        await self.session.refresh(ticket)

        return ticket

    async def get_user_tickets(
        self,
        user_id: int,
        status: Optional[TicketStatus] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """Get user's support tickets."""
        query = select(SupportTicket).where(SupportTicket.user_id == user_id)

        if status:
            query = query.where(SupportTicket.status == status)

        query = query.order_by(SupportTicket.created_at.desc())
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        tickets = result.scalars().all()

        ticket_list = []
        for t in tickets:
            ticket_list.append(await self._build_ticket_response(t, for_user_id=user_id))

        return ticket_list

    async def get_support_queue(
        self,
        admin_user_id: Optional[int] = None,
        assigned_to: Optional[int] = None,
        status: Optional[TicketStatus] = None,
        category: Optional[TicketCategory] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """Get support queue (for L&D admins)."""
        query = select(SupportTicket)

        if assigned_to:
            query = query.where(SupportTicket.assigned_to == assigned_to)

        if status:
            query = query.where(SupportTicket.status == status)
        else:
            # By default, show open tickets
            query = query.where(SupportTicket.status.in_([
                TicketStatus.OPEN,
                TicketStatus.IN_PROGRESS,
                TicketStatus.WAITING_USER
            ]))

        if category:
            query = query.where(SupportTicket.category == category)

        # Sort by priority (urgent first) then by date
        query = query.order_by(
            SupportTicket.priority.desc(),
            SupportTicket.created_at
        )
        query = query.offset(offset).limit(limit)

        result = await self.session.execute(query)
        tickets = result.scalars().all()

        ticket_list = []
        for t in tickets:
            ticket_list.append(await self._build_ticket_response(t, for_user_id=admin_user_id))

        return ticket_list

    async def get_ticket(
        self,
        ticket_id: int,
        user_id: int,
        is_admin: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Get ticket details."""
        query = select(SupportTicket).where(SupportTicket.id == ticket_id)

        if not is_admin:
            query = query.where(SupportTicket.user_id == user_id)

        result = await self.session.execute(query)
        ticket = result.scalar_one_or_none()

        if not ticket:
            return None

        return await self._build_ticket_response(ticket, include_messages=True, for_user_id=user_id)

    async def assign_ticket(
        self,
        ticket_id: int,
        assigned_to: int
    ) -> Optional[SupportTicket]:
        """Assign ticket to support agent."""
        query = select(SupportTicket).where(SupportTicket.id == ticket_id)
        result = await self.session.execute(query)
        ticket = result.scalar_one_or_none()

        if not ticket:
            return None

        ticket.assigned_to = assigned_to
        ticket.assigned_at = utc_now()

        if ticket.status == TicketStatus.OPEN:
            ticket.status = TicketStatus.IN_PROGRESS

        # Add assignee to conversation
        conv_query = select(Conversation).where(Conversation.support_ticket_id == ticket_id)
        conv_result = await self.session.execute(conv_query)
        conv = conv_result.scalar_one_or_none()

        if conv:
            existing = await self._get_member(conv.id, assigned_to)
            if not existing:
                member = ConversationMember(
                    conversation_id=conv.id,
                    user_id=assigned_to,
                    is_admin=True
                )
                self.session.add(member)

        ticket.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(ticket)

        return ticket

    async def update_ticket_status(
        self,
        ticket_id: int,
        status: TicketStatus,
        resolution_note: Optional[str] = None
    ) -> Optional[SupportTicket]:
        """Update ticket status."""
        query = select(SupportTicket).where(SupportTicket.id == ticket_id)
        result = await self.session.execute(query)
        ticket = result.scalar_one_or_none()

        if not ticket:
            return None

        ticket.status = status

        if status == TicketStatus.RESOLVED:
            ticket.resolved_at = utc_now()
            if resolution_note:
                ticket.resolution_note = resolution_note
        elif status == TicketStatus.CLOSED:
            ticket.closed_at = utc_now()

        ticket.updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(ticket)

        return ticket

    async def rate_ticket(
        self,
        ticket_id: int,
        user_id: int,
        rating: int,
        comment: Optional[str] = None
    ) -> bool:
        """Rate resolved ticket."""
        query = select(SupportTicket).where(
            SupportTicket.id == ticket_id,
            SupportTicket.user_id == user_id,
            SupportTicket.status.in_([TicketStatus.RESOLVED, TicketStatus.CLOSED])
        )
        result = await self.session.execute(query)
        ticket = result.scalar_one_or_none()

        if not ticket:
            return False

        ticket.rating = rating
        ticket.rating_comment = comment
        await self.session.commit()

        return True

    async def get_queue_stats(self) -> Dict[str, Any]:
        """Get support queue statistics."""
        # Count by status
        open_count = await self._count_tickets(TicketStatus.OPEN)
        in_progress_count = await self._count_tickets(TicketStatus.IN_PROGRESS)
        waiting_count = await self._count_tickets(TicketStatus.WAITING_USER)

        # Count by category
        category_query = select(
            SupportTicket.category,
            func.count(SupportTicket.id)
        ).where(
            SupportTicket.status.in_([
                TicketStatus.OPEN, TicketStatus.IN_PROGRESS, TicketStatus.WAITING_USER
            ])
        ).group_by(SupportTicket.category)

        cat_result = await self.session.execute(category_query)
        by_category = {row[0].value: row[1] for row in cat_result.all()}

        # Count by priority
        priority_query = select(
            SupportTicket.priority,
            func.count(SupportTicket.id)
        ).where(
            SupportTicket.status.in_([
                TicketStatus.OPEN, TicketStatus.IN_PROGRESS, TicketStatus.WAITING_USER
            ])
        ).group_by(SupportTicket.priority)

        prio_result = await self.session.execute(priority_query)
        by_priority = {row[0].value: row[1] for row in prio_result.all()}

        return {
            "total_open": open_count,
            "total_in_progress": in_progress_count,
            "total_waiting": waiting_count,
            "by_category": by_category,
            "by_priority": by_priority
        }

    # ============ Online Status ============

    async def update_online_status(
        self,
        user_id: int,
        is_online: bool,
        current_conversation_id: Optional[int] = None
    ):
        """Update user's online status."""
        query = select(UserOnlineStatus).where(UserOnlineStatus.user_id == user_id)
        result = await self.session.execute(query)
        status = result.scalar_one_or_none()

        if status:
            status.is_online = is_online
            status.last_seen_at = utc_now()
            status.current_conversation_id = current_conversation_id
        else:
            status = UserOnlineStatus(
                user_id=user_id,
                is_online=is_online,
                current_conversation_id=current_conversation_id
            )
            self.session.add(status)

        await self.session.commit()

    async def get_online_status(self, user_ids: List[int]) -> Dict[int, Dict[str, Any]]:
        """Get online status for multiple users."""
        query = select(UserOnlineStatus).where(UserOnlineStatus.user_id.in_(user_ids))
        result = await self.session.execute(query)
        statuses = result.scalars().all()

        return {
            s.user_id: {
                "is_online": s.is_online,
                "last_seen_at": s.last_seen_at
            }
            for s in statuses
        }

    # ============ Unread Summary ============

    async def get_unread_summary(self, user_id: int) -> Dict[str, int]:
        """Get unread messages summary."""
        query = select(
            func.sum(ConversationMember.unread_count),
            func.count(ConversationMember.id).filter(ConversationMember.unread_count > 0)
        ).where(
            ConversationMember.user_id == user_id,
            ConversationMember.is_active == True
        )

        result = await self.session.execute(query)
        row = result.first()

        total_unread = row[0] or 0
        conversations_with_unread = row[1] or 0

        # Support tickets unread
        support_query = select(func.count(ConversationMember.id)).join(
            Conversation,
            Conversation.id == ConversationMember.conversation_id
        ).where(
            ConversationMember.user_id == user_id,
            ConversationMember.unread_count > 0,
            Conversation.conversation_type == ConversationType.SUPPORT
        )
        support_result = await self.session.execute(support_query)
        support_unread = support_result.scalar() or 0

        return {
            "total_unread": total_unread,
            "conversations_with_unread": conversations_with_unread,
            "support_tickets_unread": support_unread
        }

    # ============ File Attachments ============

    async def is_conversation_member(
        self,
        conversation_id: int,
        user_id: int
    ) -> bool:
        """Check if user is an active member of conversation."""
        member = await self._get_member(conversation_id, user_id)
        return member is not None and member.is_active

    async def create_attachment(
        self,
        conversation_id: int,
        uploader_id: int,
        filename: str,
        file_path: str,
        file_url: str,
        file_type: str,
        content_type: str,
        file_size: int
    ) -> ConversationAttachment:
        """Create attachment record for uploaded file."""
        attachment = ConversationAttachment(
            conversation_id=conversation_id,
            uploader_id=uploader_id,
            filename=filename,
            file_path=file_path,
            file_url=file_url,
            file_type=file_type,
            content_type=content_type,
            file_size=file_size
        )
        self.session.add(attachment)
        await self.session.commit()
        await self.session.refresh(attachment)
        return attachment

    async def get_attachment(
        self,
        attachment_id: int
    ) -> Optional[ConversationAttachment]:
        """Get attachment by ID."""
        query = select(ConversationAttachment).where(
            ConversationAttachment.id == attachment_id,
            ConversationAttachment.deleted_at.is_(None)
        )
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def delete_attachment(self, attachment_id: int) -> bool:
        """Soft delete attachment."""
        query = select(ConversationAttachment).where(
            ConversationAttachment.id == attachment_id
        )
        result = await self.session.execute(query)
        attachment = result.scalar_one_or_none()

        if not attachment:
            return False

        attachment.deleted_at = utc_now()
        await self.session.commit()
        return True

    async def link_attachments_to_message(
        self,
        message_id: int,
        attachment_ids: List[int]
    ) -> int:
        """Link attachments to a message after sending."""
        if not attachment_ids:
            return 0

        query = select(ConversationAttachment).where(
            ConversationAttachment.id.in_(attachment_ids),
            ConversationAttachment.message_id.is_(None),
            ConversationAttachment.deleted_at.is_(None)
        )
        result = await self.session.execute(query)
        attachments = result.scalars().all()

        count = 0
        for att in attachments:
            att.message_id = message_id
            count += 1

        if count > 0:
            await self.session.commit()

        return count

    async def get_message_attachments(
        self,
        message_id: int
    ) -> List[ConversationAttachment]:
        """Get all attachments for a message."""
        query = select(ConversationAttachment).where(
            ConversationAttachment.message_id == message_id,
            ConversationAttachment.deleted_at.is_(None)
        )
        result = await self.session.execute(query)
        return list(result.scalars().all())

    # ============ Private Helpers ============

    async def _get_member(
        self,
        conversation_id: int,
        user_id: int
    ) -> Optional[ConversationMember]:
        """Get conversation member."""
        query = select(ConversationMember).where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id == user_id
        )
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def _find_direct_conversation(
        self,
        user1_id: int,
        user2_id: int
    ) -> Optional[Conversation]:
        """Find existing direct conversation between two users."""
        # Find conversations where both users are members
        subquery1 = select(ConversationMember.conversation_id).where(
            ConversationMember.user_id == user1_id,
            ConversationMember.is_active == True
        )
        subquery2 = select(ConversationMember.conversation_id).where(
            ConversationMember.user_id == user2_id,
            ConversationMember.is_active == True
        )

        query = select(Conversation).where(
            Conversation.conversation_type == ConversationType.DIRECT,
            Conversation.id.in_(subquery1),
            Conversation.id.in_(subquery2)
        )

        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def _build_conversation_response(
        self,
        conv: Conversation,
        member: ConversationMember,
        user_id: int
    ) -> Dict[str, Any]:
        """Build conversation response with user info."""
        # Get last_message_sender_id
        last_message_sender_id = None
        if conv.last_message_id:
            lm_query = select(Message.sender_id).where(Message.id == conv.last_message_id)
            lm_result = await self.session.execute(lm_query)
            last_message_sender_id = lm_result.scalar_one_or_none()

        data = {
            "id": conv.id,
            "conversation_type": conv.conversation_type,
            "title": conv.title,
            "description": conv.description,
            "avatar_url": conv.avatar_url,
            "last_message_preview": conv.last_message_preview,
            "last_message_at": conv.last_message_at,
            "last_message_sender_id": last_message_sender_id,
            "unread_count": member.unread_count,
            "is_muted": member.is_muted,
            "is_archived": member.is_archived,
            "support_ticket_id": conv.support_ticket_id,
            "created_at": conv.created_at
        }

        # For direct chats, get other user info
        if conv.conversation_type == ConversationType.DIRECT:
            other_member_query = select(ConversationMember, User).join(
                User, User.id == ConversationMember.user_id
            ).where(
                ConversationMember.conversation_id == conv.id,
                ConversationMember.user_id != user_id
            )
            result = await self.session.execute(other_member_query)
            row = result.first()

            if row:
                other_member, other_user = row
                data["other_user_id"] = other_user.id
                data["other_user_name"] = other_user.full_name
                data["other_user_avatar"] = other_user.avatar_url if hasattr(other_user, 'avatar_url') else None

                # Get online status
                status = await self.get_online_status([other_user.id])
                if other_user.id in status:
                    data["other_user_online"] = status[other_user.id]["is_online"]

        # For support tickets, get ticket status
        if conv.support_ticket_id:
            ticket_query = select(SupportTicket.status).where(
                SupportTicket.id == conv.support_ticket_id
            )
            ticket_result = await self.session.execute(ticket_query)
            ticket_status = ticket_result.scalar_one_or_none()
            if ticket_status:
                data["support_ticket_status"] = ticket_status.value

        return data

    def _build_message_response_from_cache(
        self,
        msg: Message,
        users_by_id: Dict[int, Any],
        old_atts_by_msg: Dict[int, list],
        new_atts_by_msg: Dict[int, list],
        reply_previews: Dict[int, str]
    ) -> Dict[str, Any]:
        """Build message response using pre-loaded data (no extra queries)."""
        sender = users_by_id.get(msg.sender_id)

        attachments = []
        for a in old_atts_by_msg.get(msg.id, []):
            attachments.append({
                "id": a.id, "file_name": a.file_name, "file_url": a.file_url,
                "file_size": a.file_size, "mime_type": a.mime_type,
                "thumbnail_url": a.thumbnail_url, "width": a.width, "height": a.height
            })
        for a in new_atts_by_msg.get(msg.id, []):
            attachments.append({
                "id": a.id, "file_name": a.filename, "file_url": a.file_url,
                "file_size": a.file_size, "mime_type": a.content_type,
                "file_type": a.file_type, "thumbnail_url": None, "width": None, "height": None
            })

        reply_preview = reply_previews.get(msg.reply_to_id) if msg.reply_to_id else None

        return {
            "id": msg.id,
            "conversation_id": msg.conversation_id,
            "sender_id": msg.sender_id,
            "sender_name": sender.full_name if sender else None,
            "sender_avatar": getattr(sender, 'avatar_url', None) if sender else None,
            "message_type": msg.message_type,
            "content": msg.content if not msg.is_deleted else "[Сообщение удалено]",
            "reply_to_id": msg.reply_to_id,
            "reply_preview": reply_preview,
            "is_edited": msg.is_edited,
            "is_deleted": msg.is_deleted,
            "attachments": attachments,
            "created_at": msg.created_at
        }

    async def _build_message_response(self, msg: Message) -> Dict[str, Any]:
        """Build message response with sender info."""
        # Get sender info
        user_query = select(User).where(User.id == msg.sender_id)
        user_result = await self.session.execute(user_query)
        sender = user_result.scalar_one_or_none()

        # Get attachments from both systems
        # Old system: MessageAttachment
        old_att_query = select(MessageAttachment).where(MessageAttachment.message_id == msg.id)
        old_att_result = await self.session.execute(old_att_query)
        old_attachments = old_att_result.scalars().all()

        # New system: ConversationAttachment
        new_att_query = select(ConversationAttachment).where(
            ConversationAttachment.message_id == msg.id,
            ConversationAttachment.deleted_at.is_(None)
        )
        new_att_result = await self.session.execute(new_att_query)
        new_attachments = new_att_result.scalars().all()

        # Build attachments list
        attachments = []
        for a in old_attachments:
            attachments.append({
                "id": a.id,
                "file_name": a.file_name,
                "file_url": a.file_url,
                "file_size": a.file_size,
                "mime_type": a.mime_type,
                "thumbnail_url": a.thumbnail_url,
                "width": a.width,
                "height": a.height
            })
        for a in new_attachments:
            attachments.append({
                "id": a.id,
                "file_name": a.filename,
                "file_url": a.file_url,
                "file_size": a.file_size,
                "mime_type": a.content_type,
                "file_type": a.file_type,
                "thumbnail_url": None,
                "width": None,
                "height": None
            })

        # Get reply preview
        reply_preview = None
        if msg.reply_to_id:
            reply_query = select(Message.content).where(Message.id == msg.reply_to_id)
            reply_result = await self.session.execute(reply_query)
            reply_content = reply_result.scalar_one_or_none()
            if reply_content:
                reply_preview = reply_content[:100]

        return {
            "id": msg.id,
            "conversation_id": msg.conversation_id,
            "sender_id": msg.sender_id,
            "sender_name": sender.full_name if sender else None,
            "sender_avatar": getattr(sender, 'avatar_url', None) if sender else None,
            "message_type": msg.message_type,
            "content": msg.content if not msg.is_deleted else "[Сообщение удалено]",
            "reply_to_id": msg.reply_to_id,
            "reply_preview": reply_preview,
            "is_edited": msg.is_edited,
            "is_deleted": msg.is_deleted,
            "attachments": attachments,
            "created_at": msg.created_at
        }

    async def _build_ticket_response(
        self,
        ticket: SupportTicket,
        include_messages: bool = False,
        for_user_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Build ticket response. for_user_id determines whose unread count to show."""
        # Get user name
        user_query = select(User.full_name).where(User.id == ticket.user_id)
        user_result = await self.session.execute(user_query)
        user_name = user_result.scalar_one_or_none()

        # Get assigned name
        assigned_name = None
        if ticket.assigned_to:
            assigned_query = select(User.full_name).where(User.id == ticket.assigned_to)
            assigned_result = await self.session.execute(assigned_query)
            assigned_name = assigned_result.scalar_one_or_none()

        # Always get conversation_id (independent of membership)
        conv_id_query = select(Conversation.id).where(
            Conversation.support_ticket_id == ticket.id
        )
        conv_id_result = await self.session.execute(conv_id_query)
        conv_id = conv_id_result.scalar_one_or_none()

        # Get unread count for the requesting user (if they are a member)
        unread = 0
        lookup_user_id = for_user_id or ticket.user_id
        if conv_id:
            unread_query = select(ConversationMember.unread_count).where(
                ConversationMember.conversation_id == conv_id,
                ConversationMember.user_id == lookup_user_id
            )
            unread_result = await self.session.execute(unread_query)
            unread_val = unread_result.scalar_one_or_none()
            if unread_val is not None:
                unread = unread_val

        data = {
            "id": ticket.id,
            "ticket_number": ticket.ticket_number,
            "subject": ticket.subject,
            "category": ticket.category,
            "priority": ticket.priority,
            "status": ticket.status,
            "user_id": ticket.user_id,
            "user_name": user_name,
            "assigned_to": ticket.assigned_to,
            "assigned_name": assigned_name,
            "reference_type": ticket.reference_type,
            "reference_id": ticket.reference_id,
            "conversation_id": conv_id,
            "unread_count": unread,
            "created_at": ticket.created_at,
            "first_response_at": ticket.first_response_at,
            "resolved_at": ticket.resolved_at,
            "rating": ticket.rating
        }

        if include_messages and conv_id:
            messages, _ = await self.get_messages(conv_id, ticket.user_id, limit=100)
            data["messages"] = messages
            data["resolution_note"] = ticket.resolution_note
            data["rating_comment"] = ticket.rating_comment

        return data

    async def _update_conversation_last_message(
        self,
        conversation_id: int,
        message: Message
    ):
        """Update conversation with last message info."""
        query = select(Conversation).where(Conversation.id == conversation_id)
        result = await self.session.execute(query)
        conv = result.scalar_one_or_none()

        if conv:
            conv.last_message_id = message.id
            conv.last_message_at = message.created_at
            conv.last_message_preview = message.content[:100] if message.content else None
            conv.updated_at = utc_now()

    async def _increment_unread(self, conversation_id: int, sender_id: int):
        """Increment unread count for all members except sender."""
        query = select(ConversationMember).where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id != sender_id,
            ConversationMember.is_active == True
        )
        result = await self.session.execute(query)
        members = result.scalars().all()

        for m in members:
            m.unread_count += 1

    async def _generate_ticket_number(self) -> str:
        """Generate unique ticket number with collision retry."""
        prefix = utc_now().strftime("%y%m")
        for _ in range(10):
            random_part = ''.join(random.choices(string.digits, k=6))
            ticket_number = f"T{prefix}-{random_part}"
            # Check uniqueness
            existing = await self.session.execute(
                select(SupportTicket.id).where(SupportTicket.ticket_number == ticket_number)
            )
            if not existing.scalar_one_or_none():
                return ticket_number
        # Fallback with timestamp
        ts = str(int(utc_now().timestamp()))[-6:]
        return f"T{prefix}-{ts}"

    async def _track_support_first_response(self, conversation_id: int, sender_id: int):
        """Set first_response_at when a support agent replies for the first time."""
        conv_query = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.conversation_type == ConversationType.SUPPORT,
            Conversation.support_ticket_id.isnot(None)
        )
        conv_result = await self.session.execute(conv_query)
        conv = conv_result.scalar_one_or_none()
        if not conv:
            return

        ticket_query = select(SupportTicket).where(SupportTicket.id == conv.support_ticket_id)
        ticket_result = await self.session.execute(ticket_query)
        ticket = ticket_result.scalar_one_or_none()
        if not ticket or ticket.first_response_at:
            return

        # Only set if sender is NOT the ticket creator (i.e., it's a support agent)
        if sender_id != ticket.user_id:
            ticket.first_response_at = utc_now()

    async def _count_tickets(self, status: TicketStatus) -> int:
        """Count tickets by status."""
        query = select(func.count(SupportTicket.id)).where(SupportTicket.status == status)
        result = await self.session.execute(query)
        return result.scalar() or 0

    async def count_assigned_tickets(self, assigned_to: int) -> int:
        """Count active tickets assigned to a user."""
        query = select(func.count(SupportTicket.id)).where(
            SupportTicket.assigned_to == assigned_to,
            SupportTicket.status.in_([
                TicketStatus.OPEN, TicketStatus.IN_PROGRESS, TicketStatus.WAITING_USER
            ])
        )
        result = await self.session.execute(query)
        return result.scalar() or 0
