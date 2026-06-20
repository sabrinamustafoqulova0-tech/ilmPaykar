"""
Store management endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, func
from typing import Optional

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.store import Store
from app.models.user import User
from app.models.role import SystemRoles
from app.schemas.store import StoreCreate, StoreUpdate, StoreRead, StoreListItem
from app.schemas.common import PaginatedResponse

router = APIRouter()


@router.get("", response_model=list[StoreListItem])
async def list_stores(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
    active_only: bool = True,
):
    """
    List all stores.
    """
    query = select(Store)
    if active_only:
        query = query.where(Store.is_active == True)
    query = query.order_by(Store.name_ru)

    result = await session.execute(query)
    stores = result.scalars().all()

    return [StoreListItem.model_validate(s) for s in stores]


@router.get("/{store_id}", response_model=StoreRead)
async def get_store(
    store_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """
    Get store by ID.
    """
    result = await session.execute(select(Store).where(Store.id == store_id))
    store = result.scalar_one_or_none()

    if not store:
        raise HTTPException(status_code=404, detail="Магазин не найден")

    return StoreRead.model_validate(store)


@router.post("", response_model=StoreRead, status_code=status.HTTP_201_CREATED)
async def create_store(
    data: StoreCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN)),
):
    """
    Create new store.
    """
    # Check for duplicate code
    existing = await session.execute(select(Store).where(Store.code == data.code))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Магазин с таким кодом уже существует")

    store = Store(**data.model_dump())
    session.add(store)
    await session.commit()
    await session.refresh(store)

    return StoreRead.model_validate(store)


@router.patch("/{store_id}", response_model=StoreRead)
async def update_store(
    store_id: int,
    data: StoreUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.HR_ADMIN)),
):
    """
    Update store.
    """
    result = await session.execute(select(Store).where(Store.id == store_id))
    store = result.scalar_one_or_none()

    if not store:
        raise HTTPException(status_code=404, detail="Магазин не найден")

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(store, field, value)

    from datetime import datetime
    store.updated_at = utc_now()

    session.add(store)
    await session.commit()
    await session.refresh(store)

    return StoreRead.model_validate(store)


@router.delete("/{store_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_store(
    store_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """
    Delete store permanently.
    """
    result = await session.execute(select(Store).where(Store.id == store_id))
    store = result.scalar_one_or_none()

    if not store:
        raise HTTPException(status_code=404, detail="Магазин не найден")

    await session.delete(store)
    await session.commit()
