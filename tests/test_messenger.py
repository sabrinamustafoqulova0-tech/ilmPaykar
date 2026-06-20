"""
Tests for messenger endpoints.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.messenger import Conversation, ConversationType, Message, ConversationMember
from app.models.user import User


@pytest.fixture
async def second_user(test_session: AsyncSession, test_store) -> User:
    """Create a second user for messaging tests."""
    from app.models.user import UserStatus, LanguagePreference

    user = User(
        phone="992901234569",
        full_name="Второй Пользователь",
        first_name="Второй",
        last_name="Пользователь",
        employee_code="EMP002",
        store_id=test_store.id,
        system_role="learner",
        status=UserStatus.ACTIVE,
        is_active=True,
        language_pref=LanguagePreference.RU,
    )
    test_session.add(user)
    await test_session.commit()
    await test_session.refresh(user)
    return user


@pytest.fixture
async def direct_conversation(
    test_session: AsyncSession,
    test_user: User,
    second_user: User
) -> Conversation:
    """Create a direct conversation between two users."""
    conversation = Conversation(
        conversation_type=ConversationType.DIRECT,
        created_by=test_user.id,
    )
    test_session.add(conversation)
    await test_session.commit()
    await test_session.refresh(conversation)

    # Add members
    member1 = ConversationMember(
        conversation_id=conversation.id,
        user_id=test_user.id,
        is_admin=False,
    )
    member2 = ConversationMember(
        conversation_id=conversation.id,
        user_id=second_user.id,
        is_admin=False,
    )
    test_session.add_all([member1, member2])
    await test_session.commit()

    return conversation


@pytest.fixture
async def group_conversation(
    test_session: AsyncSession,
    test_user: User,
    second_user: User,
    admin_user: User
) -> Conversation:
    """Create a group conversation."""
    conversation = Conversation(
        conversation_type=ConversationType.GROUP,
        title="Тестовая группа",
        description="Описание группы",
        created_by=admin_user.id,
    )
    test_session.add(conversation)
    await test_session.commit()
    await test_session.refresh(conversation)

    # Add members
    members = [
        ConversationMember(
            conversation_id=conversation.id,
            user_id=admin_user.id,
            is_admin=True,
        ),
        ConversationMember(
            conversation_id=conversation.id,
            user_id=test_user.id,
            is_admin=False,
        ),
        ConversationMember(
            conversation_id=conversation.id,
            user_id=second_user.id,
            is_admin=False,
        ),
    ]
    test_session.add_all(members)
    await test_session.commit()

    return conversation


@pytest.fixture
async def test_message(
    test_session: AsyncSession,
    direct_conversation: Conversation,
    test_user: User
) -> Message:
    """Create a test message."""
    message = Message(
        conversation_id=direct_conversation.id,
        sender_id=test_user.id,
        content="Привет! Это тестовое сообщение.",
    )
    test_session.add(message)
    await test_session.commit()
    await test_session.refresh(message)
    return message


@pytest.mark.asyncio
async def test_list_conversations_unauthorized(client: AsyncClient):
    """Test listing conversations without auth."""
    response = await client.get("/api/v1/messenger/conversations")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_conversations(
    client: AsyncClient,
    direct_conversation,
    auth_headers: dict
):
    """Test listing user's conversations."""
    response = await client.get(
        "/api/v1/messenger/conversations",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    items = data.get("items", data) if isinstance(data, dict) else data
    assert len(items) >= 1


@pytest.mark.asyncio
async def test_get_conversation(
    client: AsyncClient,
    direct_conversation,
    auth_headers: dict
):
    """Test getting single conversation."""
    response = await client.get(
        f"/api/v1/messenger/conversations/{direct_conversation.id}",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert data["id"] == direct_conversation.id
    assert data["conversation_type"] == "direct"


@pytest.mark.asyncio
async def test_create_direct_conversation(
    client: AsyncClient,
    second_user: User,
    auth_headers: dict
):
    """Test creating a direct conversation."""
    response = await client.post(
        "/api/v1/messenger/conversations",
        headers=auth_headers,
        json={
            "conversation_type": "direct",
            "member_ids": [second_user.id],
        }
    )

    assert response.status_code in [200, 201]
    data = response.json()

    assert data["conversation_type"] == "direct"


@pytest.mark.asyncio
async def test_create_group_conversation(
    client: AsyncClient,
    second_user: User,
    admin_auth_headers: dict
):
    """Test creating a group conversation."""
    response = await client.post(
        "/api/v1/messenger/conversations",
        headers=admin_auth_headers,
        json={
            "conversation_type": "group",
            "title": "Новая группа",  # Schema expects title, not title_ru/title_tj
            "member_ids": [second_user.id],
        }
    )

    assert response.status_code in [200, 201]
    data = response.json()

    assert data["conversation_type"] == "group"
    assert data["title"] == "Новая группа"


@pytest.mark.asyncio
async def test_send_message(
    client: AsyncClient,
    direct_conversation,
    auth_headers: dict
):
    """Test sending a message."""
    response = await client.post(
        f"/api/v1/messenger/conversations/{direct_conversation.id}/send",
        headers=auth_headers,
        json={
            "content": "Тестовое сообщение",
        }
    )

    assert response.status_code in [200, 201]
    data = response.json()

    assert data["content"] == "Тестовое сообщение"


@pytest.mark.asyncio
async def test_get_messages(
    client: AsyncClient,
    direct_conversation,
    test_message,
    auth_headers: dict
):
    """Test getting messages from conversation."""
    response = await client.get(
        f"/api/v1/messenger/conversations/{direct_conversation.id}/messages",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    items = data.get("items", data) if isinstance(data, dict) else data
    assert len(items) >= 1


@pytest.mark.asyncio
async def test_mark_as_read(
    client: AsyncClient,
    direct_conversation,
    test_message,
    auth_headers: dict
):
    """Test marking messages as read."""
    response = await client.post(
        f"/api/v1/messenger/conversations/{direct_conversation.id}/read",
        headers=auth_headers
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_edit_message(
    client: AsyncClient,
    test_message,
    auth_headers: dict
):
    """Test editing own message."""
    response = await client.patch(
        f"/api/v1/messenger/messages/{test_message.id}",
        headers=auth_headers,
        json={
            "content": "Отредактированное сообщение",
        }
    )

    assert response.status_code == 200
    data = response.json()

    assert data["content"] == "Отредактированное сообщение"


@pytest.mark.asyncio
async def test_delete_message(
    client: AsyncClient,
    test_message,
    auth_headers: dict
):
    """Test deleting own message."""
    response = await client.delete(
        f"/api/v1/messenger/messages/{test_message.id}",
        headers=auth_headers
    )

    assert response.status_code in [200, 204]


@pytest.mark.asyncio
async def test_cannot_access_other_conversation(
    client: AsyncClient,
    group_conversation,
    auth_headers: dict,
    test_session: AsyncSession,
    test_user: User
):
    """Test that user cannot access conversation they're not member of."""
    # Remove user from conversation
    from sqlmodel import select, delete

    await test_session.execute(
        delete(ConversationMember).where(
            ConversationMember.conversation_id == group_conversation.id,
            ConversationMember.user_id == test_user.id
        )
    )
    await test_session.commit()

    response = await client.get(
        f"/api/v1/messenger/conversations/{group_conversation.id}",
        headers=auth_headers
    )

    assert response.status_code in [403, 404]


@pytest.mark.asyncio
async def test_add_member_to_group(
    client: AsyncClient,
    group_conversation,
    test_session: AsyncSession,
    admin_auth_headers: dict
):
    """Test adding member to group."""
    from app.models.user import User, UserStatus, LanguagePreference

    # Create new user to add
    new_user = User(
        phone="992901234570",
        full_name="Новый Участник",
        employee_code="EMP003",
        system_role="learner",
        status=UserStatus.ACTIVE,
        is_active=True,
        language_pref=LanguagePreference.RU,
    )
    test_session.add(new_user)
    await test_session.commit()
    await test_session.refresh(new_user)

    response = await client.post(
        f"/api/v1/messenger/conversations/{group_conversation.id}/members",
        headers=admin_auth_headers,
        json={
            "user_ids": [new_user.id],
        }
    )

    assert response.status_code in [200, 201]


@pytest.mark.asyncio
async def test_conversation_not_found(client: AsyncClient, auth_headers: dict):
    """Test getting non-existent conversation."""
    response = await client.get(
        "/api/v1/messenger/conversations/99999",
        headers=auth_headers
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_unread_count(
    client: AsyncClient,
    direct_conversation,
    test_message,
    auth_headers: dict
):
    """Test getting unread messages count."""
    response = await client.get(
        "/api/v1/messenger/unread",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert "total_unread" in data or "count" in data or isinstance(data, int)
