"""
Messenger endpoints - conversations, messages, support tickets.
"""

import logging
import os
import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Any, Optional
import io

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.messenger import ConversationType, TicketStatus, TicketCategory, MessageType
from app.schemas.messenger import (
    ConversationCreate, ConversationRead, ConversationDetail, ConversationUpdate,
    ConversationAddMembers,
    MessageCreate, MessageRead, MessageUpdate,
    SupportTicketCreate, SupportTicketRead, SupportTicketDetail,
    SupportTicketUpdate, SupportTicketResolve, SupportTicketRate,
    SupportQueueStats, UnreadSummary, OnlineStatusUpdate
)
from app.schemas.common import PaginatedResponse, MessageResponse

logger = logging.getLogger(__name__)

router = APIRouter()


def get_messenger_service(session: AsyncSession = Depends(get_session)) -> Any:
    from app.services.messenger_service import MessengerService

    return MessengerService(session)


# ============ Conversations ============

@router.get("/conversations", response_model=list[ConversationRead])
async def list_conversations(
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
    include_archived: bool = False,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get user's conversations."""
    conversations = await messenger_service.get_user_conversations(
        user_id=current_user.id,
        include_archived=include_archived,
        limit=limit,
        offset=offset
    )
    return [ConversationRead(**c) for c in conversations]


@router.post("/conversations", response_model=ConversationRead, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    data: ConversationCreate,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Create conversation (direct or group)."""
    if data.conversation_type == ConversationType.DIRECT:
        if len(data.member_ids) != 1:
            raise HTTPException(
                status_code=400,
                detail="Для личного чата укажите одного пользователя"
            )
        conv, is_new = await messenger_service.create_direct_conversation(
            user_id=current_user.id,
            other_user_id=data.member_ids[0]
        )
    else:
        if not data.title:
            raise HTTPException(
                status_code=400,
                detail="Для группы укажите название"
            )
        conv = await messenger_service.create_group_conversation(
            creator_id=current_user.id,
            title=data.title,
            description=data.description,
            member_ids=data.member_ids
        )

    # Get full conversation data
    conv_data = await messenger_service.get_conversation(conv.id, current_user.id)
    return ConversationRead(**conv_data)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: int,
    session: AsyncSession = Depends(get_session),
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
    messages_limit: int = Query(50, ge=1, le=100),
):
    """Get conversation with messages."""
    conv_data = await messenger_service.get_conversation(conversation_id, current_user.id)
    if not conv_data:
        raise HTTPException(status_code=404, detail="Беседа не найдена")

    # Get messages
    messages, has_more = await messenger_service.get_messages(
        conversation_id=conversation_id,
        user_id=current_user.id,
        limit=messages_limit
    )

    # Get members
    conv_data["messages"] = [MessageRead(**m) for m in messages]
    conv_data["has_more_messages"] = has_more

    # Fetch actual conversation members
    from sqlmodel import select as sel
    from app.models.messenger import ConversationMember
    from app.models.user import User as UserModel
    members_result = await session.execute(
        sel(ConversationMember, UserModel)
        .join(UserModel, ConversationMember.user_id == UserModel.id)
        .where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.is_active == True,
        )
    )
    conv_data["members"] = [
        {
            "user_id": member.user_id,
            "user_name": user_obj.full_name,
            "avatar_url": user_obj.avatar_url if hasattr(user_obj, 'avatar_url') else None,
            "is_admin": member.is_admin,
            "joined_at": member.joined_at,
        }
        for member, user_obj in members_result.all()
    ]

    return ConversationDetail(**conv_data)


@router.patch("/conversations/{conversation_id}", response_model=ConversationRead)
async def update_conversation(
    conversation_id: int,
    data: ConversationUpdate,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Update group conversation (admin only)."""
    conv = await messenger_service.update_conversation(
        conversation_id=conversation_id,
        user_id=current_user.id,
        title=data.title,
        description=data.description
    )

    if not conv:
        raise HTTPException(
            status_code=403,
            detail="Недостаточно прав или беседа не найдена"
        )

    conv_data = await messenger_service.get_conversation(conv.id, current_user.id)
    return ConversationRead(**conv_data)


@router.post("/conversations/{conversation_id}/members", response_model=MessageResponse)
async def add_members(
    conversation_id: int,
    data: ConversationAddMembers,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Add members to group (admin only)."""
    success = await messenger_service.add_members(
        conversation_id=conversation_id,
        admin_user_id=current_user.id,
        new_user_ids=data.user_ids
    )

    if not success:
        raise HTTPException(status_code=403, detail="Недостаточно прав")

    return MessageResponse(success=True, message="Участники добавлены")


@router.delete("/conversations/{conversation_id}/members/{user_id}", response_model=MessageResponse)
async def remove_member(
    conversation_id: int,
    user_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Remove member or leave group."""
    success = await messenger_service.remove_member(
        conversation_id=conversation_id,
        admin_user_id=current_user.id,
        remove_user_id=user_id
    )

    if not success:
        raise HTTPException(status_code=403, detail="Недостаточно прав")

    msg = "Вы покинули группу" if user_id == current_user.id else "Участник удалён"
    return MessageResponse(success=True, message=msg)


@router.post("/conversations/{conversation_id}/archive", response_model=MessageResponse)
async def archive_conversation(
    conversation_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Archive conversation."""
    success = await messenger_service.archive_conversation(
        conversation_id=conversation_id,
        user_id=current_user.id,
        archive=True
    )

    if not success:
        raise HTTPException(status_code=404, detail="Беседа не найдена")

    return MessageResponse(success=True, message="Беседа архивирована")


@router.post("/conversations/{conversation_id}/unarchive", response_model=MessageResponse)
async def unarchive_conversation(
    conversation_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Unarchive conversation."""
    success = await messenger_service.archive_conversation(
        conversation_id=conversation_id,
        user_id=current_user.id,
        archive=False
    )

    if not success:
        raise HTTPException(status_code=404, detail="Беседа не найдена")

    return MessageResponse(success=True, message="Беседа восстановлена")


@router.post("/conversations/{conversation_id}/mute", response_model=MessageResponse)
async def mute_conversation(
    conversation_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Mute conversation notifications."""
    success = await messenger_service.mute_conversation(
        conversation_id=conversation_id,
        user_id=current_user.id,
        mute=True
    )

    if not success:
        raise HTTPException(status_code=404, detail="Беседа не найдена")

    return MessageResponse(success=True, message="Уведомления отключены")


@router.post("/conversations/{conversation_id}/unmute", response_model=MessageResponse)
async def unmute_conversation(
    conversation_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Unmute conversation notifications."""
    success = await messenger_service.mute_conversation(
        conversation_id=conversation_id,
        user_id=current_user.id,
        mute=False
    )

    if not success:
        raise HTTPException(status_code=404, detail="Беседа не найдена")

    return MessageResponse(success=True, message="Уведомления включены")


# ============ Messages ============

@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageRead])
async def get_messages(
    conversation_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
    before_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=100),
):
    """Get messages with pagination."""
    messages, has_more = await messenger_service.get_messages(
        conversation_id=conversation_id,
        user_id=current_user.id,
        before_id=before_id,
        limit=limit
    )

    # Note: has_more is available but not in standard list response
    # Client can check if returned count < limit
    return [MessageRead(**m) for m in messages]


@router.post("/conversations/{conversation_id}/send", response_model=MessageRead, status_code=status.HTTP_201_CREATED)
async def send_message(
    conversation_id: int,
    data: MessageCreate,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Send a message."""
    message = await messenger_service.send_message(
        conversation_id=conversation_id,
        sender_id=current_user.id,
        content=data.content,
        message_type=data.message_type,
        reply_to_id=data.reply_to_id
    )

    if not message:
        raise HTTPException(status_code=403, detail="Нет доступа к беседе")

    # Build response
    avatar = getattr(current_user, 'avatar_url', None)
    msg_data = {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "sender_id": message.sender_id,
        "sender_name": current_user.full_name,
        "sender_avatar": avatar,
        "message_type": message.message_type,
        "content": message.content,
        "reply_to_id": message.reply_to_id,
        "reply_preview": None,
        "is_edited": message.is_edited,
        "is_deleted": message.is_deleted,
        "attachments": [],
        "created_at": message.created_at
    }

    return MessageRead(**msg_data)


@router.patch("/messages/{message_id}", response_model=MessageRead)
async def edit_message(
    message_id: int,
    data: MessageUpdate,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Edit own message (within 24 hours)."""
    message = await messenger_service.edit_message(
        message_id=message_id,
        user_id=current_user.id,
        new_content=data.content
    )

    if not message:
        raise HTTPException(
            status_code=400,
            detail="Невозможно отредактировать сообщение"
        )

    avatar = getattr(current_user, 'avatar_url', None)
    msg_data = {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "sender_id": message.sender_id,
        "sender_name": current_user.full_name,
        "sender_avatar": avatar,
        "message_type": message.message_type,
        "content": message.content,
        "reply_to_id": message.reply_to_id,
        "reply_preview": None,
        "is_edited": message.is_edited,
        "is_deleted": message.is_deleted,
        "attachments": [],
        "created_at": message.created_at
    }

    return MessageRead(**msg_data)


@router.delete("/messages/{message_id}", response_model=MessageResponse)
async def delete_message(
    message_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
    for_all: bool = False,
):
    """Delete message."""
    success = await messenger_service.delete_message(
        message_id=message_id,
        user_id=current_user.id,
        for_all=for_all
    )

    if not success:
        raise HTTPException(status_code=404, detail="Сообщение не найдено")

    return MessageResponse(success=True, message="Сообщение удалено")


@router.post("/conversations/{conversation_id}/read", response_model=MessageResponse)
async def mark_as_read(
    conversation_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
    up_to_message_id: Optional[int] = None,
):
    """Mark messages as read."""
    count = await messenger_service.mark_as_read(
        conversation_id=conversation_id,
        user_id=current_user.id,
        up_to_message_id=up_to_message_id
    )

    return MessageResponse(success=True, message=f"Прочитано сообщений: {count}")


# ============ Support Tickets ============

@router.post("/support", response_model=SupportTicketRead, status_code=status.HTTP_201_CREATED)
async def create_support_ticket(
    data: SupportTicketCreate,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Create support ticket."""
    ticket = await messenger_service.create_support_ticket(
        user_id=current_user.id,
        subject=data.subject,
        message=data.message,
        category=data.category,
        priority=data.priority,
        reference_type=data.reference_type,
        reference_id=data.reference_id
    )

    ticket_data = await messenger_service.get_ticket(
        ticket_id=ticket.id,
        user_id=current_user.id
    )

    return SupportTicketRead(**ticket_data)


@router.get("/support", response_model=list[SupportTicketRead])
async def get_my_tickets(
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
    status_filter: Optional[TicketStatus] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get my support tickets."""
    tickets = await messenger_service.get_user_tickets(
        user_id=current_user.id,
        status=status_filter,
        limit=limit,
        offset=offset
    )

    return [SupportTicketRead(**t) for t in tickets]


@router.get("/support/{ticket_id}", response_model=SupportTicketDetail)
async def get_ticket(
    ticket_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get ticket details with messages."""
    ticket_data = await messenger_service.get_ticket(
        ticket_id=ticket_id,
        user_id=current_user.id
    )

    if not ticket_data:
        raise HTTPException(status_code=404, detail="Тикет не найден")

    return SupportTicketDetail(**ticket_data)


@router.post("/support/{ticket_id}/rate", response_model=MessageResponse)
async def rate_ticket(
    ticket_id: int,
    data: SupportTicketRate,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Rate resolved ticket."""
    success = await messenger_service.rate_ticket(
        ticket_id=ticket_id,
        user_id=current_user.id,
        rating=data.rating,
        comment=data.comment
    )

    if not success:
        raise HTTPException(
            status_code=400,
            detail="Невозможно оценить тикет"
        )

    return MessageResponse(success=True, message="Спасибо за оценку!")


# ============ Support Admin ============

@router.get("/support/admin/queue", response_model=list[SupportTicketRead])
async def get_support_queue(
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
    assigned_to_me: bool = False,
    status_filter: Optional[TicketStatus] = None,
    category: Optional[TicketCategory] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Get support queue (admin)."""
    assigned_to = current_user.id if assigned_to_me else None

    tickets = await messenger_service.get_support_queue(
        admin_user_id=current_user.id,
        assigned_to=assigned_to,
        status=status_filter,
        category=category,
        limit=limit,
        offset=offset
    )

    return [SupportTicketRead(**t) for t in tickets]


@router.get("/support/admin/stats", response_model=SupportQueueStats)
async def get_queue_stats(
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get support queue statistics."""
    stats = await messenger_service.get_queue_stats()

    # Get my assigned count efficiently
    stats["my_assigned"] = await messenger_service.count_assigned_tickets(current_user.id)
    return SupportQueueStats(**stats)


@router.get("/support/admin/{ticket_id}", response_model=SupportTicketDetail)
async def get_ticket_admin(
    ticket_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get ticket details (admin)."""
    ticket_data = await messenger_service.get_ticket(
        ticket_id=ticket_id,
        user_id=current_user.id,
        is_admin=True
    )

    if not ticket_data:
        raise HTTPException(status_code=404, detail="Тикет не найден")

    return SupportTicketDetail(**ticket_data)


@router.post("/support/admin/{ticket_id}/assign", response_model=SupportTicketRead)
async def assign_ticket(
    ticket_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
    assign_to: Optional[int] = None,
):
    """Assign ticket to self or another admin."""
    assigned_to = assign_to or current_user.id

    ticket = await messenger_service.assign_ticket(
        ticket_id=ticket_id,
        assigned_to=assigned_to
    )

    if not ticket:
        raise HTTPException(status_code=404, detail="Тикет не найден")

    ticket_data = await messenger_service.get_ticket(
        ticket_id=ticket.id,
        user_id=current_user.id,
        is_admin=True
    )

    return SupportTicketRead(**ticket_data)


@router.patch("/support/admin/{ticket_id}", response_model=SupportTicketRead)
async def update_ticket(
    ticket_id: int,
    data: SupportTicketUpdate,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Update ticket (admin)."""
    if data.assigned_to:
        await messenger_service.assign_ticket(ticket_id, data.assigned_to)

    if data.status:
        await messenger_service.update_ticket_status(ticket_id, data.status)

    ticket_data = await messenger_service.get_ticket(
        ticket_id=ticket_id,
        user_id=current_user.id,
        is_admin=True
    )

    if not ticket_data:
        raise HTTPException(status_code=404, detail="Тикет не найден")

    return SupportTicketRead(**ticket_data)


@router.post("/support/admin/{ticket_id}/resolve", response_model=SupportTicketRead)
async def resolve_ticket(
    ticket_id: int,
    data: SupportTicketResolve,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Resolve ticket."""
    ticket = await messenger_service.update_ticket_status(
        ticket_id=ticket_id,
        status=TicketStatus.RESOLVED,
        resolution_note=data.resolution_note
    )

    if not ticket:
        raise HTTPException(status_code=404, detail="Тикет не найден")

    ticket_data = await messenger_service.get_ticket(
        ticket_id=ticket.id,
        user_id=current_user.id,
        is_admin=True
    )

    return SupportTicketRead(**ticket_data)


# ============ Unread & Status ============

@router.get("/unread", response_model=UnreadSummary)
async def get_unread_summary(
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get unread messages summary."""
    summary = await messenger_service.get_unread_summary(current_user.id)
    return UnreadSummary(**summary)


@router.post("/status", response_model=MessageResponse)
async def update_online_status(
    data: OnlineStatusUpdate,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Update online status."""
    await messenger_service.update_online_status(
        user_id=current_user.id,
        is_online=data.is_online,
        current_conversation_id=data.current_conversation_id
    )

    return MessageResponse(success=True, message="Статус обновлён")


# ============ File Attachments ============

# Allowed file types and limits
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
ALLOWED_DOCUMENT_TYPES = {
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/plain",
}
ALLOWED_VIDEO_TYPES = {"video/mp4", "video/webm", "video/quicktime"}

MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_DOCUMENT_SIZE = 25 * 1024 * 1024  # 25 MB
MAX_VIDEO_SIZE = 100 * 1024 * 1024  # 100 MB


@router.post("/conversations/{conversation_id}/upload")
async def upload_attachment(
    conversation_id: int,
    file: UploadFile = File(...),
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """
    Upload file attachment to conversation.

    Supported types:
    - Images: JPEG, PNG, GIF, WebP (max 10 MB)
    - Documents: PDF, Word, Excel, Text (max 25 MB)
    - Video: MP4, WebM, MOV (max 100 MB)

    Returns attachment info that can be included in a message.
    """
    # Check access to conversation
    is_member = await messenger_service.is_conversation_member(
        conversation_id=conversation_id,
        user_id=current_user.id
    )
    if not is_member:
        raise HTTPException(status_code=403, detail="Нет доступа к беседе")

    # Determine file type and check limits
    content_type = file.content_type or "application/octet-stream"

    if content_type in ALLOWED_IMAGE_TYPES:
        file_category = "image"
        max_size = MAX_IMAGE_SIZE
    elif content_type in ALLOWED_DOCUMENT_TYPES:
        file_category = "document"
        max_size = MAX_DOCUMENT_SIZE
    elif content_type in ALLOWED_VIDEO_TYPES:
        file_category = "video"
        max_size = MAX_VIDEO_SIZE
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Неподдерживаемый тип файла: {content_type}"
        )

    # Read file and check size
    file_content = await file.read()
    file_size = len(file_content)

    if file_size > max_size:
        max_mb = max_size // (1024 * 1024)
        raise HTTPException(
            status_code=400,
            detail=f"Файл слишком большой. Максимум {max_mb} MB для {file_category}"
        )

    # Generate unique filename
    file_ext = os.path.splitext(file.filename or "file")[1]
    unique_filename = f"{uuid.uuid4().hex}{file_ext}"
    storage_path = f"messenger/{conversation_id}/{unique_filename}"

    # Upload to S3/MinIO
    try:
        from app.core.storage import storage_service
        url = await storage_service.upload_file(
            file_content=file_content,
            file_path=storage_path,
            content_type=content_type
        )
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Ошибка загрузки файла"
        )

    # Create attachment record
    attachment = await messenger_service.create_attachment(
        conversation_id=conversation_id,
        uploader_id=current_user.id,
        filename=file.filename or unique_filename,
        file_path=storage_path,
        file_url=url,
        file_type=file_category,
        content_type=content_type,
        file_size=file_size
    )

    return {
        "id": attachment.id,
        "filename": attachment.filename,
        "file_url": attachment.file_url,
        "file_type": attachment.file_type,
        "content_type": attachment.content_type,
        "file_size": attachment.file_size,
        "created_at": attachment.created_at.isoformat()
    }


@router.post("/conversations/{conversation_id}/send-with-attachment", response_model=MessageRead)
async def send_message_with_attachment(
    conversation_id: int,
    content: Optional[str] = None,
    attachment_ids: list[int] = Query(default=[]),
    reply_to_id: Optional[int] = None,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """
    Send message with one or more attachments.

    First upload files using /upload endpoint,
    then send message with attachment IDs.
    """
    if not content and not attachment_ids:
        raise HTTPException(
            status_code=400,
            detail="Сообщение должно содержать текст или вложения"
        )

    # Determine message type based on attachments
    msg_type = MessageType.TEXT
    if attachment_ids:
        # Get first attachment to determine type
        attachment = await messenger_service.get_attachment(attachment_ids[0])
        if not attachment:
            raise HTTPException(status_code=404, detail="Вложение не найдено")

        # Map file_type to MessageType
        if attachment.file_type == "image":
            msg_type = MessageType.IMAGE
        else:
            msg_type = MessageType.FILE

    # Send message
    message = await messenger_service.send_message(
        conversation_id=conversation_id,
        sender_id=current_user.id,
        content=content or "",
        message_type=msg_type,
        reply_to_id=reply_to_id,
        attachment_ids=attachment_ids
    )

    if not message:
        raise HTTPException(status_code=403, detail="Нет доступа к беседе")

    # Get attachments for response
    attachments = []
    for att_id in attachment_ids:
        att = await messenger_service.get_attachment(att_id)
        if att:
            attachments.append({
                "id": att.id,
                "file_name": getattr(att, 'file_name', None) or getattr(att, 'filename', ''),
                "file_url": att.file_url,
                "file_size": att.file_size,
                "mime_type": getattr(att, 'mime_type', None) or getattr(att, 'content_type', 'application/octet-stream'),
                "thumbnail_url": getattr(att, 'thumbnail_url', None),
                "width": getattr(att, 'width', None),
                "height": getattr(att, 'height', None),
            })

    avatar = getattr(current_user, 'avatar_url', None)
    msg_data = {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "sender_id": message.sender_id,
        "sender_name": current_user.full_name,
        "sender_avatar": avatar,
        "message_type": message.message_type,
        "content": message.content,
        "reply_to_id": message.reply_to_id,
        "reply_preview": None,
        "is_edited": message.is_edited,
        "is_deleted": message.is_deleted,
        "attachments": attachments,
        "created_at": message.created_at
    }

    return MessageRead(**msg_data)


@router.get("/attachments/{attachment_id}")
async def get_attachment_info(
    attachment_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get attachment info."""
    attachment = await messenger_service.get_attachment(attachment_id)
    if not attachment:
        raise HTTPException(status_code=404, detail="Вложение не найдено")

    # Check access
    is_member = await messenger_service.is_conversation_member(
        conversation_id=attachment.conversation_id,
        user_id=current_user.id
    )
    if not is_member:
        raise HTTPException(status_code=403, detail="Нет доступа")

    return {
        "id": attachment.id,
        "filename": attachment.filename,
        "file_url": attachment.file_url,
        "file_type": attachment.file_type,
        "content_type": attachment.content_type,
        "file_size": attachment.file_size,
        "created_at": attachment.created_at.isoformat()
    }


@router.delete("/attachments/{attachment_id}", response_model=MessageResponse)
async def delete_attachment(
    attachment_id: int,
    messenger_service: Any = Depends(get_messenger_service),
    current_user: User = Depends(get_current_user_required),
):
    """Delete attachment (only uploader or admin can delete)."""
    attachment = await messenger_service.get_attachment(attachment_id)
    if not attachment:
        raise HTTPException(status_code=404, detail="Вложение не найдено")

    # Check ownership
    if attachment.uploader_id != current_user.id:
        if current_user.system_role not in [SystemRoles.SYS_ADMIN]:
            raise HTTPException(status_code=403, detail="Нет прав на удаление")

    # Delete from storage
    try:
        from app.core.storage import storage_service
        await storage_service.delete_file(attachment.file_path)
    except Exception as e:
        logger.warning(f"Failed to delete attachment file {attachment.file_path}: {e}")

    # Delete record
    await messenger_service.delete_attachment(attachment_id)

    return MessageResponse(success=True, message="Вложение удалено")
