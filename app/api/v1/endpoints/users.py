"""
User management endpoints.
"""

import re
from fastapi import APIRouter, Depends, HTTPException, status, Query, Body
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import select, func
from typing import Optional

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User, UserStatus, VALID_SYSTEM_ROLES
from app.models.store import Store
from app.models.role import Role, SystemRoles
from app.schemas.user import UserRead, UserReadWithRelations, UserUpdate, UserCreate
from app.schemas.common import PaginatedResponse
from app.services.user_deletion_service import UserDeletionService, UserForceDeleteError
from app.utils.datetime_utils import utc_now

router = APIRouter()

# Constants for validation
MAX_SEARCH_LENGTH = 100
MAX_PAGE_SIZE = 100


@router.get("", response_model=PaginatedResponse[UserReadWithRelations])
async def list_users(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN,
        SystemRoles.STORE_ADMIN
    )),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    user_id: Optional[int] = None,
    store_id: Optional[int] = None,
    role_id: Optional[int] = None,
    system_role: Optional[str] = None,
    status: Optional[UserStatus] = None,
    search: Optional[str] = Query(None, max_length=MAX_SEARCH_LENGTH),
    sort_by: str = Query("id", pattern="^(id|full_name)$"),
    sort_order: str = Query("asc", pattern="^(asc|desc)$"),
):
    """
    List users with pagination and filters.
    Uses eager loading to avoid N+1 queries.
    """
    # Validate search input
    if search and len(search) < 2:
        raise HTTPException(
            status_code=400,
            detail="Поиск должен содержать минимум 2 символа"
        )

    # Build query with eager loading of relations (fixes N+1)
    query = select(User).options(
        selectinload(User.store),
        selectinload(User.role)
    )

    # Store admin can only see their store
    if current_user.system_role == SystemRoles.STORE_ADMIN:
        query = query.where(User.store_id == current_user.store_id)
    elif store_id:
        query = query.where(User.store_id == store_id)

    if user_id:
        query = query.where(User.id == user_id)
    if role_id:
        query = query.where(User.role_id == role_id)
    if system_role and system_role in VALID_SYSTEM_ROLES:
        query = query.where(User.system_role == system_role)
    if status:
        query = query.where(User.status == status)
    if search:
        # Search is safe from SQL injection via SQLAlchemy parameterization
        search_term = f"%{search}%"
        query = query.where(
            User.full_name.ilike(search_term) |
            User.phone.ilike(search_term) |
            User.employee_code.ilike(search_term)
        )

    # Count total (without eager loading for performance)
    count_query = select(func.count()).select_from(
        select(User.id).where(query.whereclause).subquery()
    ) if query.whereclause is not None else select(func.count(User.id))
    total = (await session.execute(count_query)).scalar() or 0

    # Sort
    sort_col = User.id if sort_by == "id" else User.full_name
    query = query.order_by(sort_col.desc() if sort_order == "desc" else sort_col.asc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(query)
    users = result.scalars().all()

    # Build response using pre-loaded relations (no additional queries)
    items = []
    for user in users:
        items.append(UserReadWithRelations(
            **UserRead.model_validate(user).model_dump(),
            store_name=user.store.name_ru if user.store else None,
            role_name=user.role.name_ru if user.role else None
        ))

    pages = (total + page_size - 1) // page_size

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.get("/{user_id}", response_model=UserReadWithRelations)
async def get_user(
    user_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN,
        SystemRoles.STORE_ADMIN
    )),
):
    """
    Get user by ID with eager-loaded relations.
    """
    # Single query with relations loaded
    query = select(User).options(
        selectinload(User.store),
        selectinload(User.role)
    ).where(User.id == user_id)

    result = await session.execute(query)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    # Store admin can only see their store (IDOR protection)
    if current_user.system_role == SystemRoles.STORE_ADMIN:
        if user.store_id != current_user.store_id:
            raise HTTPException(status_code=403, detail="Нет доступа")

    return UserReadWithRelations(
        **UserRead.model_validate(user).model_dump(),
        store_name=user.store.name_ru if user.store else None,
        role_name=user.role.name_ru if user.role else None
    )


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(
    user_id: int,
    data: UserUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN,
        SystemRoles.STORE_ADMIN
    )),
):
    """
    Update user.
    STORE_ADMIN can only update users from their store.
    """
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    # IDOR protection: Store admin can only update users from their store
    if current_user.system_role == SystemRoles.STORE_ADMIN:
        if user.store_id != current_user.store_id:
            raise HTTPException(status_code=403, detail="Нет доступа к пользователю из другого магазина")

        # Store admin cannot change sensitive fields
        sensitive_fields = {"system_role", "store_id", "is_active", "status"}
        requested_fields = set(data.model_dump(exclude_unset=True).keys())
        if requested_fields & sensitive_fields:
            raise HTTPException(
                status_code=403,
                detail="Недостаточно прав для изменения этих полей"
            )

    # Validate system_role if provided
    update_data = data.model_dump(exclude_unset=True)
    if 'system_role' in update_data and update_data['system_role'] not in VALID_SYSTEM_ROLES:
        raise HTTPException(status_code=400, detail="Недопустимая системная роль")

    # Store admin cannot change system_role
    if current_user.system_role == SystemRoles.STORE_ADMIN and 'system_role' in update_data:
        raise HTTPException(status_code=403, detail="Недостаточно прав")

    for field, value in update_data.items():
        setattr(user, field, value)

    user.updated_at = utc_now()

    session.add(user)
    await session.commit()
    await session.refresh(user)

    return UserRead.model_validate(user)


@router.post("", response_model=UserRead, status_code=201)
async def create_user(
    data: UserCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN,
    )),
):
    """Create a new user. Only SYS_ADMIN and HR_ADMIN."""
    if data.system_role not in VALID_SYSTEM_ROLES:
        raise HTTPException(status_code=400, detail="Недопустимая системная роль")

    # Normalize phone to 992XXXXXXXXX format
    phone = re.sub(r"[\s\-\(\)\+\.]", "", data.phone)
    phone = phone.lstrip("0")
    if not phone.startswith("992"):
        if len(phone) == 9:
            phone = "992" + phone
    if not re.match(r"^992\d{9}$", phone):
        raise HTTPException(status_code=400, detail="Неверный формат номера. Введите 9 цифр номера без кода страны.")

    # Check phone uniqueness
    existing = await session.execute(select(User).where(User.phone == phone))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Пользователь с таким номером уже существует")

    user = User(
        phone=phone,
        full_name=data.full_name,
        store_id=data.store_id,
        role_id=data.role_id,
        system_role=data.system_role,
        position=data.position,
        status="active",
        is_active=True,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return UserRead.model_validate(user)


@router.delete("/{user_id}")
async def delete_user(
    user_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Delete a user. SYS_ADMIN only. Cannot delete yourself."""
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="Нельзя удалить собственный аккаунт")

    try:
        await session.delete(user)
        await session.commit()
        return {"success": True, "message": "Пользователь удалён"}
    except Exception:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Невозможно удалить: у пользователя есть связанные данные. Деактивируйте аккаунт."
        )


@router.delete("/{user_id}/force-delete")
async def force_delete_user(
    user_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Force delete a user with cleanup of dependent rows. SYS_ADMIN only."""
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="Нельзя удалить собственный аккаунт")

    service = UserDeletionService(session)

    try:
        report = await service.force_delete_user(user_id)
        cleaned_rows = max(report.deleted_rows - 1, 0)
        await session.commit()
        return {
            "success": True,
            "message": (
                f"Пользователь удалён безвозвратно. "
                f"Очищено {cleaned_rows} связанных записей, "
                f"обнулено {report.nullified_refs} ссылок."
            ),
            "deleted_count": 1,
            "cleaned_rows": cleaned_rows,
            "nullified_refs": report.nullified_refs,
        }
    except UserForceDeleteError as exc:
        await session.rollback()
        detail = "Невозможно выполнить force delete"
        if exc.remaining_refs:
            detail += ": остались связанные данные в " + ", ".join(exc.remaining_refs[:10])
        raise HTTPException(status_code=409, detail=detail)


# ============ Bulk Operations ============

MAX_BULK_SIZE = 100


@router.post("/bulk-update", response_model=dict)
async def bulk_update_users(
    user_ids: list[int] = Body(...),
    update_data: UserUpdate = Body(...),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """
    Bulk update multiple users.
    Max 100 users at a time.
    """
    if len(user_ids) > MAX_BULK_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Максимум {MAX_BULK_SIZE} пользователей за раз"
        )

    if len(user_ids) == 0:
        raise HTTPException(status_code=400, detail="Список пользователей пуст")

    # Get users
    result = await session.execute(
        select(User).where(User.id.in_(user_ids))
    )
    users = list(result.scalars().all())

    if not users:
        raise HTTPException(status_code=404, detail="Пользователи не найдены")

    # Update each user
    update_fields = update_data.model_dump(exclude_unset=True)
    updated_count = 0

    for user in users:
        for field, value in update_fields.items():
            setattr(user, field, value)
        user.updated_at = utc_now()
        updated_count += 1

    await session.commit()

    return {
        "success": True,
        "updated_count": updated_count,
        "message": f"Обновлено {updated_count} пользователей"
    }


@router.post("/bulk-deactivate", response_model=dict)
async def bulk_deactivate_users(
    user_ids: list[int] = Body(...),
    reason: Optional[str] = Body(None),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """
    Bulk deactivate multiple users.
    Max 100 users at a time.
    """
    if len(user_ids) > MAX_BULK_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Максимум {MAX_BULK_SIZE} пользователей за раз"
        )

    if len(user_ids) == 0:
        raise HTTPException(status_code=400, detail="Список пользователей пуст")

    # Prevent deactivating yourself
    if current_user.id in user_ids:
        raise HTTPException(
            status_code=400,
            detail="Нельзя деактивировать свой аккаунт"
        )

    # Get users
    result = await session.execute(
        select(User).where(User.id.in_(user_ids))
    )
    users = list(result.scalars().all())

    if not users:
        raise HTTPException(status_code=404, detail="Пользователи не найдены")

    # Deactivate
    deactivated_count = 0
    for user in users:
        if user.status != UserStatus.INACTIVE:
            user.status = UserStatus.INACTIVE
            user.is_active = False
            user.updated_at = utc_now()
            deactivated_count += 1

    await session.commit()

    return {
        "success": True,
        "deactivated_count": deactivated_count,
        "message": f"Деактивировано {deactivated_count} пользователей"
    }


@router.post("/bulk-activate", response_model=dict)
async def bulk_activate_users(
    user_ids: list[int],
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.HR_ADMIN
    )),
):
    """
    Bulk activate multiple users.
    Max 100 users at a time.
    """
    if len(user_ids) > MAX_BULK_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Максимум {MAX_BULK_SIZE} пользователей за раз"
        )

    if len(user_ids) == 0:
        raise HTTPException(status_code=400, detail="Список пользователей пуст")

    # Get users
    result = await session.execute(
        select(User).where(User.id.in_(user_ids))
    )
    users = list(result.scalars().all())

    if not users:
        raise HTTPException(status_code=404, detail="Пользователи не найдены")

    # Activate
    activated_count = 0
    for user in users:
        if user.status == UserStatus.INACTIVE:
            user.status = UserStatus.ACTIVE
            user.is_active = True
            user.updated_at = utc_now()
            activated_count += 1

    await session.commit()

    return {
        "success": True,
        "activated_count": activated_count,
        "message": f"Активировано {activated_count} пользователей"
    }


@router.post("/bulk-assign-role", response_model=dict)
async def bulk_assign_role(
    user_ids: list[int],
    role_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """
    Bulk assign role to multiple users.
    Admin only. Max 100 users at a time.
    """
    if len(user_ids) > MAX_BULK_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Максимум {MAX_BULK_SIZE} пользователей за раз"
        )

    if len(user_ids) == 0:
        raise HTTPException(status_code=400, detail="Список пользователей пуст")

    # Check role exists
    role_result = await session.execute(select(Role).where(Role.id == role_id))
    role = role_result.scalar_one_or_none()
    if not role:
        raise HTTPException(status_code=404, detail="Роль не найдена")

    # Get users
    result = await session.execute(
        select(User).where(User.id.in_(user_ids))
    )
    users = list(result.scalars().all())

    if not users:
        raise HTTPException(status_code=404, detail="Пользователи не найдены")

    # Assign role
    assigned_count = 0
    for user in users:
        user.role_id = role_id
        user.updated_at = utc_now()
        assigned_count += 1

    await session.commit()

    return {
        "success": True,
        "assigned_count": assigned_count,
        "role_name": role.name_ru,
        "message": f"Роль '{role.name_ru}' назначена {assigned_count} пользователям"
    }


@router.post("/bulk-delete", response_model=dict)
async def bulk_delete_users(
    user_ids: list[int],
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """
    Bulk delete users. SYS_ADMIN only.
    Users with related data are deactivated instead of deleted.
    """
    if len(user_ids) > MAX_BULK_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Максимум {MAX_BULK_SIZE} пользователей за раз"
        )

    if len(user_ids) == 0:
        raise HTTPException(status_code=400, detail="Список пользователей пуст")

    if current_user.id in user_ids:
        raise HTTPException(status_code=400, detail="Нельзя удалить свой аккаунт")

    result = await session.execute(select(User).where(User.id.in_(user_ids)))
    users = list(result.scalars().all())

    if not users:
        raise HTTPException(status_code=404, detail="Пользователи не найдены")

    deleted_count = 0
    deactivated_count = 0

    for user in users:
        try:
            sp = await session.begin_nested()
            await session.delete(user)
            await session.flush()
            await sp.commit()
            deleted_count += 1
        except Exception:
            await sp.rollback()
            user.status = UserStatus.INACTIVE
            user.is_active = False
            user.updated_at = utc_now()
            deactivated_count += 1

    await session.commit()

    msg = f"Удалено {deleted_count} пользователей"
    if deactivated_count:
        msg += f", деактивировано {deactivated_count} (есть связанные данные)"

    return {
        "success": True,
        "deleted_count": deleted_count,
        "deactivated_count": deactivated_count,
        "message": msg
    }
