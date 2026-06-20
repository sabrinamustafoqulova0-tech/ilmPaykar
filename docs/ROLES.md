# Система ролей Paykar ILM

## Обзор

Система ролей состоит из двух типов:

1. **Системные роли (`system_role`)** — определяют права доступа к API
2. **Должностные роли (`role_id`)** — определяют позицию сотрудника (для HR и отчетов)

## Системные роли

| Код | Название | Описание |
|-----|----------|----------|
| `sys_admin` | Системный администратор | Полный доступ ко всем функциям |
| `ld_admin` | L&D администратор | Управление курсами, тестами, аналитикой |
| `hr_admin` | HR администратор | Управление пользователями, назначениями |
| `store_admin` | Администратор магазина | Управление на уровне магазина |
| `director` | Директор | Просмотр аналитики и отчетов |
| `learner` | Сотрудник | Базовые права (просмотр курсов) |
| `cashier` | Кассир | Базовые права |
| `seller` | Продавец | Базовые права |
| `senior_seller` | Старший продавец | Базовые права |

## Права доступа (Permissions)

### sys_admin
- `*` — полный доступ ко всем функциям

### ld_admin
- `courses:view`, `courses:create`, `courses:edit`, `courses:publish`
- `paths:view`, `paths:manage`
- `analytics:view`, `analytics:export`
- `news:manage`

### hr_admin
- `users:view`, `users:manage`, `users:import`
- `paths:view`, `enrollments:view`, `enrollments:assign`
- `analytics:view`, `analytics:export`

### store_admin
- `users:view`
- `enrollments:view`, `enrollments:assign`
- `analytics:view`

### director
- `analytics:view`, `analytics:export`

### learner / cashier / seller / senior_seller
- `courses:view`
- `news:view`

## Использование в коде

### Проверка роли в endpoint

```python
from app.core.security import require_roles
from app.models.role import SystemRoles

@router.post("/courses")
async def create_course(
    current_user: User = Depends(require_roles(
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN
    ))
):
    ...
```

### Проверка конкретного права

```python
from app.core.security import require_permission
from app.models.role import Permissions

@router.get("/analytics")
async def view_analytics(
    current_user: User = Depends(require_permission(Permissions.ANALYTICS_VIEW))
):
    ...
```

### Хелпер-функции

```python
from app.core.security import (
    is_admin,          # Любой админ
    is_system_admin,   # Системный админ
    is_learning_admin, # LD Admin
    is_hr_admin,       # HR Admin
    can_view_analytics # Доступ к аналитике
)

if is_admin(current_user):
    # Показать админ-панель
    ...
```

## Тестовые пользователи

После запуска `python -m scripts.init_data`:

| Телефон | Имя | Системная роль |
|---------|-----|----------------|
| 992900000001 | Администратор Системы | sys_admin |
| 992900000002 | Менеджер Обучения | ld_admin |
| 992900000003 | HR Менеджер | hr_admin |
| 992900000004 | Администратор Магазина | store_admin |
| 992900000005 | Директор Региона | director |
| 992900000006 | Иванов Иван | learner |
| 992900000007 | Петров Петр | learner |
| 992900000008 | Сидоров Сидор | learner |

## Проверка системы

```bash
# Запустить тесты системы ролей
python -m scripts.test_roles
```
