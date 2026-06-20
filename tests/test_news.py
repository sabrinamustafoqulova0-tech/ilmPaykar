"""
Tests for news feed endpoints.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from app.models.news import NewsPost, NewsPostStatus, NewsCategory
from app.models.user import User


@pytest.fixture
async def test_category(test_session: AsyncSession) -> NewsCategory:
    """Create a test news category."""
    category = NewsCategory(
        code="COMPANY",
        name_ru="Новости компании",
        name_tj="Ахбори ширкат",
        is_active=True,
    )
    test_session.add(category)
    await test_session.commit()
    await test_session.refresh(category)
    return category


@pytest.fixture
async def draft_news(test_session: AsyncSession, admin_user: User, test_category) -> NewsPost:
    """Create a draft news post."""
    post = NewsPost(
        title_ru="Черновик новости",
        title_tj="Лоиҳаи хабар",
        content_ru="<p>Содержимое черновика</p>",
        content_tj="<p>Мундариҷаи лоиҳа</p>",
        category_id=test_category.id,
        status=NewsPostStatus.DRAFT,
        created_by=admin_user.id,
    )
    test_session.add(post)
    await test_session.commit()
    await test_session.refresh(post)
    return post


@pytest.fixture
async def published_news(test_session: AsyncSession, admin_user: User, test_category) -> NewsPost:
    """Create a published news post."""
    post = NewsPost(
        title_ru="Опубликованная новость",
        title_tj="Хабари нашршуда",
        content_ru="<p>Содержимое опубликованной новости</p>",
        content_tj="<p>Мундариҷаи хабари нашршуда</p>",
        excerpt_ru="Краткое описание новости",
        category_id=test_category.id,
        status=NewsPostStatus.PUBLISHED,
        is_public=True,
        allow_reactions=True,
        allow_comments=True,
        published_at=datetime.utcnow(),
        created_by=admin_user.id,
    )
    test_session.add(post)
    await test_session.commit()
    await test_session.refresh(post)
    return post


@pytest.mark.asyncio
async def test_list_news_unauthorized(client: AsyncClient):
    """Test listing news without auth."""
    response = await client.get("/api/v1/news")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_news(client: AsyncClient, published_news, auth_headers: dict):
    """Test listing published news."""
    response = await client.get("/api/v1/news", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()

    # Should have items array or be a list
    items = data.get("items", data) if isinstance(data, dict) else data
    assert len(items) >= 1


@pytest.mark.asyncio
async def test_get_news_post(client: AsyncClient, published_news, auth_headers: dict):
    """Test getting single news post."""
    response = await client.get(
        f"/api/v1/news/{published_news.id}",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert data["id"] == published_news.id
    assert data["title_ru"] == published_news.title_ru
    assert "content_ru" in data


@pytest.mark.asyncio
async def test_get_draft_news_as_learner(client: AsyncClient, draft_news, auth_headers: dict):
    """Test that learner cannot see draft news."""
    response = await client.get(
        f"/api/v1/news/{draft_news.id}",
        headers=auth_headers
    )

    # Draft posts should not be visible to learners
    assert response.status_code in [403, 404]


@pytest.mark.asyncio
async def test_create_news_as_admin(client: AsyncClient, test_category, admin_auth_headers: dict):
    """Test creating news post as admin."""
    response = await client.post(
        "/api/v1/news",
        headers=admin_auth_headers,
        json={
            "title_ru": "Новая новость",
            "title_tj": "Хабари нав",
            "content_ru": "<p>Содержимое новости</p>",
            "content_tj": "<p>Мундариҷаи хабар</p>",
            "category_id": test_category.id,
            "is_important": True,
        }
    )

    assert response.status_code == 201
    data = response.json()

    assert data["title_ru"] == "Новая новость"
    assert data["status"] == "draft"


@pytest.mark.asyncio
async def test_create_news_as_learner_forbidden(client: AsyncClient, auth_headers: dict):
    """Test that learner cannot create news."""
    response = await client.post(
        "/api/v1/news",
        headers=auth_headers,
        json={
            "title_ru": "Тест",
            "title_tj": "Тест",
            "content_ru": "Тест",
        }
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_publish_news(client: AsyncClient, draft_news, admin_auth_headers: dict):
    """Test publishing a draft news post."""
    response = await client.post(
        f"/api/v1/news/{draft_news.id}/publish",
        headers=admin_auth_headers
    )

    assert response.status_code == 200
    data = response.json()

    assert data["success"] is True
    assert "message" in data


@pytest.mark.asyncio
async def test_react_to_news(client: AsyncClient, published_news, auth_headers: dict):
    """Test adding reaction to news."""
    response = await client.post(
        f"/api/v1/news/{published_news.id}/react",
        headers=auth_headers,
        json={"reaction_type": "like"}
    )

    assert response.status_code in [200, 201]


@pytest.mark.asyncio
async def test_change_reaction(client: AsyncClient, published_news, auth_headers: dict):
    """Test changing reaction type."""
    # First reaction
    await client.post(
        f"/api/v1/news/{published_news.id}/react",
        headers=auth_headers,
        json={"reaction_type": "like"}
    )

    # Change reaction
    response = await client.post(
        f"/api/v1/news/{published_news.id}/react",
        headers=auth_headers,
        json={"reaction_type": "love"}
    )

    assert response.status_code in [200, 201]


@pytest.mark.asyncio
async def test_comment_on_news(client: AsyncClient, published_news, auth_headers: dict):
    """Test commenting on news."""
    response = await client.post(
        f"/api/v1/news/{published_news.id}/comments",
        headers=auth_headers,
        json={"content": "Отличная новость!"}
    )

    assert response.status_code in [200, 201]
    data = response.json()

    assert data["success"] is True


@pytest.mark.asyncio
async def test_get_news_comments(client: AsyncClient, published_news, auth_headers: dict):
    """Test getting comments for news post."""
    # Add a comment first
    await client.post(
        f"/api/v1/news/{published_news.id}/comments",
        headers=auth_headers,
        json={"content": "Тестовый комментарий"}
    )

    response = await client.get(
        f"/api/v1/news/{published_news.id}/comments",
        headers=auth_headers
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_update_news(client: AsyncClient, draft_news, admin_auth_headers: dict):
    """Test updating news post."""
    response = await client.patch(
        f"/api/v1/news/{draft_news.id}",
        headers=admin_auth_headers,
        json={
            "title_ru": "Обновленный заголовок",
            "is_pinned": True,
        }
    )

    assert response.status_code == 200
    data = response.json()

    assert data["title_ru"] == "Обновленный заголовок"
    assert data["is_pinned"] is True


@pytest.mark.asyncio
async def test_delete_draft_news(client: AsyncClient, draft_news, admin_auth_headers: dict):
    """Test deleting draft news."""
    response = await client.delete(
        f"/api/v1/news/{draft_news.id}",
        headers=admin_auth_headers
    )

    assert response.status_code in [200, 204]


@pytest.mark.asyncio
async def test_list_categories(client: AsyncClient, test_category, auth_headers: dict):
    """Test listing news categories."""
    response = await client.get("/api/v1/news/categories", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()

    assert len(data) >= 1
    assert data[0]["code"] == test_category.code


@pytest.mark.asyncio
async def test_news_not_found(client: AsyncClient, auth_headers: dict):
    """Test getting non-existent news."""
    response = await client.get("/api/v1/news/99999", headers=auth_headers)
    assert response.status_code == 404
