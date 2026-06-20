"""
Tests for health check endpoint.
"""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_endpoint_exists(client: AsyncClient):
    """Test that health endpoint returns 200."""
    response = await client.get("/health")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_health_response_structure(client: AsyncClient):
    """Test health response has correct structure."""
    response = await client.get("/health")
    data = response.json()

    assert "status" in data
    assert "version" in data
    assert "database" in data
    assert "redis" in data
    assert "timestamp" in data


@pytest.mark.asyncio
async def test_health_includes_request_id(client: AsyncClient):
    """Test that response includes X-Request-ID header."""
    response = await client.get("/health")

    # Request ID should be in response headers
    assert "X-Request-ID" in response.headers


@pytest.mark.asyncio
async def test_root_endpoint(client: AsyncClient):
    """Test root endpoint."""
    response = await client.get("/")
    assert response.status_code == 200

    data = response.json()
    assert "message" in data
    assert "docs" in data
