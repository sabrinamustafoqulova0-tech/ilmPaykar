"""
Gift Shop service - business logic for gift catalog, orders, and fulfillment.
"""

import json
import uuid
from datetime import datetime
from typing import Optional, List, Tuple
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.gift_shop import (
    GiftCategory, GiftItem, GiftOrder, GiftOrderItem,
    GiftWishlist, GiftReview, GiftOrderStatus, FulfillmentType
)
from app.models.gamification import UserPoints, PointTransaction, PointTransactionType
from app.models.notifications import NotificationChannel, NotificationPriority, NotificationType
from app.models.role import SystemRoles
from app.models.user import User, UserProfile
from app.models.store import Store
from app.schemas.gift_shop import (
    GiftCategoryCreate, GiftCategoryUpdate,
    GiftItemCreate, GiftItemUpdate,
    GiftOrderCreate, GiftOrderUpdate, GiftOrderStatusUpdate,
    GiftReviewCreate, WishlistUpdate
)
from app.services.notification_service import NotificationService
from app.utils.datetime_utils import utc_now


class GiftShopService:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ============ Categories ============

    async def create_category(self, data: GiftCategoryCreate) -> GiftCategory:
        category = GiftCategory(
            **data.model_dump(),
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.session.add(category)
        await self.session.commit()
        await self.session.refresh(category)
        return category

    async def get_category(self, category_id: int) -> Optional[GiftCategory]:
        result = await self.session.execute(
            select(GiftCategory).where(GiftCategory.id == category_id)
        )
        return result.scalar_one_or_none()

    async def get_categories(
        self,
        parent_id: Optional[int] = None,
        is_active: Optional[bool] = None
    ) -> List[GiftCategory]:
        query = select(GiftCategory)

        if parent_id is not None:
            query = query.where(GiftCategory.parent_id == parent_id)
        elif parent_id is None:
            query = query.where(GiftCategory.parent_id.is_(None))

        if is_active is not None:
            query = query.where(GiftCategory.is_active == is_active)

        query = query.order_by(GiftCategory.sort_order, GiftCategory.name_ru)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_category_tree(self) -> List[dict]:
        """Get full category tree with item counts."""
        # Get all categories
        result = await self.session.execute(
            select(GiftCategory).where(GiftCategory.is_active == True)
        )
        categories = list(result.scalars().all())

        # Get item counts
        counts_result = await self.session.execute(
            select(GiftItem.category_id, func.count(GiftItem.id))
            .where(GiftItem.is_active == True)
            .group_by(GiftItem.category_id)
        )
        counts = dict(counts_result.all())

        # Build tree
        def build_tree(parent_id: Optional[int]) -> List[dict]:
            children = []
            for cat in categories:
                if cat.parent_id == parent_id:
                    child_tree = build_tree(cat.id)
                    children.append({
                        "id": cat.id,
                        "name_ru": cat.name_ru,
                        "name_tj": cat.name_tj,
                        "description_ru": cat.description_ru,
                        "icon": cat.icon,
                        "image_url": cat.image_url,
                        "color": cat.color,
                        "sort_order": cat.sort_order,
                        "items_count": counts.get(cat.id, 0),
                        "children": child_tree
                    })
            return sorted(children, key=lambda x: (x["sort_order"], x["name_ru"]))

        return build_tree(None)

    async def update_category(
        self,
        category_id: int,
        data: GiftCategoryUpdate
    ) -> Optional[GiftCategory]:
        category = await self.get_category(category_id)
        if not category:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(category, key, value)
        category.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(category)
        return category

    async def delete_category(self, category_id: int) -> bool:
        category = await self.get_category(category_id)
        if not category:
            return False

        # Move items to parent category
        await self.session.execute(
            GiftItem.__table__.update()
            .where(GiftItem.category_id == category_id)
            .values(category_id=category.parent_id)
        )

        # Move child categories to parent
        await self.session.execute(
            GiftCategory.__table__.update()
            .where(GiftCategory.parent_id == category_id)
            .values(parent_id=category.parent_id)
        )

        await self.session.delete(category)
        await self.session.commit()
        return True

    # ============ Items ============

    async def create_item(
        self,
        data: GiftItemCreate,
        created_by: int
    ) -> GiftItem:
        item_data = data.model_dump()

        # Convert lists to JSON
        if item_data.get("gallery"):
            item_data["gallery_json"] = json.dumps(item_data.pop("gallery"))
        else:
            item_data.pop("gallery", None)

        if item_data.get("pickup_store_ids"):
            item_data["pickup_locations_json"] = json.dumps(item_data.pop("pickup_store_ids"))
        else:
            item_data.pop("pickup_store_ids", None)

        if item_data.get("tags"):
            item_data["tags_json"] = json.dumps(item_data.pop("tags"))
        else:
            item_data.pop("tags", None)

        item = GiftItem(
            **item_data,
            created_by=created_by,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.session.add(item)
        await self.session.commit()
        await self.session.refresh(item)
        return item

    async def get_item(self, item_id: int) -> Optional[GiftItem]:
        result = await self.session.execute(
            select(GiftItem)
            .options(selectinload(GiftItem.category))
            .where(GiftItem.id == item_id)
        )
        return result.scalar_one_or_none()

    async def get_items(
        self,
        user_id: Optional[int] = None,
        category_id: Optional[int] = None,
        search: Optional[str] = None,
        is_active: Optional[bool] = True,
        is_featured: Optional[bool] = None,
        in_stock_only: bool = False,
        min_price: Optional[int] = None,
        max_price: Optional[int] = None,
        tags: Optional[List[str]] = None,
        sort_by: str = "sort_order",
        limit: int = 50,
        offset: int = 0
    ) -> Tuple[List[dict], int]:
        """Get items with filtering and pagination."""
        query = select(GiftItem).options(selectinload(GiftItem.category))

        # Filters
        conditions = []
        if is_active is not None:
            conditions.append(GiftItem.is_active == is_active)

        if category_id is not None:
            conditions.append(GiftItem.category_id == category_id)

        if is_featured is not None:
            conditions.append(GiftItem.is_featured == is_featured)

        if in_stock_only:
            conditions.append(
                or_(
                    GiftItem.stock_quantity.is_(None),
                    GiftItem.stock_quantity > GiftItem.reserved_quantity
                )
            )

        if min_price is not None:
            conditions.append(GiftItem.points_price >= min_price)

        if max_price is not None:
            conditions.append(GiftItem.points_price <= max_price)

        if search:
            search_filter = or_(
                GiftItem.name_ru.ilike(f"%{search}%"),
                GiftItem.name_tj.ilike(f"%{search}%"),
                GiftItem.description_ru.ilike(f"%{search}%"),
                GiftItem.sku.ilike(f"%{search}%")
            )
            conditions.append(search_filter)

        # Availability date filter
        now = utc_now()
        conditions.append(
            or_(GiftItem.available_from.is_(None), GiftItem.available_from <= now)
        )
        conditions.append(
            or_(GiftItem.available_until.is_(None), GiftItem.available_until >= now)
        )

        if conditions:
            query = query.where(and_(*conditions))

        # Count total
        count_query = select(func.count(GiftItem.id)).where(and_(*conditions)) if conditions else select(func.count(GiftItem.id))
        total_result = await self.session.execute(count_query)
        total = total_result.scalar()

        # Sorting
        if sort_by == "price_asc":
            query = query.order_by(GiftItem.points_price.asc())
        elif sort_by == "price_desc":
            query = query.order_by(GiftItem.points_price.desc())
        elif sort_by == "popular":
            query = query.order_by(GiftItem.total_ordered.desc())
        elif sort_by == "newest":
            query = query.order_by(GiftItem.created_at.desc())
        else:
            query = query.order_by(GiftItem.sort_order, GiftItem.name_ru)

        query = query.offset(offset).limit(limit)
        result = await self.session.execute(query)
        items = list(result.scalars().all())

        # Get user info for can_order check
        user_points = None
        user_level = 1
        user_order_counts = {}
        if user_id:
            points_result = await self.session.execute(
                select(UserPoints).where(UserPoints.user_id == user_id)
            )
            user_points = points_result.scalar_one_or_none()
            if user_points:
                user_level = user_points.current_level

            # Get user's order counts per item
            order_counts = await self.session.execute(
                select(GiftOrderItem.item_id, func.sum(GiftOrderItem.quantity))
                .join(GiftOrder)
                .where(
                    GiftOrder.user_id == user_id,
                    GiftOrder.status.not_in([GiftOrderStatus.CANCELLED, GiftOrderStatus.REJECTED])
                )
                .group_by(GiftOrderItem.item_id)
            )
            user_order_counts = dict(order_counts.all())

        # Format response
        formatted_items = []
        for item in items:
            item_dict = self._format_item(item, user_points, user_level, user_order_counts.get(item.id, 0))
            formatted_items.append(item_dict)

        return formatted_items, total

    def _format_item(
        self,
        item: GiftItem,
        user_points: Optional[UserPoints],
        user_level: int,
        user_order_count: int
    ) -> dict:
        """Format item for API response."""
        gallery = json.loads(item.gallery_json) if item.gallery_json else None
        pickup_ids = json.loads(item.pickup_locations_json) if item.pickup_locations_json else None
        tags = json.loads(item.tags_json) if item.tags_json else None

        available_qty = None
        if item.stock_quantity is not None:
            available_qty = max(0, item.stock_quantity - item.reserved_quantity)

        is_in_stock = item.stock_quantity is None or available_qty > 0

        # Calculate discount percent
        discount_percent = None
        if item.original_points_price and item.original_points_price > item.points_price:
            discount_percent = int((1 - item.points_price / item.original_points_price) * 100)

        # Check if user can order
        can_order = True
        reason_cannot_order = None

        if not is_in_stock:
            can_order = False
            reason_cannot_order = "Нет в наличии"
        elif user_level < item.min_level:
            can_order = False
            reason_cannot_order = f"Требуется уровень {item.min_level}"
        elif item.max_per_user and user_order_count >= item.max_per_user:
            can_order = False
            reason_cannot_order = "Достигнут лимит покупок"
        elif user_points and user_points.current_balance < item.points_price:
            can_order = False
            reason_cannot_order = "Недостаточно баллов"

        return {
            "id": item.id,
            "category_id": item.category_id,
            "category_name": item.category.name_ru if item.category else None,
            "name_ru": item.name_ru,
            "name_tj": item.name_tj,
            "description_ru": item.description_ru,
            "description_tj": item.description_tj,
            "short_description_ru": item.short_description_ru,
            "short_description_tj": item.short_description_tj,
            "sku": item.sku,
            "image_url": item.image_url,
            "gallery": gallery,
            "points_price": item.points_price,
            "original_points_price": item.original_points_price,
            "discount_percent": discount_percent,
            "stock_quantity": item.stock_quantity,
            "available_quantity": available_qty,
            "is_in_stock": is_in_stock,
            "min_level": item.min_level,
            "max_per_user": item.max_per_user,
            "max_per_order": item.max_per_order,
            "fulfillment_type": item.fulfillment_type,
            "pickup_store_ids": pickup_ids,
            "delivery_info_ru": item.delivery_info_ru,
            "delivery_info_tj": item.delivery_info_tj,
            "is_active": item.is_active,
            "is_featured": item.is_featured,
            "available_from": item.available_from,
            "available_until": item.available_until,
            "tags": tags,
            "total_ordered": item.total_ordered,
            "total_delivered": item.total_delivered,
            "can_order": can_order,
            "reason_cannot_order": reason_cannot_order,
            "created_at": item.created_at
        }

    async def update_item(
        self,
        item_id: int,
        data: GiftItemUpdate
    ) -> Optional[GiftItem]:
        item = await self.get_item(item_id)
        if not item:
            return None

        update_data = data.model_dump(exclude_unset=True)

        # Handle JSON fields
        if "gallery" in update_data:
            update_data["gallery_json"] = json.dumps(update_data.pop("gallery")) if update_data["gallery"] else None

        if "pickup_store_ids" in update_data:
            update_data["pickup_locations_json"] = json.dumps(update_data.pop("pickup_store_ids")) if update_data["pickup_store_ids"] else None

        if "tags" in update_data:
            update_data["tags_json"] = json.dumps(update_data.pop("tags")) if update_data["tags"] else None

        for key, value in update_data.items():
            setattr(item, key, value)
        item.updated_at = utc_now()

        await self.session.commit()
        await self.session.refresh(item)
        return item

    async def delete_item(self, item_id: int) -> bool:
        item = await self.get_item(item_id)
        if not item:
            return False

        # Soft delete - just deactivate
        item.is_active = False
        item.updated_at = utc_now()
        await self.session.commit()
        return True

    async def update_stock(
        self,
        item_id: int,
        quantity_change: int,
        is_reservation: bool = False
    ) -> bool:
        """Update item stock. Use negative quantity_change for decrements."""
        item = await self.get_item(item_id)
        if not item:
            return False

        if is_reservation:
            item.reserved_quantity += quantity_change
        else:
            if item.stock_quantity is not None:
                item.stock_quantity += quantity_change

        await self.session.commit()
        return True

    # ============ Orders ============

    async def create_order(
        self,
        user_id: int,
        data: GiftOrderCreate
    ) -> Tuple[bool, Optional[GiftOrder], str]:
        """Create a new order. Returns (success, order, message)."""
        user_result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = user_result.scalar_one_or_none()
        if not user:
            return False, None, "Пользователь не найден"

        profile_result = await self.session.execute(
            select(UserProfile.email).where(UserProfile.user_id == user_id)
        )
        profile_email = profile_result.scalar_one_or_none()

        # Get user points (lock row to prevent race conditions)
        points_result = await self.session.execute(
            select(UserPoints).where(UserPoints.user_id == user_id).with_for_update()
        )
        user_points = points_result.scalar_one_or_none()

        if not user_points:
            return False, None, "Профиль баллов не найден"

        # Validate items and calculate total
        total_points = 0
        total_items = 0
        order_items = []

        for order_item in data.items:
            item = await self.get_item(order_item.item_id)
            if not item:
                return False, None, f"Товар {order_item.item_id} не найден"

            if not item.is_active:
                return False, None, f"Товар '{item.name_ru}' недоступен"

            # Check stock
            if item.stock_quantity is not None:
                available = item.stock_quantity - item.reserved_quantity
                if available < order_item.quantity:
                    return False, None, f"Недостаточно товара '{item.name_ru}' в наличии"

            # Check max per order
            if order_item.quantity > item.max_per_order:
                return False, None, f"Максимум {item.max_per_order} шт. товара '{item.name_ru}' в одном заказе"

            # Check min level
            if user_points.current_level < item.min_level:
                return False, None, f"Для товара '{item.name_ru}' требуется уровень {item.min_level}"

            # Check max per user
            if item.max_per_user:
                existing_count = await self._get_user_item_count(user_id, item.id)
                if existing_count + order_item.quantity > item.max_per_user:
                    return False, None, f"Достигнут лимит покупок товара '{item.name_ru}'"

            item_total = item.points_price * order_item.quantity
            total_points += item_total
            total_items += order_item.quantity
            order_items.append({
                "item": item,
                "quantity": order_item.quantity,
                "points_price": item.points_price,
                "total_points": item_total
            })

        # Check balance
        if user_points.current_balance < total_points:
            return False, None, "Недостаточно баллов"

        # Generate order number
        order_number = f"GS-{utc_now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        contact_name = data.contact_name.strip() if data.contact_name else user.full_name
        contact_email = str(data.contact_email).strip() if data.contact_email else (profile_email.strip() if profile_email else None)
        delivery_address = data.delivery_address.strip() if data.delivery_address else None
        delivery_phone = data.delivery_phone.strip() if data.delivery_phone else user.phone
        user_note = data.user_note.strip() if data.user_note else None

        # Create order
        order = GiftOrder(
            order_number=order_number,
            user_id=user_id,
            contact_name=contact_name,
            contact_email=contact_email,
            total_points=total_points,
            total_items=total_items,
            status=GiftOrderStatus.CREATED,
            fulfillment_type=data.fulfillment_type,
            pickup_store_id=data.pickup_store_id,
            delivery_address=delivery_address,
            delivery_phone=delivery_phone,
            user_note=user_note,
            status_history_json=json.dumps([{
                "status": GiftOrderStatus.CREATED,
                "at": utc_now().isoformat(),
                "by": user_id
            }]),
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.session.add(order)
        await self.session.flush()

        # Create order items
        for oi in order_items:
            item = oi["item"]
            order_item = GiftOrderItem(
                order_id=order.id,
                item_id=item.id,
                quantity=oi["quantity"],
                points_price=oi["points_price"],
                total_points=oi["total_points"],
                item_name_ru=item.name_ru,
                item_name_tj=item.name_tj,
                item_image_url=item.image_url,
                created_at=utc_now()
            )
            self.session.add(order_item)

            # Reserve stock
            if item.stock_quantity is not None:
                item.reserved_quantity += oi["quantity"]

            # Update stats
            item.total_ordered += oi["quantity"]

        # Deduct points
        user_points.current_balance -= total_points
        user_points.total_spent += total_points
        user_points.updated_at = utc_now()

        # Create point transaction
        transaction = PointTransaction(
            user_id=user_id,
            transaction_type=PointTransactionType.REWARD_REDEEMED,
            points=-total_points,
            balance_after=user_points.current_balance,
            reference_type="gift_order",
            reference_id=order.id,
            description_ru=f"Заказ {order_number}",
            description_tj=f"Фармоиш {order_number}",
            created_at=utc_now()
        )
        self.session.add(transaction)

        await self.session.commit()
        await self.session.refresh(order)
        try:
            await self._notify_admins_about_order(order, user)
        except Exception:
            # Notification delivery should not cancel a successfully created order.
            await self.session.rollback()

        return True, order, "Заказ успешно создан"

    async def _notify_admins_about_order(self, order: GiftOrder, customer: User) -> None:
        admin_result = await self.session.execute(
            select(User.id).where(
                User.is_active == True,
                User.system_role.in_([SystemRoles.SYS_ADMIN, SystemRoles.LD_ADMIN])
            )
        )
        admin_ids = [admin_id for admin_id in admin_result.scalars().all() if admin_id != customer.id]
        if not admin_ids:
            return

        contact_parts = []
        if order.contact_name:
            contact_parts.append(order.contact_name)
        if order.delivery_phone:
            contact_parts.append(order.delivery_phone)
        if order.contact_email:
            contact_parts.append(order.contact_email)

        message_lines = [
            f"Поступил новый заказ {order.order_number}.",
            f"Клиент: {', '.join(contact_parts) if contact_parts else customer.full_name}.",
            f"Сумма: {order.total_points} баллов.",
        ]
        if order.delivery_address:
            message_lines.append(f"Адрес: {order.delivery_address}")
        if order.user_note:
            message_lines.append(f"Комментарий: {order.user_note}")

        notification_service = NotificationService(self.session)
        for admin_id in admin_ids:
            await notification_service.create_notification(
                user_id=admin_id,
                notification_type=NotificationType.SYSTEM_ANNOUNCEMENT,
                title_ru="Новый заказ в магазине подарков",
                message_ru="\n".join(message_lines),
                icon="gift",
                action_url="/admin/gift-shop",
                action_type="navigate",
                action_data={"order_id": order.id},
                reference_type="gift_order",
                reference_id=order.id,
                priority=NotificationPriority.HIGH,
                channels=[NotificationChannel.IN_APP],
            )

    async def _get_user_item_count(self, user_id: int, item_id: int) -> int:
        """Get total quantity of item ordered by user."""
        result = await self.session.execute(
            select(func.coalesce(func.sum(GiftOrderItem.quantity), 0))
            .join(GiftOrder)
            .where(
                GiftOrder.user_id == user_id,
                GiftOrderItem.item_id == item_id,
                GiftOrder.status.not_in([GiftOrderStatus.CANCELLED, GiftOrderStatus.REJECTED])
            )
        )
        return result.scalar() or 0

    async def get_order(self, order_id: int) -> Optional[GiftOrder]:
        result = await self.session.execute(
            select(GiftOrder)
            .options(selectinload(GiftOrder.items))
            .where(GiftOrder.id == order_id)
        )
        return result.scalar_one_or_none()

    async def get_order_by_number(self, order_number: str) -> Optional[GiftOrder]:
        result = await self.session.execute(
            select(GiftOrder)
            .options(selectinload(GiftOrder.items))
            .where(GiftOrder.order_number == order_number)
        )
        return result.scalar_one_or_none()

    async def get_user_orders(
        self,
        user_id: int,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Tuple[List[GiftOrder], int]:
        query = select(GiftOrder).options(
            selectinload(GiftOrder.items)
        ).where(GiftOrder.user_id == user_id)

        if status:
            query = query.where(GiftOrder.status == status)

        # Count
        count_query = select(func.count(GiftOrder.id)).where(GiftOrder.user_id == user_id)
        if status:
            count_query = count_query.where(GiftOrder.status == status)
        total_result = await self.session.execute(count_query)
        total = total_result.scalar()

        query = query.order_by(GiftOrder.created_at.desc()).offset(offset).limit(limit)
        result = await self.session.execute(query)
        orders = list(result.scalars().all())

        return orders, total

    async def get_all_orders(
        self,
        status: Optional[str] = None,
        store_id: Optional[int] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Tuple[List[dict], int]:
        """Get all orders for admin."""
        query = select(GiftOrder).options(selectinload(GiftOrder.items))

        conditions = []
        if status:
            conditions.append(GiftOrder.status == status)
        if store_id:
            conditions.append(GiftOrder.pickup_store_id == store_id)
        if search:
            conditions.append(
                or_(
                    GiftOrder.order_number.ilike(f"%{search}%"),
                )
            )

        if conditions:
            query = query.where(and_(*conditions))

        # Count
        count_query = select(func.count(GiftOrder.id))
        if conditions:
            count_query = count_query.where(and_(*conditions))
        total_result = await self.session.execute(count_query)
        total = total_result.scalar()

        query = query.order_by(GiftOrder.created_at.desc()).offset(offset).limit(limit)
        result = await self.session.execute(query)
        orders = list(result.scalars().all())

        # Format with user names
        formatted = []
        for order in orders:
            user_result = await self.session.execute(
                select(User.full_name).where(User.id == order.user_id)
            )
            user_name = user_result.scalar_one_or_none()

            store_name = None
            if order.pickup_store_id:
                store_result = await self.session.execute(
                    select(Store.name_ru).where(Store.id == order.pickup_store_id)
                )
                store_name = store_result.scalar_one_or_none()

            formatted.append({
                "id": order.id,
                "order_number": order.order_number,
                "user_id": order.user_id,
                "user_name": user_name,
                "contact_name": order.contact_name,
                "contact_email": order.contact_email,
                "total_points": order.total_points,
                "total_items": order.total_items,
                "status": order.status,
                "fulfillment_type": order.fulfillment_type,
                "pickup_store_id": order.pickup_store_id,
                "pickup_store_name": store_name,
                "delivery_address": order.delivery_address,
                "delivery_phone": order.delivery_phone,
                "user_note": order.user_note,
                "admin_note": order.admin_note,
                "processed_by": order.processed_by,
                "processed_at": order.processed_at,
                "delivered_by": order.delivered_by,
                "delivered_at": order.delivered_at,
                "cancelled_at": order.cancelled_at,
                "cancel_reason": order.cancel_reason,
                "created_at": order.created_at,
                "updated_at": order.updated_at,
                "items": [{
                    "id": item.id,
                    "item_id": item.item_id,
                    "item_name_ru": item.item_name_ru,
                    "item_name_tj": item.item_name_tj,
                    "item_image_url": item.item_image_url,
                    "quantity": item.quantity,
                    "points_price": item.points_price,
                    "total_points": item.total_points,
                    "digital_code": item.digital_code,
                    "digital_delivered_at": item.digital_delivered_at,
                } for item in order.items],
            })

        return formatted, total

    async def update_order_status(
        self,
        order_id: int,
        data: GiftOrderStatusUpdate,
        updated_by: int
    ) -> Tuple[bool, Optional[GiftOrder], str]:
        """Update order status."""
        order = await self.get_order(order_id)
        if not order:
            return False, None, "Заказ не найден"

        old_status = order.status
        new_status = data.status

        # Validate status transition
        valid_transitions = {
            GiftOrderStatus.CREATED: [GiftOrderStatus.APPROVED, GiftOrderStatus.REJECTED, GiftOrderStatus.CANCELLED],
            GiftOrderStatus.APPROVED: [GiftOrderStatus.READY, GiftOrderStatus.CANCELLED],
            GiftOrderStatus.READY: [GiftOrderStatus.DELIVERED, GiftOrderStatus.CANCELLED],
        }

        if old_status in valid_transitions:
            if new_status not in valid_transitions[old_status]:
                return False, None, f"Недопустимый переход статуса: {old_status} -> {new_status}"
        else:
            return False, None, f"Заказ в статусе '{old_status}' нельзя изменить"

        # Update status
        order.status = new_status
        order.updated_at = utc_now()

        # Update history
        history = json.loads(order.status_history_json) if order.status_history_json else []
        history.append({
            "status": new_status,
            "at": utc_now().isoformat(),
            "by": updated_by,
            "note": data.note
        })
        order.status_history_json = json.dumps(history)

        # Handle specific status changes
        if new_status == GiftOrderStatus.APPROVED:
            order.processed_by = updated_by
            order.processed_at = utc_now()
            order.admin_note = data.note

            # Decrement stock (move from reserved to sold)
            for item in order.items:
                gift_item = await self.get_item(item.item_id)
                if gift_item and gift_item.stock_quantity is not None:
                    gift_item.reserved_quantity -= item.quantity
                    gift_item.stock_quantity -= item.quantity

        elif new_status == GiftOrderStatus.DELIVERED:
            order.delivered_by = updated_by
            order.delivered_at = utc_now()

            # Update delivered count
            for item in order.items:
                gift_item = await self.get_item(item.item_id)
                if gift_item:
                    gift_item.total_delivered += item.quantity

        elif new_status in [GiftOrderStatus.CANCELLED, GiftOrderStatus.REJECTED]:
            order.cancelled_by = updated_by
            order.cancelled_at = utc_now()
            order.cancel_reason = data.note

            # Refund points
            if not order.points_refunded:
                user_points_result = await self.session.execute(
                    select(UserPoints).where(UserPoints.user_id == order.user_id)
                )
                user_points = user_points_result.scalar_one_or_none()

                if user_points:
                    user_points.current_balance += order.total_points
                    user_points.total_spent -= order.total_points
                    user_points.updated_at = utc_now()

                    # Create refund transaction
                    transaction = PointTransaction(
                        user_id=order.user_id,
                        transaction_type=PointTransactionType.ADMIN_ADJUSTMENT,
                        points=order.total_points,
                        balance_after=user_points.current_balance,
                        reference_type="gift_order_refund",
                        reference_id=order.id,
                        description_ru=f"Возврат баллов за заказ {order.order_number}",
                        description_tj=f"Баргардонидани холҳо барои фармоиш {order.order_number}",
                        created_by=updated_by,
                        created_at=utc_now()
                    )
                    self.session.add(transaction)
                    order.points_refunded = True

            # Release reserved stock
            for item in order.items:
                gift_item = await self.get_item(item.item_id)
                if gift_item and gift_item.stock_quantity is not None:
                    gift_item.reserved_quantity -= item.quantity
                    gift_item.total_ordered -= item.quantity

        await self.session.commit()
        await self.session.refresh(order)

        return True, order, "Статус обновлён"

    # ============ Wishlist ============

    async def add_to_wishlist(self, user_id: int, item_id: int) -> bool:
        # Check if already in wishlist
        result = await self.session.execute(
            select(GiftWishlist).where(
                GiftWishlist.user_id == user_id,
                GiftWishlist.item_id == item_id
            )
        )
        existing = result.scalar_one_or_none()
        if existing:
            return True

        wishlist = GiftWishlist(
            user_id=user_id,
            item_id=item_id,
            added_at=utc_now()
        )
        self.session.add(wishlist)
        await self.session.commit()
        return True

    async def remove_from_wishlist(self, user_id: int, item_id: int) -> bool:
        result = await self.session.execute(
            select(GiftWishlist).where(
                GiftWishlist.user_id == user_id,
                GiftWishlist.item_id == item_id
            )
        )
        wishlist = result.scalar_one_or_none()
        if not wishlist:
            return False

        await self.session.delete(wishlist)
        await self.session.commit()
        return True

    async def get_wishlist(
        self,
        user_id: int,
        limit: int = 50,
        offset: int = 0
    ) -> List[dict]:
        result = await self.session.execute(
            select(GiftWishlist)
            .where(GiftWishlist.user_id == user_id)
            .order_by(GiftWishlist.added_at.desc())
            .offset(offset)
            .limit(limit)
        )
        wishlists = list(result.scalars().all())

        items = []
        for wl in wishlists:
            item = await self.get_item(wl.item_id)
            if item:
                items.append({
                    "id": wl.id,
                    "item_id": wl.item_id,
                    "item": self._format_item(item, None, 1, 0),
                    "added_at": wl.added_at,
                    "notify_on_sale": wl.notify_on_sale,
                    "notify_on_restock": wl.notify_on_restock
                })

        return items

    # ============ Reviews ============

    async def create_review(
        self,
        user_id: int,
        data: GiftReviewCreate
    ) -> Tuple[bool, Optional[GiftReview], str]:
        # Check if user ordered this item
        order_check = await self.session.execute(
            select(GiftOrder).join(GiftOrderItem).where(
                GiftOrder.user_id == user_id,
                GiftOrder.id == data.order_id,
                GiftOrderItem.item_id == data.item_id,
                GiftOrder.status == GiftOrderStatus.DELIVERED
            )
        )
        order = order_check.scalar_one_or_none()
        if not order:
            return False, None, "Можно оставить отзыв только на полученный товар"

        # Check if already reviewed
        existing = await self.session.execute(
            select(GiftReview).where(
                GiftReview.user_id == user_id,
                GiftReview.item_id == data.item_id,
                GiftReview.order_id == data.order_id
            )
        )
        if existing.scalar_one_or_none():
            return False, None, "Отзыв уже оставлен"

        review = GiftReview(
            item_id=data.item_id,
            user_id=user_id,
            order_id=data.order_id,
            rating=data.rating,
            title=data.title,
            text=data.text,
            images_json=json.dumps(data.images) if data.images else None,
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.session.add(review)
        await self.session.commit()
        await self.session.refresh(review)

        return True, review, "Отзыв отправлен на модерацию"

    async def get_item_reviews(
        self,
        item_id: int,
        approved_only: bool = True,
        limit: int = 50,
        offset: int = 0
    ) -> List[dict]:
        query = select(GiftReview).where(GiftReview.item_id == item_id)

        if approved_only:
            query = query.where(GiftReview.is_approved == True, GiftReview.is_visible == True)

        query = query.order_by(GiftReview.created_at.desc()).offset(offset).limit(limit)
        result = await self.session.execute(query)
        reviews = list(result.scalars().all())

        formatted = []
        for review in reviews:
            user_result = await self.session.execute(
                select(User.full_name).where(User.id == review.user_id)
            )
            user_name = user_result.scalar_one_or_none()

            formatted.append({
                "id": review.id,
                "item_id": review.item_id,
                "user_id": review.user_id,
                "user_name": user_name,
                "order_id": review.order_id,
                "rating": review.rating,
                "title": review.title,
                "text": review.text,
                "images": json.loads(review.images_json) if review.images_json else None,
                "helpful_count": review.helpful_count,
                "is_approved": review.is_approved,
                "created_at": review.created_at
            })

        return formatted

    # ============ Stats ============

    async def get_stats(self) -> dict:
        """Get gift shop statistics."""
        # Items stats
        total_items = await self.session.execute(select(func.count(GiftItem.id)))
        active_items = await self.session.execute(
            select(func.count(GiftItem.id)).where(GiftItem.is_active == True)
        )
        featured_items = await self.session.execute(
            select(func.count(GiftItem.id)).where(GiftItem.is_featured == True, GiftItem.is_active == True)
        )

        # Low stock
        low_stock = await self.session.execute(
            select(func.count(GiftItem.id)).where(
                GiftItem.is_active == True,
                GiftItem.stock_quantity.is_not(None),
                GiftItem.stock_quantity - GiftItem.reserved_quantity <= GiftItem.low_stock_threshold,
                GiftItem.stock_quantity - GiftItem.reserved_quantity > 0
            )
        )

        # Out of stock
        out_of_stock = await self.session.execute(
            select(func.count(GiftItem.id)).where(
                GiftItem.is_active == True,
                GiftItem.stock_quantity.is_not(None),
                GiftItem.stock_quantity <= GiftItem.reserved_quantity
            )
        )

        # Orders stats
        total_orders = await self.session.execute(select(func.count(GiftOrder.id)))
        pending_orders = await self.session.execute(
            select(func.count(GiftOrder.id)).where(
                GiftOrder.status.in_([GiftOrderStatus.CREATED, GiftOrderStatus.APPROVED, GiftOrderStatus.READY])
            )
        )
        delivered_orders = await self.session.execute(
            select(func.count(GiftOrder.id)).where(GiftOrder.status == GiftOrderStatus.DELIVERED)
        )
        total_points = await self.session.execute(
            select(func.coalesce(func.sum(GiftOrder.total_points), 0)).where(
                GiftOrder.status == GiftOrderStatus.DELIVERED
            )
        )

        # Orders by status
        status_counts = await self.session.execute(
            select(GiftOrder.status, func.count(GiftOrder.id))
            .group_by(GiftOrder.status)
        )
        orders_by_status = dict(status_counts.all())

        # Top items
        top_items_result = await self.session.execute(
            select(GiftItem.id, GiftItem.name_ru, GiftItem.total_delivered)
            .where(GiftItem.is_active == True)
            .order_by(GiftItem.total_delivered.desc())
            .limit(10)
        )
        top_items = [{"id": r[0], "name": r[1], "delivered": r[2]} for r in top_items_result.all()]

        return {
            "total_items": total_items.scalar(),
            "active_items": active_items.scalar(),
            "featured_items": featured_items.scalar(),
            "low_stock_items": low_stock.scalar(),
            "out_of_stock_items": out_of_stock.scalar(),
            "total_orders": total_orders.scalar(),
            "pending_orders": pending_orders.scalar(),
            "delivered_orders": delivered_orders.scalar(),
            "total_points_spent": total_points.scalar(),
            "top_items": top_items,
            "orders_by_status": orders_by_status
        }

    async def get_user_stats(self, user_id: int) -> dict:
        """Get user's gift shop statistics."""
        total_orders = await self.session.execute(
            select(func.count(GiftOrder.id)).where(GiftOrder.user_id == user_id)
        )
        total_points = await self.session.execute(
            select(func.coalesce(func.sum(GiftOrder.total_points), 0)).where(
                GiftOrder.user_id == user_id,
                GiftOrder.status == GiftOrderStatus.DELIVERED
            )
        )
        pending = await self.session.execute(
            select(func.count(GiftOrder.id)).where(
                GiftOrder.user_id == user_id,
                GiftOrder.status.in_([GiftOrderStatus.CREATED, GiftOrderStatus.APPROVED, GiftOrderStatus.READY])
            )
        )
        delivered = await self.session.execute(
            select(func.count(GiftOrder.id)).where(
                GiftOrder.user_id == user_id,
                GiftOrder.status == GiftOrderStatus.DELIVERED
            )
        )
        wishlist_count = await self.session.execute(
            select(func.count(GiftWishlist.id)).where(GiftWishlist.user_id == user_id)
        )
        reviews_count = await self.session.execute(
            select(func.count(GiftReview.id)).where(GiftReview.user_id == user_id)
        )

        return {
            "total_orders": total_orders.scalar(),
            "total_points_spent": total_points.scalar(),
            "pending_orders": pending.scalar(),
            "delivered_orders": delivered.scalar(),
            "wishlist_count": wishlist_count.scalar(),
            "reviews_count": reviews_count.scalar()
        }

    # ============ Admin Reports ============

    async def get_sales_report(
        self,
        date_from: Optional[datetime],
        date_to: Optional[datetime],
        store_id: Optional[int] = None
    ) -> dict:
        """Общий отчет по продажам за период."""
        conditions = []

        if date_from:
            conditions.append(GiftOrder.created_at >= date_from)
        if date_to:
            conditions.append(GiftOrder.created_at <= date_to)
        if store_id:
            conditions.append(GiftOrder.pickup_store_id == store_id)

        # Total orders
        orders_query = select(func.count(GiftOrder.id))
        if conditions:
            orders_query = orders_query.where(and_(*conditions))
        total_orders_result = await self.session.execute(orders_query)
        total_orders = total_orders_result.scalar() or 0

        # Total items sold
        items_query = select(func.coalesce(func.sum(GiftOrderItem.quantity), 0)).join(GiftOrder)
        if conditions:
            items_query = items_query.where(and_(*conditions))
        total_items_result = await self.session.execute(items_query)
        total_items_sold = total_items_result.scalar() or 0

        # Total points spent (only for non-cancelled/rejected orders)
        points_conditions = conditions.copy()
        points_conditions.append(
            GiftOrder.status.not_in([GiftOrderStatus.CANCELLED, GiftOrderStatus.REJECTED])
        )
        points_query = select(func.coalesce(func.sum(GiftOrder.total_points), 0))
        if points_conditions:
            points_query = points_query.where(and_(*points_conditions))
        total_points_result = await self.session.execute(points_query)
        total_points_spent = total_points_result.scalar() or 0

        # Orders by status
        status_query = select(GiftOrder.status, func.count(GiftOrder.id)).group_by(GiftOrder.status)
        if conditions:
            status_query = status_query.where(and_(*conditions))
        status_result = await self.session.execute(status_query)
        orders_by_status = dict(status_result.all())

        # Orders by day
        orders_by_day = await self.get_daily_sales(date_from, date_to, store_id)

        return {
            "period": {
                "date_from": date_from.isoformat() if date_from else None,
                "date_to": date_to.isoformat() if date_to else None
            },
            "total_orders": total_orders,
            "total_items_sold": total_items_sold,
            "total_points_spent": total_points_spent,
            "orders_by_status": orders_by_status,
            "orders_by_day": orders_by_day
        }

    async def get_top_items_report(
        self,
        date_from: Optional[datetime],
        date_to: Optional[datetime],
        limit: int = 20
    ) -> List[dict]:
        """Топ продаваемых товаров."""
        conditions = []

        if date_from:
            conditions.append(GiftOrder.created_at >= date_from)
        if date_to:
            conditions.append(GiftOrder.created_at <= date_to)

        # Exclude cancelled/rejected orders
        conditions.append(
            GiftOrder.status.not_in([GiftOrderStatus.CANCELLED, GiftOrderStatus.REJECTED])
        )

        query = (
            select(
                GiftOrderItem.item_id,
                GiftOrderItem.item_name_ru,
                func.count(GiftOrderItem.id).label("orders_count"),
                func.sum(GiftOrderItem.quantity).label("quantity_sold"),
                func.sum(GiftOrderItem.total_points).label("points_total")
            )
            .join(GiftOrder)
            .where(and_(*conditions))
            .group_by(GiftOrderItem.item_id, GiftOrderItem.item_name_ru)
            .order_by(func.sum(GiftOrderItem.quantity).desc())
            .limit(limit)
        )

        result = await self.session.execute(query)
        items = []
        for row in result.all():
            items.append({
                "id": row.item_id,
                "name": row.item_name_ru,
                "orders_count": row.orders_count,
                "quantity_sold": row.quantity_sold or 0,
                "points_total": row.points_total or 0
            })

        return items

    async def get_stores_sales_report(
        self,
        date_from: Optional[datetime],
        date_to: Optional[datetime]
    ) -> List[dict]:
        """Продажи по подразделениям."""
        conditions = []

        if date_from:
            conditions.append(GiftOrder.created_at >= date_from)
        if date_to:
            conditions.append(GiftOrder.created_at <= date_to)

        # Exclude cancelled/rejected orders
        conditions.append(
            GiftOrder.status.not_in([GiftOrderStatus.CANCELLED, GiftOrderStatus.REJECTED])
        )

        # Only orders with pickup_store_id
        conditions.append(GiftOrder.pickup_store_id.is_not(None))

        query = (
            select(
                GiftOrder.pickup_store_id,
                func.count(GiftOrder.id).label("orders_count"),
                func.sum(GiftOrder.total_items).label("items_count"),
                func.sum(GiftOrder.total_points).label("points_total")
            )
            .where(and_(*conditions))
            .group_by(GiftOrder.pickup_store_id)
            .order_by(func.sum(GiftOrder.total_points).desc())
        )

        result = await self.session.execute(query)
        stores = []

        for row in result.all():
            # Get store name
            store_result = await self.session.execute(
                select(Store.name_ru).where(Store.id == row.pickup_store_id)
            )
            store_name = store_result.scalar_one_or_none()

            stores.append({
                "store_id": row.pickup_store_id,
                "store_name": store_name or f"Магазин #{row.pickup_store_id}",
                "orders": row.orders_count,
                "items": row.items_count or 0,
                "points": row.points_total or 0
            })

        return stores

    async def get_top_buyers_report(
        self,
        date_from: Optional[datetime],
        date_to: Optional[datetime],
        limit: int = 50
    ) -> List[dict]:
        """Топ покупателей."""
        conditions = []

        if date_from:
            conditions.append(GiftOrder.created_at >= date_from)
        if date_to:
            conditions.append(GiftOrder.created_at <= date_to)

        # Exclude cancelled/rejected orders
        conditions.append(
            GiftOrder.status.not_in([GiftOrderStatus.CANCELLED, GiftOrderStatus.REJECTED])
        )

        query = (
            select(
                GiftOrder.user_id,
                func.count(GiftOrder.id).label("orders_count"),
                func.sum(GiftOrder.total_items).label("items_count"),
                func.sum(GiftOrder.total_points).label("points_total")
            )
            .where(and_(*conditions))
            .group_by(GiftOrder.user_id)
            .order_by(func.sum(GiftOrder.total_points).desc())
            .limit(limit)
        )

        result = await self.session.execute(query)
        users = []

        for row in result.all():
            # Get user info
            user_result = await self.session.execute(
                select(User.full_name, User.store_id).where(User.id == row.user_id)
            )
            user_data = user_result.one_or_none()

            store_name = None
            if user_data and user_data.store_id:
                store_result = await self.session.execute(
                    select(Store.name_ru).where(Store.id == user_data.store_id)
                )
                store_name = store_result.scalar_one_or_none()

            users.append({
                "user_id": row.user_id,
                "name": user_data.full_name if user_data else f"Пользователь #{row.user_id}",
                "store": store_name,
                "orders": row.orders_count,
                "items": row.items_count or 0,
                "points": row.points_total or 0
            })

        return users

    async def get_daily_sales(
        self,
        date_from: Optional[datetime],
        date_to: Optional[datetime],
        store_id: Optional[int] = None
    ) -> List[dict]:
        """Продажи по дням для графика."""
        conditions = []

        if date_from:
            conditions.append(GiftOrder.created_at >= date_from)
        if date_to:
            conditions.append(GiftOrder.created_at <= date_to)
        if store_id:
            conditions.append(GiftOrder.pickup_store_id == store_id)

        # Exclude cancelled/rejected orders
        conditions.append(
            GiftOrder.status.not_in([GiftOrderStatus.CANCELLED, GiftOrderStatus.REJECTED])
        )

        query = (
            select(
                func.date(GiftOrder.created_at).label("date"),
                func.count(GiftOrder.id).label("orders"),
                func.sum(GiftOrder.total_items).label("items_sold"),
                func.sum(GiftOrder.total_points).label("points")
            )
            .where(and_(*conditions))
            .group_by(func.date(GiftOrder.created_at))
            .order_by(func.date(GiftOrder.created_at))
        )

        result = await self.session.execute(query)
        sales = []

        for row in result.all():
            sales.append({
                "date": row.date.isoformat() if row.date else None,
                "orders": row.orders,
                "items_sold": row.items_sold or 0,
                "points": row.points or 0
            })

        return sales
