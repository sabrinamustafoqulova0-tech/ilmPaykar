"""
Force-delete user service with recursive cleanup of dependent rows.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from asyncpg.exceptions import UndefinedTableError
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import NoReferencedColumnError, NoReferencedTableError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.schema import Column, Table
from sqlmodel import SQLModel

import app.models as models_pkg
from app.models.user import User

_MODELS_LOADED = False


def _load_all_models() -> None:
    global _MODELS_LOADED
    if _MODELS_LOADED:
        return

    for name in getattr(models_pkg, "__all__", []):
        getattr(models_pkg, name, None)

    _MODELS_LOADED = True


@dataclass(frozen=True)
class ForeignKeyRef:
    parent_table: Table
    parent_column: Column
    child_table: Table
    child_column: Column


@dataclass
class UserForceDeleteReport:
    deleted_rows: int = 0
    nullified_refs: int = 0


class UserForceDeleteError(RuntimeError):
    def __init__(self, remaining_refs: list[str]):
        super().__init__("User force delete failed")
        self.remaining_refs = remaining_refs


class UserDeletionService:
    """Recursively removes rows that depend on a user before deleting the user."""

    def __init__(self, session: AsyncSession):
        _load_all_models()
        self.session = session
        self.metadata = SQLModel.metadata
        self.missing_tables: set[str] = set()
        self.child_refs = self._build_child_refs()
        self.user_refs = self._build_direct_user_refs()

    def _is_missing_table_error(self, exc: Exception) -> bool:
        if not isinstance(exc, ProgrammingError):
            return False

        current: Exception | None = exc
        seen: set[int] = set()

        while current is not None and id(current) not in seen:
            seen.add(id(current))
            if isinstance(current, UndefinedTableError):
                return True

            message = str(current)
            if "UndefinedTableError" in message:
                return True
            if 'relation "' in message and 'does not exist' in message:
                return True

            next_exc = getattr(current, "orig", None) or getattr(current, "__cause__", None) or getattr(current, "__context__", None)
            if not isinstance(next_exc, BaseException):
                break
            current = next_exc

        return False

    async def _execute_skip_missing(self, statement, table: Table):
        if table.name in self.missing_tables:
            return None

        savepoint = await self.session.begin_nested()
        try:
            result = await self.session.execute(statement)
            await savepoint.commit()
            return result
        except Exception as exc:
            await savepoint.rollback()
            if self._is_missing_table_error(exc):
                self.missing_tables.add(table.name)
                return None
            raise

    def _build_child_refs(self) -> dict[str, list[ForeignKeyRef]]:
        refs: dict[str, list[ForeignKeyRef]] = defaultdict(list)

        for table in self.metadata.tables.values():
            for fk_constraint in table.foreign_key_constraints:
                elements = list(fk_constraint.elements)
                if len(elements) != 1:
                    continue

                element = elements[0]
                try:
                    parent_column = element.column
                except (NoReferencedTableError, NoReferencedColumnError):
                    continue

                refs[parent_column.table.name].append(
                    ForeignKeyRef(
                        parent_table=parent_column.table,
                        parent_column=parent_column,
                        child_table=table,
                        child_column=element.parent,
                    )
                )

        return refs

    def _build_direct_user_refs(self) -> list[ForeignKeyRef]:
        user_refs: list[ForeignKeyRef] = []
        table_order = {
            table.name: index
            for index, table in enumerate(self.metadata.tables.values())
        }

        for table in self.metadata.tables.values():
            if table.name == User.__table__.name:
                continue

            for fk_constraint in table.foreign_key_constraints:
                elements = list(fk_constraint.elements)
                if len(elements) != 1:
                    continue

                element = elements[0]
                try:
                    parent_column = element.column
                except (NoReferencedTableError, NoReferencedColumnError):
                    continue

                if parent_column.table.name == User.__table__.name and parent_column.name == "id":
                    user_refs.append(
                        ForeignKeyRef(
                            parent_table=parent_column.table,
                            parent_column=parent_column,
                            child_table=table,
                            child_column=element.parent,
                        )
                    )

        user_refs.sort(
            key=lambda ref: (-table_order.get(ref.child_table.name, -1), ref.child_column.name)
        )
        return user_refs

    async def _select_primary_keys(self, table: Table, predicate) -> Optional[tuple[Column, list[int]]]:
        if table.name in self.missing_tables:
            return None

        pk_columns = list(table.primary_key.columns)
        if len(pk_columns) != 1:
            return None

        pk_column = pk_columns[0]
        result = await self._execute_skip_missing(
            select(pk_column).where(predicate),
            table,
        )
        if result is None:
            return None

        ids = list(result.scalars().all())

        if not ids:
            return pk_column, []

        return pk_column, ids

    async def _delete_rows_with_descendants(self, table: Table, predicate, report: UserForceDeleteReport) -> None:
        if table.name in self.missing_tables:
            return

        pk_info = await self._select_primary_keys(table, predicate)

        if pk_info is None:
            result = await self._execute_skip_missing(delete(table).where(predicate), table)
            if result is not None:
                report.deleted_rows += max(result.rowcount or 0, 0)
            return

        pk_column, ids = pk_info
        if not ids:
            return

        for child_ref in self.child_refs.get(table.name, []):
            child_predicate = child_ref.child_column.in_(ids)
            if child_ref.child_column.nullable and not child_ref.child_column.primary_key:
                result = await self._execute_skip_missing(
                    update(child_ref.child_table)
                    .where(child_predicate)
                    .values({child_ref.child_column.name: None}),
                    child_ref.child_table,
                )
                if result is not None:
                    report.nullified_refs += max(result.rowcount or 0, 0)
            else:
                await self._delete_rows_with_descendants(child_ref.child_table, child_predicate, report)

        result = await self._execute_skip_missing(delete(table).where(pk_column.in_(ids)), table)
        if result is not None:
            report.deleted_rows += max(result.rowcount or 0, 0)

    async def get_remaining_user_refs(self, user_id: int) -> list[str]:
        remaining: list[str] = []

        for ref in self.user_refs:
            result = await self._execute_skip_missing(
                select(func.count())
                .select_from(ref.child_table)
                .where(ref.child_column == user_id),
                ref.child_table,
            )
            if result is None:
                continue

            count = result.scalar_one()
            if count:
                remaining.append(f"{ref.child_table.name}.{ref.child_column.name}: {count}")

        return remaining

    async def force_delete_user(self, user_id: int) -> UserForceDeleteReport:
        report = UserForceDeleteReport()
        savepoint = await self.session.begin_nested()

        try:
            for ref in self.user_refs:
                predicate = ref.child_column == user_id
                if ref.child_column.nullable and not ref.child_column.primary_key:
                    result = await self._execute_skip_missing(
                        update(ref.child_table)
                        .where(predicate)
                        .values({ref.child_column.name: None}),
                        ref.child_table,
                    )
                    if result is not None:
                        report.nullified_refs += max(result.rowcount or 0, 0)
                else:
                    await self._delete_rows_with_descendants(ref.child_table, predicate, report)

            result = await self.session.execute(
                delete(User.__table__).where(User.__table__.c.id == user_id)
            )
            report.deleted_rows += max(result.rowcount or 0, 0)
            await self.session.flush()
            await savepoint.commit()
            return report
        except Exception as exc:
            await savepoint.rollback()
            try:
                remaining_refs = await self.get_remaining_user_refs(user_id)
            except Exception:
                remaining_refs = []
            raise UserForceDeleteError(remaining_refs) from exc
