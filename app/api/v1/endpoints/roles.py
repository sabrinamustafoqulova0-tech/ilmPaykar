"""
Role management endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.role import Role, SystemRoles
from app.models.user import User
from app.schemas.role import RoleCreate, RoleUpdate, RoleRead, RoleListItem

router = APIRouter()


@router.get("", response_model=list[RoleListItem])
async def list_roles(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
    active_only: bool = True,
):
    """
    List all roles.
    """
    query = select(Role)
    if active_only:
        query = query.where(Role.is_active == True)
    query = query.order_by(Role.name_ru)

    result = await session.execute(query)
    roles = result.scalars().all()

    return [RoleListItem.model_validate(r) for r in roles]


@router.get("/{role_id}", response_model=RoleRead)
async def get_role(
    role_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user_required),
):
    """
    Get role by ID.
    """
    result = await session.execute(select(Role).where(Role.id == role_id))
    role = result.scalar_one_or_none()

    if not role:
        raise HTTPException(status_code=404, detail="Роль не найдена")

    return RoleRead.model_validate(role)


@router.post("", response_model=RoleRead, status_code=status.HTTP_201_CREATED)
async def create_role(
    data: RoleCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """
    Create new role.
    """
    # Check for duplicate code
    existing = await session.execute(select(Role).where(Role.code == data.code))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Роль с таким кодом уже существует")

    import json
    role_data = data.model_dump()
    if role_data.get("permissions"):
        role_data["permissions"] = json.dumps(role_data["permissions"])

    role = Role(**role_data)
    session.add(role)
    await session.commit()
    await session.refresh(role)

    return RoleRead.model_validate(role)


@router.patch("/{role_id}", response_model=RoleRead)
async def update_role(
    role_id: int,
    data: RoleUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """
    Update role.
    """
    result = await session.execute(select(Role).where(Role.id == role_id))
    role = result.scalar_one_or_none()

    if not role:
        raise HTTPException(status_code=404, detail="Роль не найдена")

    import json
    update_data = data.model_dump(exclude_unset=True)
    if "permissions" in update_data and update_data["permissions"]:
        update_data["permissions"] = json.dumps(update_data["permissions"])

    for field, value in update_data.items():
        setattr(role, field, value)

    from datetime import datetime
    role.updated_at = utc_now()

    session.add(role)
    await session.commit()
    await session.refresh(role)

    return RoleRead.model_validate(role)


@router.delete("/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_role(
    role_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """
    Delete role permanently.
    """
    result = await session.execute(select(Role).where(Role.id == role_id))
    role = result.scalar_one_or_none()

    if not role:
        raise HTTPException(status_code=404, detail="Роль не найдена")

    await session.delete(role)
    await session.commit()
