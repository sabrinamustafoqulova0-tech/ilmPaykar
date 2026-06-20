"""
Tests for knowledge base article workflows.
"""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_kb_article_without_category(client: AsyncClient, admin_auth_headers: dict):
    """Admin can create an article without category_id."""
    response = await client.post(
        "/api/v1/kb/articles",
        headers=admin_auth_headers,
        json={
            "title_ru": "Новая статья без категории",
            "title_tj": "Мақолаи нав бе категория",
            "content_ru": "<p>Текст статьи</p>",
            "content_tj": "<p>Матни мақола</p>",
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["title"] == "Новая статья без категории"
    assert data["category_id"] is None
    assert data["slug"]
    assert data["status"] == "draft"


@pytest.mark.asyncio
async def test_publish_kb_article_without_category(client: AsyncClient, admin_auth_headers: dict, auth_headers: dict):
    """Article without category can be published and listed for learners."""
    create_response = await client.post(
        "/api/v1/kb/articles",
        headers=admin_auth_headers,
        json={
            "title_ru": "Опубликованная статья без категории",
            "content_ru": "<p>Опубликованный текст</p>",
        },
    )

    assert create_response.status_code == 200
    article = create_response.json()

    publish_response = await client.post(
        f"/api/v1/kb/articles/{article['id']}/publish",
        headers=admin_auth_headers,
    )

    assert publish_response.status_code == 200

    list_response = await client.get(
        "/api/v1/kb/articles",
        headers=auth_headers,
    )

    assert list_response.status_code == 200
    items = list_response.json()
    created_article = next(item for item in items if item["id"] == article["id"])
    assert created_article["category_id"] is None
    assert created_article["status"] == "published"
