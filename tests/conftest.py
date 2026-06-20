"""
Pytest fixtures and configuration.
"""

import asyncio
from typing import AsyncGenerator, Generator

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

from app.main import app
from app.core.database import get_session
from app.core.config import settings
from app.models import load_all_models
from app.models.user import User, UserStatus, LanguagePreference
from app.models.store import Store
from app.core.security import create_access_token


# Test database URL (SQLite in memory)
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="function")
async def test_engine():
    """Create test database engine."""
    load_all_models()

    engine = create_async_engine(
        TEST_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )

    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)

    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def test_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create test database session."""
    async_session_maker = async_sessionmaker(
        test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with async_session_maker() as session:
        yield session


@pytest_asyncio.fixture(scope="function")
async def client(test_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Create test HTTP client with dependency override."""

    async def override_get_session():
        yield test_session

    app.dependency_overrides[get_session] = override_get_session

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def test_store(test_session: AsyncSession) -> Store:
    """Create a test store."""
    store = Store(
        code="TEST001",
        name_ru="Тестовый магазин",
        name_tj="Магозаи санҷишӣ",
        region="Душанбе",
        city="Душанбе",
        is_active=True,
    )
    test_session.add(store)
    await test_session.commit()
    await test_session.refresh(store)
    return store


@pytest_asyncio.fixture
async def test_user(test_session: AsyncSession, test_store: Store) -> User:
    """Create a test user."""
    user = User(
        phone="992901234567",
        full_name="Тестовый Пользователь",
        first_name="Тестовый",
        last_name="Пользователь",
        employee_code="EMP001",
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


@pytest_asyncio.fixture
async def admin_user(test_session: AsyncSession, test_store: Store) -> User:
    """Create an admin user."""
    user = User(
        phone="992901234568",
        full_name="Админ Системы",
        first_name="Админ",
        last_name="Системы",
        employee_code="ADMIN001",
        store_id=test_store.id,
        system_role="sys_admin",
        status=UserStatus.ACTIVE,
        is_active=True,
        language_pref=LanguagePreference.RU,
    )
    test_session.add(user)
    await test_session.commit()
    await test_session.refresh(user)
    return user


@pytest.fixture
def auth_headers(test_user: User) -> dict:
    """Get auth headers for test user."""
    token = create_access_token(
        data={
            "sub": str(test_user.id),
            "role": test_user.system_role,
            "phone": test_user.phone,
        }
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_auth_headers(admin_user: User) -> dict:
    """Get auth headers for admin user."""
    token = create_access_token(
        data={
            "sub": str(admin_user.id),
            "role": admin_user.system_role,
            "phone": admin_user.phone,
        }
    )
    return {"Authorization": f"Bearer {token}"}
