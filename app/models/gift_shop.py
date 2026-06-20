"""
Gift Shop models - full-featured gift catalog, orders, and fulfillment.
"""

from datetime import datetime
from app.utils.datetime_utils import utc_now
from typing import Optional, List, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship
from enum import Enum

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.store import Store


class GiftOrderStatus(str, Enum):
    """Order status workflow."""
    CREATED = "created"           # Order placed
    APPROVED = "approved"         # Admin approved
    READY = "ready"               # Ready for pickup/delivery
    DELIVERED = "delivered"       # Delivered to user
    CANCELLED = "cancelled"       # Cancelled (points refunded)
    REJECTED = "rejected"         # Rejected by admin (points refunded)


class FulfillmentType(str, Enum):
    """How the gift is delivered."""
    PICKUP = "pickup"             # Pickup at store
    DELIVERY = "delivery"         # Delivery to address
    DIGITAL = "digital"           # Digital gift (code, voucher)


class GiftCategory(SQLModel, table=True):
    """Gift categories."""

    __tablename__ = "gift_categories"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Basic info
    name_ru: str = Field(max_length=100)
    name_tj: str = Field(max_length=100)
    description_ru: Optional[str] = Field(default=None, max_length=500)
    description_tj: Optional[str] = Field(default=None, max_length=500)

    # Hierarchy
    parent_id: Optional[int] = Field(default=None, foreign_key="gift_categories.id", index=True)

    # Display
    icon: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=500)
    color: Optional[str] = Field(default=None, max_length=20)
    sort_order: int = Field(default=0)

    # Status
    is_active: bool = Field(default=True)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    items: List["GiftItem"] = Relationship(back_populates="category")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru


class GiftItem(SQLModel, table=True):
    """Gift items in the shop."""

    __tablename__ = "gift_items"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Category
    category_id: Optional[int] = Field(default=None, foreign_key="gift_categories.id", index=True)

    # Basic info
    name_ru: str = Field(max_length=255)
    name_tj: str = Field(max_length=255)
    description_ru: Optional[str] = Field(default=None)
    description_tj: Optional[str] = Field(default=None)
    short_description_ru: Optional[str] = Field(default=None, max_length=300)
    short_description_tj: Optional[str] = Field(default=None, max_length=300)

    # SKU/Code
    sku: Optional[str] = Field(default=None, max_length=50, unique=True, index=True)

    # Media
    image_url: Optional[str] = Field(default=None, max_length=500)
    gallery_json: Optional[str] = Field(default=None, description="JSON array of image URLs")

    # Pricing
    points_price: int = Field(description="Points required to redeem")
    original_points_price: Optional[int] = Field(default=None, description="Original price for discounts")

    # Inventory
    stock_quantity: Optional[int] = Field(default=None, description="None = unlimited")
    reserved_quantity: int = Field(default=0, description="Reserved for pending orders")
    low_stock_threshold: int = Field(default=5)

    # Restrictions
    min_level: int = Field(default=1, description="Minimum user level to redeem")
    max_per_user: Optional[int] = Field(default=None, description="Max purchases per user")
    max_per_order: int = Field(default=10, description="Max quantity per order")

    # Fulfillment
    fulfillment_type: str = Field(default=FulfillmentType.PICKUP)
    pickup_locations_json: Optional[str] = Field(default=None, description="JSON array of store IDs")
    delivery_info_ru: Optional[str] = Field(default=None, max_length=500)
    delivery_info_tj: Optional[str] = Field(default=None, max_length=500)

    # Digital gift
    digital_content_json: Optional[str] = Field(default=None, description="JSON with codes or voucher info")

    # Availability
    is_active: bool = Field(default=True)
    is_featured: bool = Field(default=False)
    available_from: Optional[datetime] = Field(default=None)
    available_until: Optional[datetime] = Field(default=None)

    # Display
    sort_order: int = Field(default=0)
    tags_json: Optional[str] = Field(default=None, description="JSON array of tags")

    # Stats
    total_ordered: int = Field(default=0)
    total_delivered: int = Field(default=0)

    # Audit
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    category: Optional[GiftCategory] = Relationship(back_populates="items")
    order_items: List["GiftOrderItem"] = Relationship(back_populates="item")

    def get_name(self, lang: str = "ru") -> str:
        if lang == "tj" and self.name_tj:
            return self.name_tj
        return self.name_ru

    def get_description(self, lang: str = "ru") -> str:
        if lang == "tj" and self.description_tj:
            return self.description_tj
        return self.description_ru or ""

    @property
    def available_quantity(self) -> Optional[int]:
        if self.stock_quantity is None:
            return None
        return max(0, self.stock_quantity - self.reserved_quantity)

    @property
    def is_in_stock(self) -> bool:
        if self.stock_quantity is None:
            return True
        return self.available_quantity > 0

    @property
    def has_discount(self) -> bool:
        return self.original_points_price is not None and self.original_points_price > self.points_price


class GiftOrder(SQLModel, table=True):
    """Gift orders."""

    __tablename__ = "gift_orders"

    id: Optional[int] = Field(default=None, primary_key=True)

    # Order number (human-readable)
    order_number: str = Field(max_length=20, unique=True, index=True)

    # Customer
    user_id: int = Field(foreign_key="users.id", index=True)
    contact_name: Optional[str] = Field(default=None, max_length=255)
    contact_email: Optional[str] = Field(default=None, max_length=255)

    # Totals
    total_points: int = Field(description="Total points spent")
    total_items: int = Field(default=1)

    # Status
    status: str = Field(default=GiftOrderStatus.CREATED, index=True)
    status_history_json: Optional[str] = Field(default=None, description="JSON array of status changes")

    # Fulfillment
    fulfillment_type: str = Field(default=FulfillmentType.PICKUP)
    pickup_store_id: Optional[int] = Field(default=None, foreign_key="stores.id")
    delivery_address: Optional[str] = Field(default=None, max_length=500)
    delivery_phone: Optional[str] = Field(default=None, max_length=20)

    # Notes
    user_note: Optional[str] = Field(default=None, max_length=500)
    admin_note: Optional[str] = Field(default=None, max_length=500)

    # Processing
    processed_by: Optional[int] = Field(default=None, foreign_key="users.id")
    processed_at: Optional[datetime] = Field(default=None)

    # Delivery tracking
    delivered_by: Optional[int] = Field(default=None, foreign_key="users.id")
    delivered_at: Optional[datetime] = Field(default=None)
    delivery_proof_url: Optional[str] = Field(default=None, max_length=500)

    # Cancellation
    cancelled_by: Optional[int] = Field(default=None, foreign_key="users.id")
    cancelled_at: Optional[datetime] = Field(default=None)
    cancel_reason: Optional[str] = Field(default=None, max_length=500)
    points_refunded: bool = Field(default=False)

    # Timestamps
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)

    # Relationships
    items: List["GiftOrderItem"] = Relationship(back_populates="order")


class GiftOrderItem(SQLModel, table=True):
    """Individual items in an order."""

    __tablename__ = "gift_order_items"

    id: Optional[int] = Field(default=None, primary_key=True)

    order_id: int = Field(foreign_key="gift_orders.id", index=True)
    item_id: int = Field(foreign_key="gift_items.id", index=True)

    # Quantity and pricing
    quantity: int = Field(default=1)
    points_price: int = Field(description="Points per item at time of order")
    total_points: int = Field(description="quantity * points_price")

    # Item snapshot (in case item changes later)
    item_name_ru: str = Field(max_length=255)
    item_name_tj: str = Field(max_length=255)
    item_image_url: Optional[str] = Field(default=None, max_length=500)

    # Digital delivery
    digital_code: Optional[str] = Field(default=None, max_length=255)
    digital_delivered_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)

    # Relationships
    order: Optional[GiftOrder] = Relationship(back_populates="items")
    item: Optional[GiftItem] = Relationship(back_populates="order_items")


class GiftWishlist(SQLModel, table=True):
    """User's wishlist."""

    __tablename__ = "gift_wishlists"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    item_id: int = Field(foreign_key="gift_items.id", index=True)

    added_at: datetime = Field(default_factory=utc_now)

    # Notification when available/on sale
    notify_on_sale: bool = Field(default=False)
    notify_on_restock: bool = Field(default=False)


class GiftReview(SQLModel, table=True):
    """Reviews for gift items."""

    __tablename__ = "gift_reviews"

    id: Optional[int] = Field(default=None, primary_key=True)

    item_id: int = Field(foreign_key="gift_items.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    order_id: int = Field(foreign_key="gift_orders.id")

    # Rating
    rating: int = Field(ge=1, le=5)

    # Review text
    title: Optional[str] = Field(default=None, max_length=100)
    text: Optional[str] = Field(default=None, max_length=1000)

    # Media
    images_json: Optional[str] = Field(default=None, description="JSON array of image URLs")

    # Moderation
    is_approved: bool = Field(default=False)
    approved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    approved_at: Optional[datetime] = Field(default=None)

    # Helpfulness
    helpful_count: int = Field(default=0)

    # Status
    is_visible: bool = Field(default=True)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
