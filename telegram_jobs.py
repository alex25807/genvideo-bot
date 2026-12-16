"""
Последняя задача генерации по Telegram chat_id.

Нужна, чтобы «Повторить» заново скачивало уже готовое видео
(тот же video_id у ProxyAPI), а не запускало новую платную генерацию.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

from sqlite_util import connect_sqlite, sqlite_immediate

RECOVERABLE_STATUSES = frozenset(
    {
        "queued",
        "pending",
        "in_progress",
        "processing",
        "completed",
        "download_failed",
    }
)
TERMINAL_UNRECOVERABLE = frozenset({"failed", "sent", "canceled"})


def init_jobs(db_path: Path | str) -> None:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect_sqlite(path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS telegram_jobs (
                chat_id INTEGER PRIMARY KEY,
                video_id TEXT,
                provider TEXT,
                prompt TEXT,
                seconds INTEGER,
                model TEXT,
                size TEXT,
                status TEXT,
                charged_credits INTEGER DEFAULT 0,
                credits_refunded INTEGER DEFAULT 0,
                last_error TEXT,
                extra_json TEXT,
                updated_at REAL
            )
            """
        )


def save_job(db_path: Path | str, chat_id: int, **fields: Any) -> dict:
    current = get_job(db_path, chat_id) or {}
    current.update({k: v for k, v in fields.items() if v is not None or k in fields})
    current["chat_id"] = int(chat_id)
    current["updated_at"] = time.time()
    extra = current.get("extra") if isinstance(current.get("extra"), dict) else {}
    if "extra" in fields and isinstance(fields["extra"], dict):
        extra = fields["extra"]
    extra_json = json.dumps(extra, ensure_ascii=False) if extra else current.get("extra_json") or ""
    with sqlite_immediate(db_path) as conn:
        conn.execute(
            """
            INSERT INTO telegram_jobs (
                chat_id, video_id, provider, prompt, seconds, model, size,
                status, charged_credits, credits_refunded, last_error, extra_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                video_id=excluded.video_id,
                provider=excluded.provider,
                prompt=excluded.prompt,
                seconds=excluded.seconds,
                model=excluded.model,
                size=excluded.size,
                status=excluded.status,
                charged_credits=excluded.charged_credits,
                credits_refunded=excluded.credits_refunded,
                last_error=excluded.last_error,
                extra_json=excluded.extra_json,
                updated_at=excluded.updated_at
            """,
            (
                int(chat_id),
                current.get("video_id"),
                current.get("provider") or "veo",
                current.get("prompt") or "",
                int(current.get("seconds") or 4),
                current.get("model") or "",
                current.get("size") or "1280x720",
                current.get("status") or "queued",
                int(current.get("charged_credits") or 0),
                1 if current.get("credits_refunded") else 0,
                current.get("last_error") or "",
                extra_json,
                current["updated_at"],
            ),
        )
    return get_job(db_path, chat_id) or current


def get_job(db_path: Path | str, chat_id: int) -> Optional[dict]:
    with connect_sqlite(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM telegram_jobs WHERE chat_id = ?",
            (int(chat_id),),
        ).fetchone()
    if row is None:
        return None
    data = dict(row)
    extra_raw = data.get("extra_json") or ""
    extra: dict = {}
    if extra_raw:
        try:
            parsed = json.loads(extra_raw)
            if isinstance(parsed, dict):
                extra = parsed
        except json.JSONDecodeError:
            extra = {}
    data["extra"] = extra
    data["credits_refunded"] = bool(data.get("credits_refunded"))
    return data


def is_recoverable(record: Optional[dict]) -> bool:
    if not record:
        return False
    video_id = str(record.get("video_id") or "").strip()
    status = str(record.get("status") or "").strip().lower()
    return bool(video_id) and status in RECOVERABLE_STATUSES


def mark_refunded(db_path: Path | str, chat_id: int) -> None:
    save_job(db_path, chat_id, credits_refunded=True)
