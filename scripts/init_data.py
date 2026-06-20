#!/usr/bin/env python3
"""
Initialize database with test data.
Run: python -m scripts.init_data
"""

import asyncio
import sys
sys.path.insert(0, '.')

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.core.database import async_session_maker, engine
from app.models import Store, Role, User, SystemRoles


async def create_test_data():
    """Create test stores and users."""

    async with async_session_maker() as session:
        # Check if data exists
        result = await session.execute(select(User).limit(1))
        if result.scalar_one_or_none():
            print("Data already exists, skipping...")
            return

        # Create test stores
        stores = [
            Store(code="PAY-001", name_ru="Paykar 1", name_tj="Paykar 1", city="Душанбе", region="Душанбе"),
            Store(code="PAY-002", name_ru="Paykar 2", name_tj="Paykar 2", city="Душанбе", region="Душанбе"),
            Store(code="PAY-003", name_ru="Paykar 3", name_tj="Paykar 3", city="Душанбе", region="Душанбе"),
        ]

        for store in stores:
            session.add(store)
        await session.commit()

        print(f"Created {len(stores)} stores")

        # Create job roles (должностные роли)
        job_roles = [
            # Administrative roles
            Role(
                code="sys_admin",
                name_ru="Системный администратор",
                name_tj="Маъмури система",
                description_ru="Полный доступ к системе",
                role_type="sys_admin"
            ),
            Role(
                code="ld_admin",
                name_ru="Менеджер по обучению",
                name_tj="Мудири омӯзиш",
                description_ru="Управление курсами и обучением",
                role_type="ld_admin"
            ),
            Role(
                code="hr_admin",
                name_ru="HR менеджер",
                name_tj="Мудири HR",
                description_ru="Управление персоналом",
                role_type="hr_admin"
            ),
            Role(
                code="store_admin",
                name_ru="Администратор магазина",
                name_tj="Маъмури мағоза",
                description_ru="Администрирование на уровне магазина",
                role_type="store_admin"
            ),
            Role(
                code="director",
                name_ru="Директор",
                name_tj="Директор",
                description_ru="Региональный директор",
                role_type="director"
            ),
            # Employee roles
            Role(
                code="cashier",
                name_ru="Кассир",
                name_tj="Кассир",
                description_ru="Кассир магазина",
                role_type="employee"
            ),
            Role(
                code="seller",
                name_ru="Продавец",
                name_tj="Фурӯшанда",
                description_ru="Продавец-консультант",
                role_type="employee"
            ),
            Role(
                code="senior_seller",
                name_ru="Старший продавец",
                name_tj="Фурӯшандаи калон",
                description_ru="Старший продавец-консультант",
                role_type="employee"
            ),
            Role(
                code="learner",
                name_ru="Сотрудник",
                name_tj="Кормандон",
                description_ru="Обычный сотрудник",
                role_type="employee"
            ),
        ]

        for role in job_roles:
            # Check if role exists
            result = await session.execute(select(Role).where(Role.code == role.code))
            if not result.scalar_one_or_none():
                session.add(role)

        await session.commit()
        print(f"Created {len(job_roles)} job roles")

        # Get roles for user assignment
        result = await session.execute(select(Role).where(Role.code == "sys_admin"))
        admin_role = result.scalar_one_or_none()

        result = await session.execute(select(Role).where(Role.code == "seller"))
        seller_role = result.scalar_one_or_none()

        result = await session.execute(select(Role).where(Role.code == "cashier"))
        cashier_role = result.scalar_one_or_none()

        result = await session.execute(select(Role).where(Role.code == "senior_seller"))
        senior_seller_role = result.scalar_one_or_none()

        # Create test users with all system roles
        users = [
            # System Administrator - full access
            User(
                phone="992900000001",
                full_name="Администратор Системы",
                employee_code="ADM001",
                system_role=SystemRoles.SYS_ADMIN,
                role_id=admin_role.id if admin_role else None,
                store_id=stores[0].id,
                position="Системный администратор"
            ),
            # Learning & Development Admin
            User(
                phone="992900000002",
                full_name="Менеджер Обучения",
                employee_code="LD001",
                system_role=SystemRoles.LD_ADMIN,
                store_id=stores[0].id,
                position="Менеджер по обучению"
            ),
            # HR Admin
            User(
                phone="992900000003",
                full_name="HR Менеджер",
                employee_code="HR001",
                system_role=SystemRoles.HR_ADMIN,
                store_id=stores[0].id,
                position="HR менеджер"
            ),
            # Store Admin
            User(
                phone="992900000004",
                full_name="Администратор Магазина",
                employee_code="STR001",
                system_role=SystemRoles.STORE_ADMIN,
                store_id=stores[0].id,
                position="Администратор магазина"
            ),
            # Director
            User(
                phone="992900000005",
                full_name="Директор Региона",
                employee_code="DIR001",
                system_role=SystemRoles.DIRECTOR,
                store_id=stores[1].id,
                position="Региональный директор"
            ),
            # Regular employees (learners) with different job roles
            User(
                phone="992900000006",
                full_name="Иванов Иван",
                employee_code="EMP001",
                system_role=SystemRoles.LEARNER,
                role_id=seller_role.id if seller_role else None,
                store_id=stores[0].id,
                position="Продавец"
            ),
            User(
                phone="992900000007",
                full_name="Петров Петр",
                employee_code="EMP002",
                system_role=SystemRoles.LEARNER,
                role_id=cashier_role.id if cashier_role else None,
                store_id=stores[1].id,
                position="Кассир"
            ),
            User(
                phone="992900000008",
                full_name="Сидоров Сидор",
                employee_code="EMP003",
                system_role=SystemRoles.LEARNER,
                role_id=senior_seller_role.id if senior_seller_role else None,
                store_id=stores[2].id,
                position="Старший продавец"
            ),
        ]

        for user in users:
            session.add(user)
        await session.commit()

        print(f"Created {len(users)} users")
        print("\nTest users:")
        for user in users:
            print(f"  - {user.full_name}: {user.phone} ({user.system_role})")

        print("\nDone! You can now login with any of these phone numbers.")


async def main():
    print("Initializing test data...")
    await create_test_data()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
