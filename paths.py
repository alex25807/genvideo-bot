"""
Пути к клиентским данным (биллинг, задачи, видео, референсы).

Явные переменные окружения всегда побеждают.
Если задан DATA_DIR или RAILWAY_VOLUME_MOUNT_PATH (Railway Volume),
незаданные пути по умолчанию живут в этом каталоге — данные переживают redeploy.

Локальный запуск и docker-compose без DATA_DIR сохраняют прежние пути
рядом с проектом / как задано в compose.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent

_DATA_DIR_ENV = "DATA_DIR"
_RAILWAY_MOUNT_ENV = "RAILWAY_VOLUME_MOUNT_PATH"


def persistent_data_dir() -> Optional[Path]:
    raw = (os.getenv(_DATA_DIR_ENV) or os.getenv(_RAILWAY_MOUNT_ENV) or "").strip()
    if not raw:
        return None
    return Path(raw)


def resolve_data_path(
    env_name: str,
    *,
    relative_name: str,
    local_default: Path,
    fallback_env_names: tuple[str, ...] = (),
) -> Path:
    for name in (env_name, *fallback_env_names):
        raw = (os.getenv(name) or "").strip()
        if raw:
            return Path(raw)
    root = persistent_data_dir()
    if root is not None:
        return root / relative_name
    return local_default


def billing_db_path() -> Path:
    return resolve_data_path(
        "BILLING_DB_PATH",
        relative_name="billing.db",
        local_default=BASE_DIR / "billing.db",
        fallback_env_names=("CREDITS_DB_PATH",),
    )


def web_tasks_db_path() -> Path:
    return resolve_data_path(
        "WEB_TASKS_DB_PATH",
        relative_name="web_tasks.db",
        local_default=BASE_DIR / "web_tasks.db",
    )


def web_output_dir() -> Path:
    return resolve_data_path(
        "WEB_OUTPUT_DIR",
        relative_name="web_videos",
        local_default=BASE_DIR / "web_videos",
    )


def telegram_input_ref_dir() -> Path:
    return resolve_data_path(
        "TELEGRAM_INPUT_REF_DIR",
        relative_name="telegram_input_refs",
        local_default=BASE_DIR / "telegram_input_refs",
    )


def telegram_jobs_db_path() -> Path:
    return resolve_data_path(
        "TELEGRAM_JOBS_DB_PATH",
        relative_name="telegram_jobs.db",
        local_default=BASE_DIR / "telegram_jobs.db",
    )


def ensure_persistent_data_dir() -> Optional[Path]:
    root = persistent_data_dir()
    if root is None:
        return None
    root.mkdir(parents=True, exist_ok=True)
    return root


def describe_data_paths() -> dict[str, str]:
    root = persistent_data_dir()
    return {
        "data_dir": str(root) if root is not None else "",
        "billing_db": str(billing_db_path()),
        "web_tasks_db": str(web_tasks_db_path()),
        "web_output_dir": str(web_output_dir()),
        "telegram_input_ref_dir": str(telegram_input_ref_dir()),
        "telegram_jobs_db": str(telegram_jobs_db_path()),
    }
