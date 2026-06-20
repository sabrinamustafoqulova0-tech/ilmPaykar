"""
Tests for authentication endpoints.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


@pytest.mark.asyncio
async def test_request_otp_user_not_found(client: AsyncClient):
    """Test OTP request for non-existent user."""
    response = await client.post(
        "/api/v1/auth/request-otp",
        json={"phone": "992999999999"}
    )

    assert response.status_code == 400
    assert "не найден" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_request_otp_invalid_phone_format(client: AsyncClient):
    """Test OTP request with invalid phone format."""
    response = await client.post(
        "/api/v1/auth/request-otp",
        json={"phone": "123"}
    )

    # Should return validation error or user not found
    assert response.status_code in [400, 422]


@pytest.mark.asyncio
async def test_verify_otp_no_active_code(client: AsyncClient, test_user: User):
    """Test OTP verification without active code."""
    response = await client.post(
        "/api/v1/auth/verify-otp",
        json={
            "phone": test_user.phone,
            "code": "123456"
        }
    )

    assert response.status_code == 401
    assert "истёк" in response.json()["detail"].lower() or "не найден" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_refresh_token_invalid(client: AsyncClient):
    """Test refresh with invalid token."""
    response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": "invalid-token"}
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_me_unauthorized(client: AsyncClient):
    """Test /me endpoint without auth."""
    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_me_authorized(client: AsyncClient, test_user: User, auth_headers: dict):
    """Test /me endpoint with valid auth."""
    response = await client.get("/api/v1/auth/me", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()

    assert data["id"] == test_user.id
    assert data["phone"] == test_user.phone
    assert data["full_name"] == test_user.full_name
    assert data["system_role"] == test_user.system_role


@pytest.mark.asyncio
async def test_logout(client: AsyncClient, auth_headers: dict):
    """Test logout endpoint."""
    response = await client.post("/api/v1/auth/logout", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True


@pytest.mark.asyncio
async def test_me_inactive_user(
    client: AsyncClient,
    test_session: AsyncSession,
    test_user: User
):
    """Test /me with deactivated user."""
    from app.core.security import create_access_token

    # Deactivate user
    test_user.is_active = False
    test_session.add(test_user)
    await test_session.commit()

    # Try to access with old token
    token = create_access_token(
        data={
            "sub": str(test_user.id),
            "role": test_user.system_role,
            "phone": test_user.phone,
        }
    )

    response = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 403
    assert "деактивирован" in response.json()["detail"].lower()
