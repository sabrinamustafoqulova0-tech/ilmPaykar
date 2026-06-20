#!/usr/bin/env python3
"""
Production server runner.
"""

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8040,
        reload=False,  # Production: отключаем reload для экономии памяти
        log_level="info",
        workers=1,     # Явно указываем 1 воркер
        access_log=False,  # Отключаем access log для экономии (опционально)
        limit_concurrency=100,  # Ограничиваем кол-во одновременных подключений
        timeout_keep_alive=30,  # Таймаут keep-alive для освобождения памяти
        backlog=64,  # Уменьшаем backlog
    )
