"""
Tests for user endpoints.
"""

import pytest
from httpx import AsyncClient

from app.models.user import User


@pytest.mark.asyncio
async def test_get_users_unauthorized(client: AsyncClient):
    """Test users list without auth."""
    response = await client.get("/api/v1/users")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_users_as_learner(client: AsyncClient, auth_headers: dict):
    """Test users list as regular learner - should be forbidden or limited."""
    response = await client.get("/api/v1/users", headers=auth_headers)

    # Depending on your implementation, might be 403 or limited results
    # Adjust based on actual permissions
    assert response.status_code in [200, 403]


@pytest.mark.asyncio
async def test_get_users_as_admin(
    client: AsyncClient,
    admin_auth_headers: dict,
    test_user: User
):
    """Test users list as admin."""
    response = await client.get("/api/v1/users", headers=admin_auth_headers)

    assert response.status_code == 200
    data = response.json()

    # Should be paginated response
    assert "items" in data or isinstance(data, list)


@pytest.mark.asyncio
async def test_get_user_by_id(
    client: AsyncClient,
    admin_auth_headers: dict,
    test_user: User
):
    """Test get specific user by ID."""
    response = await client.get(
        f"/api/v1/users/{test_user.id}",
        headers=admin_auth_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == test_user.id


@pytest.mark.asyncio
async def test_get_nonexistent_user(client: AsyncClient, admin_auth_headers: dict):
    """Test get non-existent user."""
    response = await client.get("/api/v1/users/99999", headers=admin_auth_headers)

    assert response.status_code == 404
