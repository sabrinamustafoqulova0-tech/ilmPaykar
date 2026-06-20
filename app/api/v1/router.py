"""
API v1 router - aggregates all endpoints with lazy loading for memory optimization.
"""

from fastapi import APIRouter

api_router = APIRouter()

# Lazy loading cache - modules are loaded only when first accessed
_module_cache = {}


def _get_module(name: str):
    """Lazy load endpoint module to reduce memory usage."""
    if name not in _module_cache:
        import importlib
        _module_cache[name] = importlib.import_module(f"app.api.v1.endpoints.{name}")
    return _module_cache[name]


def _include_route(module_name: str, prefix: str, tag: str):
    """Include router with lazy loading."""
    module = _get_module(module_name)
    api_router.include_router(
        module.router,
        prefix=prefix,
        tags=[tag]
    )


# ============ CORE (always loaded) ============
_include_route("auth", "/auth", "Аутентификация")
_include_route("users", "/users", "Пользователи")
_include_route("stores", "/stores", "Подразделения")
_include_route("roles", "/roles", "Роли")
_include_route("imports", "/import", "Импорт")


# ============ CONTENT (lazy loaded) ============
_include_route("activity_types", "/activity-types", "Типы активностей")
_include_route("courses", "/courses", "Курсы")
_include_route("content", "/content-bank", "Контент-банк")
_include_route("course_builder", "/course-builder", "Конструктор курсов")
_include_route("scorm", "/scorm", "SCORM")


# File serving routes (lazy loaded)
def _include_content_files():
    """Include content file routes."""
    content = _get_module("content")
    api_router.include_router(
        content.files_router,
        prefix="/files",
        tags=["Файлы"]
    )
    api_router.include_router(
        content.scorm_files_router,
        prefix="/scorm-content",
        tags=["SCORM файлы"]
    )
    api_router.include_router(
        content.h5p_core_router,
        prefix="/h5p-core",
        tags=["H5P core"]
    )
    api_router.include_router(
        content.h5p_assets_router,
        prefix="/h5p-assets",
        tags=["H5P assets"]
    )

_include_content_files()


# ============ LEARNING (lazy loaded) ============
_include_route("learning_paths", "/paths", "Траектории обучения")
_include_route("enrollments", "/enrollments", "Назначения")
_include_route("progress", "/progress", "Прогресс")
_include_route("quizzes", "/quizzes", "Тесты")
_include_route("surveys", "/surveys", "Опросы")
_include_route("assignments", "/assignments", "Задания")
_include_route("grades", "/grades", "Оценки")


# ============ ANALYTICS (lazy loaded) ============
_include_route("analytics", "/analytics", "Аналитика")
_include_route("exports", "/exports", "Экспорт")


# ============ COMMUNITY (lazy loaded) ============
_include_route("news", "/news", "Лента новостей")
_include_route("microlearning", "/micro", "Микрообучение")
_include_route("gamification", "/gamification", "Геймификация")
_include_route("notifications", "/notifications", "Уведомления")
_include_route("messenger", "/messenger", "Мессенджер")
_include_route("social", "/social", "Социальные функции")


# ============ AI (lazy loaded) ============
_include_route("ai_assistant", "/ai", "AI Помощник")
_include_route("knowledge_base", "/kb", "База знаний")


# ============ ADVANCED (lazy loaded) ============
_include_route("dashboard", "/dashboard", "Дашборды и аналитика")
_include_route("advanced_features", "/advanced", "Расширенные функции")
_include_route("gift_shop", "/gifts", "Магазин за баллы")
_include_route("certificates", "/certificates", "Сертификаты")
_include_route("certificate_extended", "/certificates/extended", "Грамоты и бейджи")


# ============ SYSTEM (lazy loaded) ============
_include_route("ws", "/ws", "WebSocket")
_include_route("search", "/search", "Поиск")
_include_route("audit", "/audit-logs", "Аудит")
_include_route("feedback", "/feedback", "Отзывы и оценки")
_include_route("integrations", "/integrations", "Интеграции")


# ============ ADMIN (lazy loaded) ============
_include_route("enrollment_rules", "/enrollment-rules", "Правила зачисления")
_include_route("gdpr", "/gdpr", "GDPR")
_include_route("ml_analytics", "/ml", "ML-аналитика")
_include_route("offline_sync", "/sync", "Офлайн-синхронизация")
_include_route("module_comments", "/module-comments", "Комментарии к модулям")
