"""
Tests for store endpoints.
"""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_list_stores_unauthorized(client: AsyncClient):
    """Test listing stores without auth."""
    response = await client.get("/api/v1/stores")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_stores(client: AsyncClient, test_store, auth_headers: dict):
    """Test listing stores with auth."""
    response = await client.get("/api/v1/stores", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()

    assert isinstance(data, list)
    assert len(data) >= 1
    assert data[0]["code"] == test_store.code
    assert data[0]["name_ru"] == test_store.name_ru


@pytest.mark.asyncio
async def test_get_store(client: AsyncClient, test_store, auth_headers: dict):
    """Test getting single store."""
    response = await client.get(f"/api/v1/stores/{test_store.id}", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()

    assert data["id"] == test_store.id
    assert data["code"] == test_store.code
    assert data["name_ru"] == test_store.name_ru
    assert data["name_tj"] == test_store.name_tj


@pytest.mark.asyncio
async def test_get_store_not_found(client: AsyncClient, auth_headers: dict):
    """Test getting non-existent store."""
    response = await client.get("/api/v1/stores/99999", headers=auth_headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_create_store_as_admin(client: AsyncClient, admin_auth_headers: dict):
    """Test creating store as admin."""
    response = await client.post(
        "/api/v1/stores",
        headers=admin_auth_headers,
        json={
            "code": "NEW001",
            "name_ru": "Новый магазин",
            "name_tj": "Мағозаи нав",
            "city": "Душанбе",
            "region": "Душанбе",
        }
    )

    assert response.status_code == 201
    data = response.json()

    assert data["code"] == "NEW001"
    assert data["name_ru"] == "Новый магазин"
    assert data["is_active"] is True


@pytest.mark.asyncio
async def test_create_store_as_learner_forbidden(client: AsyncClient, auth_headers: dict):
    """Test that regular user cannot create store."""
    response = await client.post(
        "/api/v1/stores",
        headers=auth_headers,
        json={
            "code": "FAIL001",
            "name_ru": "Тест",
            "name_tj": "Тест",
        }
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_update_store(client: AsyncClient, test_store, admin_auth_headers: dict):
    """Test updating store."""
    response = await client.patch(
        f"/api/v1/stores/{test_store.id}",
        headers=admin_auth_headers,
        json={
            "name_ru": "Обновленное название",
        }
    )

    assert response.status_code == 200
    data = response.json()

    assert data["name_ru"] == "Обновленное название"
    assert data["name_tj"] == test_store.name_tj  # Unchanged


@pytest.mark.asyncio
async def test_create_duplicate_store_code(client: AsyncClient, test_store, admin_auth_headers: dict):
    """Test creating store with duplicate code."""
    response = await client.post(
        "/api/v1/stores",
        headers=admin_auth_headers,
        json={
            "code": test_store.code,  # Duplicate
            "name_ru": "Дубликат",
            "name_tj": "Дубликат",
        }
    )

    assert response.status_code == 400
    assert "существует" in response.json()["detail"].lower()
