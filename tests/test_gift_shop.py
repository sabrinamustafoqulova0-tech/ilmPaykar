import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.gamification import UserPoints
from app.models.gift_shop import GiftItem, GiftOrder
from app.models.notifications import Notification
from app.models.user import User, UserProfile
from app.schemas.gift_shop import GiftOrderCreate
from app.services.gift_shop_service import GiftShopService


@pytest.fixture
async def gift_item(test_session: AsyncSession, admin_user: User) -> GiftItem:
    item = GiftItem(
        name_ru="Power Bank",
        name_tj="Power Bank",
        description_ru="Внешний аккумулятор",
        points_price=120,
        stock_quantity=5,
        fulfillment_type="delivery",
        created_by=admin_user.id,
    )
    test_session.add(item)
    await test_session.commit()
    await test_session.refresh(item)
    return item


@pytest.fixture
async def user_with_points(test_session: AsyncSession, test_user: User) -> User:
    points = UserPoints(
        user_id=test_user.id,
        total_earned=500,
        total_spent=0,
        current_balance=500,
        current_level=2,
    )
    test_session.add(points)
    await test_session.commit()
    return test_user


@pytest.mark.asyncio
async def test_create_order_saves_contact_fields_and_notifies_admin(
    test_session: AsyncSession,
    test_user: User,
    admin_user: User,
    user_with_points: User,
    gift_item: GiftItem,
):
    service = GiftShopService(test_session)

    success, order, _ = await service.create_order(
        test_user.id,
        GiftOrderCreate(
          items=[{"item_id": gift_item.id, "quantity": 1}],
          contact_name="Иван Петров",
          contact_email="ivan@example.com",
          delivery_phone="+992900000001",
          delivery_address="Душанбе, ул. Айни, 10",
          user_note="Позвоните перед доставкой",
        ),
    )

    assert success is True
    assert order is not None

    stored_order = (
        await test_session.execute(select(GiftOrder).where(GiftOrder.id == order.id))
    ).scalar_one()

    assert stored_order.contact_name == "Иван Петров"
    assert stored_order.contact_email == "ivan@example.com"
    assert stored_order.delivery_phone == "+992900000001"
    assert stored_order.delivery_address == "Душанбе, ул. Айни, 10"

    notifications = (
        await test_session.execute(
            select(Notification).where(
                Notification.user_id == admin_user.id,
                Notification.reference_type == "gift_order",
                Notification.reference_id == order.id,
            )
        )
    ).scalars().all()

    assert len(notifications) == 1
    assert notifications[0].title_ru == "Новый заказ в магазине подарков"
    assert "Душанбе" in notifications[0].message_ru


@pytest.mark.asyncio
async def test_create_order_uses_user_profile_defaults_when_contacts_missing(
    test_session: AsyncSession,
    test_user: User,
    user_with_points: User,
    gift_item: GiftItem,
):
    profile = UserProfile(user_id=test_user.id, email="learner@example.com")
    test_session.add(profile)
    await test_session.commit()

    service = GiftShopService(test_session)

    success, order, _ = await service.create_order(
        test_user.id,
        GiftOrderCreate(items=[{"item_id": gift_item.id, "quantity": 1}]),
    )

    assert success is True
    assert order is not None
    assert order.contact_name == test_user.full_name
    assert order.contact_email == "learner@example.com"
    assert order.delivery_phone == test_user.phone
