"""
Gift Shop schemas - Pydantic models for API requests/responses.
"""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict, EmailStr


# ============ Category Schemas ============

class GiftCategoryBase(BaseModel):
    name_ru: str = Field(..., min_length=1, max_length=100)
    name_tj: str = Field(..., min_length=1, max_length=100)
    description_ru: Optional[str] = Field(None, max_length=500)
    description_tj: Optional[str] = Field(None, max_length=500)
    parent_id: Optional[int] = None
    icon: Optional[str] = Field(None, max_length=50)
    image_url: Optional[str] = Field(None, max_length=500)
    color: Optional[str] = Field(None, max_length=20)
    sort_order: int = 0
    is_active: bool = True


class GiftCategoryCreate(GiftCategoryBase):
    pass


class GiftCategoryUpdate(BaseModel):
    name_ru: Optional[str] = Field(None, min_length=1, max_length=100)
    name_tj: Optional[str] = Field(None, min_length=1, max_length=100)
    description_ru: Optional[str] = Field(None, max_length=500)
    description_tj: Optional[str] = Field(None, max_length=500)
    parent_id: Optional[int] = None
    icon: Optional[str] = Field(None, max_length=50)
    image_url: Optional[str] = Field(None, max_length=500)
    color: Optional[str] = Field(None, max_length=20)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class GiftCategoryRead(GiftCategoryBase):
    id: int
    created_at: datetime
    updated_at: datetime
    items_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class GiftCategoryTree(GiftCategoryRead):
    children: List["GiftCategoryTree"] = []


# ============ Item Schemas ============

class GiftItemBase(BaseModel):
    category_id: Optional[int] = None
    name_ru: str = Field(..., min_length=1, max_length=255)
    name_tj: str = Field(..., min_length=1, max_length=255)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    short_description_ru: Optional[str] = Field(None, max_length=300)
    short_description_tj: Optional[str] = Field(None, max_length=300)
    sku: Optional[str] = Field(None, max_length=50)
    image_url: Optional[str] = Field(None, max_length=500)
    gallery: Optional[List[str]] = None
    points_price: int = Field(..., gt=0)
    original_points_price: Optional[int] = Field(None, gt=0)
    stock_quantity: Optional[int] = Field(None, ge=0)
    low_stock_threshold: int = 5
    min_level: int = 1
    max_per_user: Optional[int] = Field(None, gt=0)
    max_per_order: int = 10
    fulfillment_type: str = "pickup"
    pickup_store_ids: Optional[List[int]] = None
    delivery_info_ru: Optional[str] = Field(None, max_length=500)
    delivery_info_tj: Optional[str] = Field(None, max_length=500)
    is_active: bool = True
    is_featured: bool = False
    available_from: Optional[datetime] = None
    available_until: Optional[datetime] = None
    sort_order: int = 0
    tags: Optional[List[str]] = None


class GiftItemCreate(GiftItemBase):
    pass


class GiftItemUpdate(BaseModel):
    category_id: Optional[int] = None
    name_ru: Optional[str] = Field(None, min_length=1, max_length=255)
    name_tj: Optional[str] = Field(None, min_length=1, max_length=255)
    description_ru: Optional[str] = None
    description_tj: Optional[str] = None
    short_description_ru: Optional[str] = Field(None, max_length=300)
    short_description_tj: Optional[str] = Field(None, max_length=300)
    sku: Optional[str] = Field(None, max_length=50)
    image_url: Optional[str] = Field(None, max_length=500)
    gallery: Optional[List[str]] = None
    points_price: Optional[int] = Field(None, gt=0)
    original_points_price: Optional[int] = None
    stock_quantity: Optional[int] = None
    low_stock_threshold: Optional[int] = None
    min_level: Optional[int] = None
    max_per_user: Optional[int] = None
    max_per_order: Optional[int] = None
    fulfillment_type: Optional[str] = None
    pickup_store_ids: Optional[List[int]] = None
    delivery_info_ru: Optional[str] = None
    delivery_info_tj: Optional[str] = None
    is_active: Optional[bool] = None
    is_featured: Optional[bool] = None
    available_from: Optional[datetime] = None
    available_until: Optional[datetime] = None
    sort_order: Optional[int] = None
    tags: Optional[List[str]] = None


class GiftItemRead(BaseModel):
    id: int
    category_id: Optional[int]
    category_name: Optional[str] = None
    name_ru: str
    name_tj: str
    description_ru: Optional[str]
    description_tj: Optional[str]
    short_description_ru: Optional[str]
    short_description_tj: Optional[str]
    sku: Optional[str]
    image_url: Optional[str]
    gallery: Optional[List[str]]
    points_price: int
    original_points_price: Optional[int]
    discount_percent: Optional[int] = None
    stock_quantity: Optional[int]
    available_quantity: Optional[int]
    is_in_stock: bool
    min_level: int
    max_per_user: Optional[int]
    max_per_order: int
    fulfillment_type: str
    pickup_store_ids: Optional[List[int]]
    delivery_info_ru: Optional[str]
    delivery_info_tj: Optional[str]
    is_active: bool
    is_featured: bool
    available_from: Optional[datetime]
    available_until: Optional[datetime]
    tags: Optional[List[str]]
    total_ordered: int
    total_delivered: int
    can_order: bool = True
    reason_cannot_order: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class GiftItemListRead(BaseModel):
    """Compact version for list views."""
    id: int
    category_id: Optional[int]
    name_ru: str
    name_tj: str
    short_description_ru: Optional[str]
    image_url: Optional[str]
    points_price: int
    original_points_price: Optional[int]
    is_in_stock: bool
    is_featured: bool
    min_level: int
    tags: Optional[List[str]]

    model_config = ConfigDict(from_attributes=True)


# ============ Order Schemas ============

class OrderItemCreate(BaseModel):
    item_id: int
    quantity: int = Field(1, ge=1, le=100)


class GiftOrderCreate(BaseModel):
    items: List[OrderItemCreate] = Field(..., min_length=1)
    fulfillment_type: str = "pickup"
    pickup_store_id: Optional[int] = None
    contact_name: Optional[str] = Field(None, min_length=1, max_length=255)
    contact_email: Optional[EmailStr] = None
    delivery_address: Optional[str] = Field(None, max_length=500)
    delivery_phone: Optional[str] = Field(None, max_length=20)
    user_note: Optional[str] = Field(None, max_length=500)


class GiftOrderItemRead(BaseModel):
    id: int
    item_id: int
    item_name_ru: str
    item_name_tj: str
    item_image_url: Optional[str]
    quantity: int
    points_price: int
    total_points: int
    digital_code: Optional[str] = None
    digital_delivered_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class GiftOrderRead(BaseModel):
    id: int
    order_number: str
    user_id: int
    user_name: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[EmailStr] = None
    total_points: int
    total_items: int
    status: str
    status_display: str = ""
    fulfillment_type: str
    pickup_store_id: Optional[int]
    pickup_store_name: Optional[str] = None
    delivery_address: Optional[str]
    delivery_phone: Optional[str]
    user_note: Optional[str]
    admin_note: Optional[str]
    processed_by: Optional[int]
    processed_at: Optional[datetime]
    delivered_by: Optional[int]
    delivered_at: Optional[datetime]
    cancelled_at: Optional[datetime]
    cancel_reason: Optional[str]
    created_at: datetime
    updated_at: datetime
    items: List[GiftOrderItemRead] = []

    model_config = ConfigDict(from_attributes=True)


class GiftOrderUpdate(BaseModel):
    """Admin update for order."""
    status: Optional[str] = None
    admin_note: Optional[str] = Field(None, max_length=500)
    cancel_reason: Optional[str] = Field(None, max_length=500)


class GiftOrderStatusUpdate(BaseModel):
    status: str
    note: Optional[str] = Field(None, max_length=500)


# ============ Wishlist Schemas ============

class WishlistItemRead(BaseModel):
    id: int
    item_id: int
    item: GiftItemListRead
    added_at: datetime
    notify_on_sale: bool
    notify_on_restock: bool

    model_config = ConfigDict(from_attributes=True)


class WishlistUpdate(BaseModel):
    notify_on_sale: Optional[bool] = None
    notify_on_restock: Optional[bool] = None


# ============ Review Schemas ============

class GiftReviewCreate(BaseModel):
    item_id: int
    order_id: int
    rating: int = Field(..., ge=1, le=5)
    title: Optional[str] = Field(None, max_length=100)
    text: Optional[str] = Field(None, max_length=1000)
    images: Optional[List[str]] = None


class GiftReviewRead(BaseModel):
    id: int
    item_id: int
    user_id: int
    user_name: Optional[str] = None
    order_id: int
    rating: int
    title: Optional[str]
    text: Optional[str]
    images: Optional[List[str]]
    helpful_count: int
    is_approved: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ============ Stats Schemas ============

class GiftShopStats(BaseModel):
    total_items: int
    active_items: int
    featured_items: int
    low_stock_items: int
    out_of_stock_items: int
    total_orders: int
    pending_orders: int
    delivered_orders: int
    total_points_spent: int
    top_items: List[dict]
    orders_by_status: dict


class UserGiftShopStats(BaseModel):
    total_orders: int
    total_points_spent: int
    pending_orders: int
    delivered_orders: int
    wishlist_count: int
    reviews_count: int


# ============ Report Schemas ============

class SalesReportRequest(BaseModel):
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    store_id: Optional[int] = None  # фильтр по подразделению


class SalesReportResponse(BaseModel):
    period: dict  # date_from, date_to
    total_orders: int
    total_items_sold: int
    total_points_spent: int
    orders_by_status: dict
    orders_by_day: List[dict]  # [{date, orders, points}]


class TopItemsReport(BaseModel):
    items: List[dict]  # id, name, orders_count, points_total


class StoresSalesReport(BaseModel):
    stores: List[dict]  # store_id, store_name, orders, points


class TopBuyersReport(BaseModel):
    users: List[dict]  # user_id, name, store, orders, points


class DailySalesReport(BaseModel):
    sales: List[dict]  # date, orders, items_sold, points


# Self-referencing model needs update_forward_refs
GiftCategoryTree.model_rebuild()
