"""
Import Service - Excel import for employees.
"""

import io
import json
import logging
import re
from datetime import datetime
from typing import Optional, Tuple, List

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

# Lazy import pandas to save memory (only load when needed)
# import pandas as pd  # Imported inside functions

from app.models.user import User, UserStatus, LanguagePreference
from app.models.store import Store
from app.models.role import Role
from app.models.import_history import ImportHistory, ImportStatus, ImportType, ImportError
from app.models.audit_log import AuditLog, AuditActionType
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)


# Expected columns in Excel
EMPLOYEE_COLUMNS = {
    "employee_code": ["Табельный номер", "Код сотрудника", "employee_code", "code"],
    "phone": ["Телефон", "Номер телефона", "phone", "mobile"],
    "full_name": ["ФИО", "Полное имя", "full_name", "name"],
    "first_name": ["Имя", "first_name"],
    "last_name": ["Фамилия", "last_name"],
    "middle_name": ["Отчество", "middle_name"],
    "store_code": ["Код магазина", "Магазин", "store_code", "store"],
    "role_code": ["Код должности", "Должность", "role_code", "role", "position"],
    "department": ["Отдел", "Департамент", "department"],
}

REQUIRED_COLUMNS = ["phone", "full_name"]


class ImportService:
    """Service for importing data from Excel."""

    def __init__(self, session: AsyncSession):
        self.session = session

    def _normalize_phone(self, phone: str) -> str:
        """Normalize phone number to 992XXXXXXXXX format."""
        if not phone:
            return ""
        phone = str(phone)
        # Handle pandas float representation (e.g. 992901234567.0)
        if phone.endswith(".0"):
            phone = phone[:-2]
        phone = re.sub(r"[\s\-\(\)\+\.]", "", phone)
        # Remove leading zeros
        phone = phone.lstrip("0")
        # Add country code if missing
        if not phone.startswith("992"):
            if len(phone) == 9:
                phone = "992" + phone
        return phone

    def _find_column(self, df_columns: list, column_name: str) -> Optional[str]:
        """Find matching column in DataFrame."""
        possible_names = EMPLOYEE_COLUMNS.get(column_name, [column_name])
        for col in df_columns:
            col_lower = str(col).lower().strip()
            for possible in possible_names:
                if col_lower == possible.lower():
                    return col
        return None

    async def _get_store_map(self) -> dict:
        """Get store code -> id mapping."""
        result = await self.session.execute(select(Store))
        stores = result.scalars().all()
        return {s.code.lower(): s.id for s in stores}

    async def _get_role_map(self) -> dict:
        """Get role code -> id mapping."""
        result = await self.session.execute(select(Role))
        roles = result.scalars().all()
        return {r.code.lower(): r.id for r in roles}

    async def _get_existing_phones(self) -> set:
        """Get set of existing phone numbers."""
        result = await self.session.execute(select(User.phone))
        return {row[0] for row in result.all()}

    async def _get_existing_codes(self) -> set:
        """Get set of existing employee codes."""
        result = await self.session.execute(
            select(User.employee_code).where(User.employee_code.isnot(None))
        )
        return {row[0] for row in result.all()}

    async def validate_excel(
        self,
        file_content: bytes,
        file_name: str
    ) -> Tuple[bool, List[ImportError], dict]:
        """
        Validate Excel file before import.

        Returns:
            Tuple of (is_valid, errors, stats)
        """
        errors = []
        stats = {
            "total_rows": 0,
            "valid_rows": 0,
            "duplicate_phones": 0,
            "duplicate_codes": 0,
            "missing_required": 0,
        }

        try:
            import pandas as pd
            df = pd.read_excel(io.BytesIO(file_content))
        except Exception as e:
            errors.append(ImportError(
                row=0,
                message=f"Ошибка чтения файла: {str(e)}"
            ))
            return False, errors, stats

        if df.empty:
            errors.append(ImportError(row=0, message="Файл пуст"))
            return False, errors, stats

        stats["total_rows"] = len(df)

        # Find required columns
        column_map = {}
        for col_name in EMPLOYEE_COLUMNS.keys():
            found = self._find_column(df.columns.tolist(), col_name)
            if found:
                column_map[col_name] = found

        # Check required columns
        for required in REQUIRED_COLUMNS:
            if required not in column_map:
                errors.append(ImportError(
                    row=0,
                    column=required,
                    message=f"Обязательная колонка не найдена: {required}"
                ))

        if errors:
            return False, errors, stats

        # Get existing data
        existing_phones = await self._get_existing_phones()
        existing_codes = await self._get_existing_codes()
        store_map = await self._get_store_map()
        role_map = await self._get_role_map()

        # Validate each row
        seen_phones = set()
        seen_codes = set()

        for idx, row in df.iterrows():
            row_num = idx + 2  # Excel row (1-indexed + header)

            # Phone validation
            phone_col = column_map.get("phone")
            phone = self._normalize_phone(str(row.get(phone_col, "")))

            if not phone:
                errors.append(ImportError(
                    row=row_num,
                    column="phone",
                    message="Телефон обязателен"
                ))
                stats["missing_required"] += 1
                continue

            if len(phone) < 12:
                errors.append(ImportError(
                    row=row_num,
                    column="phone",
                    value=phone,
                    message="Неверный формат телефона"
                ))
                continue

            if phone in existing_phones:
                errors.append(ImportError(
                    row=row_num,
                    column="phone",
                    value=phone,
                    message="Телефон уже существует в системе",
                    severity="warning"
                ))
                stats["duplicate_phones"] += 1
                continue

            if phone in seen_phones:
                errors.append(ImportError(
                    row=row_num,
                    column="phone",
                    value=phone,
                    message="Дубликат телефона в файле",
                    severity="warning"
                ))
                stats["duplicate_phones"] += 1
                continue

            seen_phones.add(phone)

            # Full name validation
            name_col = column_map.get("full_name")
            full_name = str(row.get(name_col, "")).strip()

            if not full_name or full_name == "nan":
                errors.append(ImportError(
                    row=row_num,
                    column="full_name",
                    message="ФИО обязательно"
                ))
                stats["missing_required"] += 1
                continue

            # Employee code validation (optional but unique)
            code_col = column_map.get("employee_code")
            if code_col:
                emp_code = str(row.get(code_col, "")).strip()
                if emp_code and emp_code != "nan":
                    if emp_code in existing_codes or emp_code in seen_codes:
                        errors.append(ImportError(
                            row=row_num,
                            column="employee_code",
                            value=emp_code,
                            message="Табельный номер уже существует",
                            severity="warning"
                        ))
                        stats["duplicate_codes"] += 1
                    else:
                        seen_codes.add(emp_code)

            # Store validation
            store_col = column_map.get("store_code")
            if store_col:
                store_code = str(row.get(store_col, "")).strip().lower()
                if store_code and store_code != "nan" and store_code not in store_map:
                    errors.append(ImportError(
                        row=row_num,
                        column="store_code",
                        value=store_code,
                        message="Магазин не найден",
                        severity="warning"
                    ))

            # Role validation
            role_col = column_map.get("role_code")
            if role_col:
                role_code = str(row.get(role_col, "")).strip().lower()
                if role_code and role_code != "nan" and role_code not in role_map:
                    errors.append(ImportError(
                        row=row_num,
                        column="role_code",
                        value=role_code,
                        message="Роль не найдена",
                        severity="warning"
                    ))

            stats["valid_rows"] += 1

        # Only critical errors make validation fail
        critical_errors = [e for e in errors if e.severity == "error"]
        is_valid = len(critical_errors) == 0 and stats["valid_rows"] > 0

        return is_valid, errors, stats

    async def import_employees(
        self,
        file_content: bytes,
        file_name: str,
        user_id: int,
        skip_duplicates: bool = True
    ) -> ImportHistory:
        """
        Import employees from Excel file.

        Args:
            file_content: Excel file bytes
            file_name: Original file name
            user_id: ID of user performing import
            skip_duplicates: Skip duplicate phones/codes instead of failing

        Returns:
            ImportHistory record
        """
        # Create import history record
        import_record = ImportHistory(
            import_type=ImportType.EMPLOYEES,
            file_name=file_name,
            file_size=len(file_content),
            status=ImportStatus.PROCESSING,
            imported_by=user_id,
            started_at=utc_now()
        )
        self.session.add(import_record)
        await self.session.commit()
        await self.session.refresh(import_record)

        errors = []
        warnings = []

        try:
            import pandas as pd
            df = pd.read_excel(io.BytesIO(file_content))
            import_record.total_rows = len(df)

            # Build column map
            column_map = {}
            for col_name in EMPLOYEE_COLUMNS.keys():
                found = self._find_column(df.columns.tolist(), col_name)
                if found:
                    column_map[col_name] = found

            # Get reference data
            existing_phones = await self._get_existing_phones()
            existing_codes = await self._get_existing_codes()
            store_map = await self._get_store_map()
            role_map = await self._get_role_map()

            success_count = 0
            error_count = 0
            skip_count = 0

            for idx, row in df.iterrows():
                row_num = idx + 2
                import_record.processed_rows += 1

                try:
                    # Extract phone
                    phone_col = column_map.get("phone")
                    phone = self._normalize_phone(str(row.get(phone_col, "")))

                    if not phone or len(phone) < 12:
                        errors.append(ImportError(
                            row=row_num, column="phone",
                            message="Неверный телефон"
                        ))
                        error_count += 1
                        continue

                    # Check duplicate
                    if phone in existing_phones:
                        if skip_duplicates:
                            skip_count += 1
                            warnings.append(ImportError(
                                row=row_num, column="phone", value=phone,
                                message="Пропущен: телефон уже существует",
                                severity="warning"
                            ))
                            continue
                        else:
                            errors.append(ImportError(
                                row=row_num, column="phone", value=phone,
                                message="Телефон уже существует"
                            ))
                            error_count += 1
                            continue

                    # Extract full name
                    name_col = column_map.get("full_name")
                    full_name = str(row.get(name_col, "")).strip()
                    if not full_name or full_name == "nan":
                        errors.append(ImportError(
                            row=row_num, column="full_name",
                            message="ФИО обязательно"
                        ))
                        error_count += 1
                        continue

                    # Build user object
                    user = User(
                        phone=phone,
                        full_name=full_name,
                        status=UserStatus.ACTIVE,
                        is_active=True,
                        language_pref=LanguagePreference.RU,
                        system_role="learner"
                    )

                    # Optional fields
                    if "employee_code" in column_map:
                        code = str(row.get(column_map["employee_code"], "")).strip()
                        if code and code != "nan":
                            if code not in existing_codes:
                                user.employee_code = code
                                existing_codes.add(code)

                    if "first_name" in column_map:
                        val = str(row.get(column_map["first_name"], "")).strip()
                        if val and val != "nan":
                            user.first_name = val

                    if "last_name" in column_map:
                        val = str(row.get(column_map["last_name"], "")).strip()
                        if val and val != "nan":
                            user.last_name = val

                    if "middle_name" in column_map:
                        val = str(row.get(column_map["middle_name"], "")).strip()
                        if val and val != "nan":
                            user.middle_name = val

                    if "department" in column_map:
                        val = str(row.get(column_map["department"], "")).strip()
                        if val and val != "nan":
                            user.department = val

                    if "store_code" in column_map:
                        code = str(row.get(column_map["store_code"], "")).strip().lower()
                        if code and code != "nan" and code in store_map:
                            user.store_id = store_map[code]

                    if "role_code" in column_map:
                        code = str(row.get(column_map["role_code"], "")).strip().lower()
                        if code and code != "nan" and code in role_map:
                            user.role_id = role_map[code]

                    self.session.add(user)
                    existing_phones.add(phone)
                    success_count += 1

                except Exception as e:
                    errors.append(ImportError(
                        row=row_num,
                        message=f"Ошибка: {str(e)}"
                    ))
                    error_count += 1

            await self.session.commit()

            # Update import record
            import_record.success_count = success_count
            import_record.error_count = error_count
            import_record.skip_count = skip_count
            import_record.errors_json = json.dumps(
                [e.model_dump() for e in errors],
                ensure_ascii=False
            ) if errors else None
            import_record.warnings_json = json.dumps(
                [w.model_dump() for w in warnings],
                ensure_ascii=False
            ) if warnings else None

            if error_count == 0:
                import_record.status = ImportStatus.COMPLETED
            elif success_count > 0:
                import_record.status = ImportStatus.PARTIAL
            else:
                import_record.status = ImportStatus.FAILED

            import_record.completed_at = utc_now()

        except Exception as e:
            logger.error(f"Import failed: {e}")
            import_record.status = ImportStatus.FAILED
            import_record.errors_json = json.dumps([{
                "row": 0,
                "message": f"Критическая ошибка: {str(e)}"
            }])
            import_record.completed_at = utc_now()

        self.session.add(import_record)
        await self.session.commit()
        await self.session.refresh(import_record)

        # Audit log
        audit = AuditLog(
            action_type=AuditActionType.USER_IMPORTED,
            entity_type="import",
            entity_id=str(import_record.id),
            actor_user_id=user_id,
            payload_json=json.dumps({
                "file": file_name,
                "total": import_record.total_rows,
                "success": import_record.success_count,
                "errors": import_record.error_count,
                "skipped": import_record.skip_count
            })
        )
        self.session.add(audit)
        await self.session.commit()

        return import_record

    def generate_template(self) -> bytes:
        """Generate Excel template for employee import."""
        import pandas as pd
        data = {
            "Табельный номер": ["EMP001", "EMP002"],
            "Телефон": ["992901234567", "992907654321"],
            "ФИО": ["Иванов Иван Иванович", "Петрова Мария Сергеевна"],
            "Имя": ["Иван", "Мария"],
            "Фамилия": ["Иванов", "Петрова"],
            "Отчество": ["Иванович", "Сергеевна"],
            "Код магазина": ["PAY-001", "PAY-002"],
            "Код должности": ["seller", "cashier"],
            "Отдел": ["Продажи", "Касса"],
        }

        df = pd.DataFrame(data)
        output = io.BytesIO()
        df.to_excel(output, index=False, sheet_name="Сотрудники")
        output.seek(0)
        return output.getvalue()
