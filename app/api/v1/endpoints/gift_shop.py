"""
Gift Shop API endpoints.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Any, Optional, List

from app.core.database import get_session
from app.core.security import get_current_user_required, require_roles
from app.models.user import User
from app.models.role import SystemRoles
from app.models.gift_shop import GiftOrderStatus
from app.schemas.gift_shop import (
    GiftCategoryCreate, GiftCategoryUpdate, GiftCategoryRead, GiftCategoryTree,
    GiftItemCreate, GiftItemUpdate, GiftItemRead, GiftItemListRead,
    GiftOrderCreate, GiftOrderRead, GiftOrderStatusUpdate,
    GiftReviewCreate, GiftReviewRead,
    WishlistItemRead, WishlistUpdate,
    GiftShopStats, UserGiftShopStats,
    SalesReportResponse, TopItemsReport, StoresSalesReport, TopBuyersReport, DailySalesReport
)
from datetime import datetime
from app.schemas.common import PaginatedResponse, MessageResponse

router = APIRouter()


def get_gift_shop_service(session: AsyncSession = Depends(get_session)) -> Any:
    from app.services.gift_shop_service import GiftShopService

    return GiftShopService(session)


# ============ Categories ============

@router.get("/categories", response_model=List[GiftCategoryRead])
async def list_categories(
    parent_id: Optional[int] = None,
    is_active: Optional[bool] = True,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get gift categories."""
    categories = await service.get_categories(parent_id=parent_id, is_active=is_active)
    return [GiftCategoryRead.model_validate(c) for c in categories]


@router.get("/categories/tree")
async def get_category_tree(
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get full category tree with item counts."""
    return await service.get_category_tree()


@router.post("/categories", response_model=GiftCategoryRead, status_code=status.HTTP_201_CREATED)
async def create_category(
    data: GiftCategoryCreate,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Create a gift category (admin)."""
    category = await service.create_category(data)
    return GiftCategoryRead.model_validate(category)


@router.get("/categories/{category_id}", response_model=GiftCategoryRead)
async def get_category(
    category_id: int,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get category by ID."""
    category = await service.get_category(category_id)
    if not category:
        raise HTTPException(status_code=404, detail="Категория не найдена")
    return GiftCategoryRead.model_validate(category)


@router.patch("/categories/{category_id}", response_model=GiftCategoryRead)
async def update_category(
    category_id: int,
    data: GiftCategoryUpdate,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Update category (admin)."""
    category = await service.update_category(category_id, data)
    if not category:
        raise HTTPException(status_code=404, detail="Категория не найдена")
    return GiftCategoryRead.model_validate(category)


@router.delete("/categories/{category_id}", response_model=MessageResponse)
async def delete_category(
    category_id: int,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN)),
):
    """Delete category (admin). Items will be moved to parent category."""
    success = await service.delete_category(category_id)
    if not success:
        raise HTTPException(status_code=404, detail="Категория не найдена")
    return MessageResponse(success=True, message="Категория удалена")


# ============ Items ============

@router.get("/items", response_model=PaginatedResponse)
async def list_items(
    category_id: Optional[int] = None,
    search: Optional[str] = None,
    is_featured: Optional[bool] = None,
    in_stock_only: bool = False,
    min_price: Optional[int] = None,
    max_price: Optional[int] = None,
    tags: Optional[str] = Query(None, description="Comma-separated tags"),
    sort_by: str = Query("sort_order", regex="^(sort_order|price_asc|price_desc|popular|newest)$"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get gift items with filtering."""
    tags_list = tags.split(",") if tags else None

    items, total = await service.get_items(
        user_id=current_user.id,
        category_id=category_id,
        search=search,
        is_featured=is_featured,
        in_stock_only=in_stock_only,
        min_price=min_price,
        max_price=max_price,
        tags=tags_list,
        sort_by=sort_by,
        limit=limit,
        offset=offset
    )

    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/items/featured", response_model=List[dict])
async def get_featured_items(
    limit: int = Query(10, ge=1, le=50),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get featured items."""
    items, _ = await service.get_items(
        user_id=current_user.id,
        is_featured=True,
        in_stock_only=True,
        limit=limit
    )
    return items


@router.post("/items", response_model=GiftItemRead, status_code=status.HTTP_201_CREATED)
async def create_item(
    data: GiftItemCreate,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Create a gift item (admin)."""
    item = await service.create_item(data, created_by=current_user.id)
    items, _ = await service.get_items(user_id=current_user.id, limit=1)
    # Get formatted item
    formatted = next((i for i in items if i["id"] == item.id), None)
    if formatted:
        return formatted
    return GiftItemRead.model_validate(item)


@router.post("/items/upload-image")
async def upload_item_image(
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Upload gift item image (admin)."""
    from app.core.storage import storage_service

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл пустой"
        )

    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Файл слишком большой (макс. 5MB)"
        )

    content_type = file.content_type or ""
    if not content_type.startswith("image/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Разрешены только изображения"
        )

    ext = file.filename.rsplit(".", 1)[-1].lower() if file.filename and "." in file.filename else "jpg"
    file_path = f"gift-shop/items/{current_user.id}/{uuid.uuid4().hex}.{ext}"
    image_url = await storage_service.upload_file(content, file_path, content_type)
    return {"image_url": image_url}


@router.get("/items/{item_id}", response_model=dict)
async def get_item(
    item_id: int,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get item by ID."""
    items, _ = await service.get_items(user_id=current_user.id, is_active=None, limit=1000)
    item = next((i for i in items if i["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Товар не найден")
    return item


@router.patch("/items/{item_id}", response_model=dict)
async def update_item(
    item_id: int,
    data: GiftItemUpdate,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Update item (admin)."""
    item = await service.update_item(item_id, data)
    if not item:
        raise HTTPException(status_code=404, detail="Товар не найден")

    # Get formatted item
    items, _ = await service.get_items(user_id=current_user.id, is_active=None, limit=1000)
    formatted = next((i for i in items if i["id"] == item_id), None)
    return formatted


@router.delete("/items/{item_id}", response_model=MessageResponse)
async def delete_item(
    item_id: int,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Delete (deactivate) item (admin)."""
    success = await service.delete_item(item_id)
    if not success:
        raise HTTPException(status_code=404, detail="Товар не найден")
    return MessageResponse(success=True, message="Товар деактивирован")


@router.post("/items/{item_id}/stock", response_model=MessageResponse)
async def update_item_stock(
    item_id: int,
    quantity_change: int = Query(..., description="Positive to add, negative to remove"),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN)),
):
    """Update item stock (admin)."""
    success = await service.update_stock(item_id, quantity_change)
    if not success:
        raise HTTPException(status_code=404, detail="Товар не найден")
    return MessageResponse(success=True, message="Остаток обновлён")


# ============ Orders ============

@router.post("/orders", response_model=GiftOrderRead, status_code=status.HTTP_201_CREATED)
async def create_order(
    data: GiftOrderCreate,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Create a new order."""
    success, order, message = await service.create_order(current_user.id, data)
    if not success:
        raise HTTPException(status_code=400, detail=message)

    order = await service.get_order(order.id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    order_payload = {key: value for key, value in order.__dict__.items() if key != "items"}

    return GiftOrderRead(
        **order_payload,
        status_display=_get_status_display(order.status),
        items=[{
            "id": item.id,
            "item_id": item.item_id,
            "item_name_ru": item.item_name_ru,
            "item_name_tj": item.item_name_tj,
            "item_image_url": item.item_image_url,
            "quantity": item.quantity,
            "points_price": item.points_price,
            "total_points": item.total_points
        } for item in order.items]
    )


@router.get("/orders", response_model=PaginatedResponse)
async def get_my_orders(
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's orders."""
    orders, total = await service.get_user_orders(
        user_id=current_user.id,
        status=status_filter,
        limit=limit,
        offset=offset
    )

    formatted = []
    for order in orders:
        formatted.append({
            **order.__dict__,
            "status_display": _get_status_display(order.status),
            "items": [{
                "id": item.id,
                "item_id": item.item_id,
                "item_name_ru": item.item_name_ru,
                "item_name_tj": item.item_name_tj,
                "item_image_url": item.item_image_url,
                "quantity": item.quantity,
                "points_price": item.points_price,
                "total_points": item.total_points
            } for item in order.items]
        })

    return PaginatedResponse(items=formatted, total=total, limit=limit, offset=offset)


@router.get("/orders/{order_id}", response_model=dict)
async def get_order(
    order_id: int,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get order by ID."""
    order = await service.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    # Check ownership (unless admin)
    if order.user_id != current_user.id and current_user.system_role not in [SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN]:
        raise HTTPException(status_code=403, detail="Доступ запрещён")

    return {
        **order.__dict__,
        "status_display": _get_status_display(order.status),
        "items": [{
            "id": item.id,
            "item_id": item.item_id,
            "item_name_ru": item.item_name_ru,
            "item_name_tj": item.item_name_tj,
            "item_image_url": item.item_image_url,
            "quantity": item.quantity,
            "points_price": item.points_price,
            "total_points": item.total_points
        } for item in order.items]
    }


@router.post("/orders/{order_id}/cancel", response_model=MessageResponse)
async def cancel_order(
    order_id: int,
    reason: Optional[str] = Query(None, max_length=500),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Cancel own order (only if status is 'created')."""
    order = await service.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    if order.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Доступ запрещён")

    if order.status != GiftOrderStatus.CREATED:
        raise HTTPException(status_code=400, detail="Заказ уже обрабатывается и не может быть отменён")

    data = GiftOrderStatusUpdate(status=GiftOrderStatus.CANCELLED, note=reason)
    success, _, message = await service.update_order_status(order_id, data, current_user.id)

    if not success:
        raise HTTPException(status_code=400, detail=message)

    return MessageResponse(success=True, message="Заказ отменён, баллы возвращены")


# ============ Admin Orders ============

@router.get("/admin/orders", response_model=PaginatedResponse)
async def list_all_orders(
    status_filter: Optional[str] = Query(None, alias="status"),
    store_id: Optional[int] = None,
    search: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.STORE_ADMIN
    )),
):
    """Get all orders (admin)."""
    # Store admin can only see orders for their store
    if current_user.system_role == SystemRoles.STORE_ADMIN:
        store_id = current_user.store_id

    orders, total = await service.get_all_orders(
        status=status_filter,
        store_id=store_id,
        search=search,
        limit=limit,
        offset=offset
    )

    for order in orders:
        order["status_display"] = _get_status_display(order["status"])

    return PaginatedResponse(items=orders, total=total, limit=limit, offset=offset)


@router.post("/admin/orders/{order_id}/status", response_model=MessageResponse)
async def update_order_status(
    order_id: int,
    data: GiftOrderStatusUpdate,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.STORE_ADMIN
    )),
):
    """Update order status (admin)."""
    success, order, message = await service.update_order_status(order_id, data, current_user.id)
    if not success:
        raise HTTPException(status_code=400, detail=message)

    return MessageResponse(success=True, message=f"Статус обновлён: {_get_status_display(order.status)}")


@router.post("/admin/orders/{order_id}/approve", response_model=MessageResponse)
async def approve_order(
    order_id: int,
    note: Optional[str] = Query(None, max_length=500),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.STORE_ADMIN
    )),
):
    """Approve order (admin shortcut)."""
    data = GiftOrderStatusUpdate(status=GiftOrderStatus.APPROVED, note=note)
    success, _, message = await service.update_order_status(order_id, data, current_user.id)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return MessageResponse(success=True, message="Заказ одобрен")


@router.post("/admin/orders/{order_id}/ready", response_model=MessageResponse)
async def mark_order_ready(
    order_id: int,
    note: Optional[str] = Query(None, max_length=500),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.STORE_ADMIN
    )),
):
    """Mark order as ready for pickup/delivery (admin shortcut)."""
    data = GiftOrderStatusUpdate(status=GiftOrderStatus.READY, note=note)
    success, _, message = await service.update_order_status(order_id, data, current_user.id)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return MessageResponse(success=True, message="Заказ готов к выдаче")


@router.post("/admin/orders/{order_id}/deliver", response_model=MessageResponse)
async def mark_order_delivered(
    order_id: int,
    note: Optional[str] = Query(None, max_length=500),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.STORE_ADMIN
    )),
):
    """Mark order as delivered (admin shortcut)."""
    data = GiftOrderStatusUpdate(status=GiftOrderStatus.DELIVERED, note=note)
    success, _, message = await service.update_order_status(order_id, data, current_user.id)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return MessageResponse(success=True, message="Заказ выдан")


@router.post("/admin/orders/{order_id}/reject", response_model=MessageResponse)
async def reject_order(
    order_id: int,
    reason: str = Query(..., min_length=1, max_length=500),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Reject order (admin shortcut)."""
    data = GiftOrderStatusUpdate(status=GiftOrderStatus.REJECTED, note=reason)
    success, _, message = await service.update_order_status(order_id, data, current_user.id)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return MessageResponse(success=True, message="Заказ отклонён, баллы возвращены")


# ============ Wishlist ============

@router.get("/wishlist", response_model=List[dict])
async def get_wishlist(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's wishlist."""
    return await service.get_wishlist(current_user.id, limit=limit, offset=offset)


@router.post("/wishlist/{item_id}", response_model=MessageResponse)
async def add_to_wishlist(
    item_id: int,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Add item to wishlist."""
    await service.add_to_wishlist(current_user.id, item_id)
    return MessageResponse(success=True, message="Добавлено в избранное")


@router.delete("/wishlist/{item_id}", response_model=MessageResponse)
async def remove_from_wishlist(
    item_id: int,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Remove item from wishlist."""
    success = await service.remove_from_wishlist(current_user.id, item_id)
    if not success:
        raise HTTPException(status_code=404, detail="Товар не найден в избранном")
    return MessageResponse(success=True, message="Удалено из избранного")


# ============ Reviews ============

@router.get("/items/{item_id}/reviews", response_model=List[dict])
async def get_item_reviews(
    item_id: int,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get reviews for an item."""
    return await service.get_item_reviews(item_id, limit=limit, offset=offset)


@router.post("/reviews", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_review(
    data: GiftReviewCreate,
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Create a review for an item (must have received the item)."""
    success, review, message = await service.create_review(current_user.id, data)
    if not success:
        raise HTTPException(status_code=400, detail=message)

    return {
        "id": review.id,
        "item_id": review.item_id,
        "rating": review.rating,
        "title": review.title,
        "text": review.text,
        "created_at": review.created_at,
        "message": message
    }


# ============ Stats ============

@router.get("/stats/me", response_model=UserGiftShopStats)
async def get_my_stats(
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(get_current_user_required),
):
    """Get current user's gift shop statistics."""
    stats = await service.get_user_stats(current_user.id)
    return UserGiftShopStats(**stats)


@router.get("/admin/stats", response_model=GiftShopStats)
async def get_shop_stats(
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Get gift shop statistics (admin)."""
    stats = await service.get_stats()
    return GiftShopStats(**stats)


# ============ Admin Reports ============

@router.get("/admin/reports/sales", response_model=SalesReportResponse)
async def get_sales_report(
    date_from: Optional[datetime] = Query(None, description="Начало периода"),
    date_to: Optional[datetime] = Query(None, description="Конец периода"),
    store_id: Optional[int] = Query(None, description="Фильтр по подразделению"),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Общий отчет по продажам за период."""
    report = await service.get_sales_report(
        date_from=date_from,
        date_to=date_to,
        store_id=store_id
    )
    return SalesReportResponse(**report)


@router.get("/admin/reports/top-items", response_model=TopItemsReport)
async def get_top_items_report(
    date_from: Optional[datetime] = Query(None, description="Начало периода"),
    date_to: Optional[datetime] = Query(None, description="Конец периода"),
    limit: int = Query(20, ge=1, le=100, description="Лимит записей"),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Топ продаваемых товаров."""
    items = await service.get_top_items_report(
        date_from=date_from,
        date_to=date_to,
        limit=limit
    )
    return TopItemsReport(items=items)


@router.get("/admin/reports/stores", response_model=StoresSalesReport)
async def get_stores_sales_report(
    date_from: Optional[datetime] = Query(None, description="Начало периода"),
    date_to: Optional[datetime] = Query(None, description="Конец периода"),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Продажи по подразделениям."""
    stores = await service.get_stores_sales_report(
        date_from=date_from,
        date_to=date_to
    )
    return StoresSalesReport(stores=stores)


@router.get("/admin/reports/top-buyers", response_model=TopBuyersReport)
async def get_top_buyers_report(
    date_from: Optional[datetime] = Query(None, description="Начало периода"),
    date_to: Optional[datetime] = Query(None, description="Конец периода"),
    limit: int = Query(50, ge=1, le=200, description="Лимит записей"),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Топ покупателей."""
    users = await service.get_top_buyers_report(
        date_from=date_from,
        date_to=date_to,
        limit=limit
    )
    return TopBuyersReport(users=users)


@router.get("/admin/reports/daily", response_model=DailySalesReport)
async def get_daily_sales_report(
    date_from: Optional[datetime] = Query(None, description="Начало периода"),
    date_to: Optional[datetime] = Query(None, description="Конец периода"),
    store_id: Optional[int] = Query(None, description="Фильтр по подразделению"),
    service: Any = Depends(get_gift_shop_service),
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    )),
):
    """Данные продаж по дням для графика."""
    sales = await service.get_daily_sales(
        date_from=date_from,
        date_to=date_to,
        store_id=store_id
    )
    return DailySalesReport(sales=sales)


# ============ Helpers ============

def _get_status_display(status: str) -> str:
    """Get human-readable status."""
    displays = {
        GiftOrderStatus.CREATED: "Создан",
        GiftOrderStatus.APPROVED: "Одобрен",
        GiftOrderStatus.READY: "Готов к выдаче",
        GiftOrderStatus.DELIVERED: "Выдан",
        GiftOrderStatus.CANCELLED: "Отменён",
        GiftOrderStatus.REJECTED: "Отклонён"
    }
    return displays.get(status, status)
