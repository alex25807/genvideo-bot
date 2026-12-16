"""
Подключение к SQLite, безопасное для нескольких процессов
(gunicorn workers + telegram bot), пишущих в один файл.

WAL позволяет читать параллельно с одним писателем; busy_timeout
ждёт снятия блокировки вместо мгновенного «database is locked».
Потоковый Lock в billing.py сериализует только внутри процесса.

Для read-modify-write (кредиты, trial, payments) нужна транзакция
BEGIN IMMEDIATE: иначе два процесса читают один баланс и оба пишут.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DEFAULT_TIMEOUT_SEC = float(os.getenv("SQLITE_TIMEOUT_SEC", "30"))


def _busy_timeout_ms(timeout_sec: float) -> int:
    override = (os.getenv("SQLITE_BUSY_TIMEOUT_MS") or "").strip()
    if override:
        return max(int(override), 0)
    return max(int(timeout_sec * 1000), 0)


def connect_sqlite(
    db_path: Path | str,
    timeout_sec: float | None = None,
) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    timeout = DEFAULT_TIMEOUT_SEC if timeout_sec is None else float(timeout_sec)
    # isolation_level=None: autocommit, чтобы PRAGMA и явный BEGIN IMMEDIATE
    # не попадали во вложенную DEFERRED-транзакцию Python sqlite3.
    conn = sqlite3.connect(str(path), timeout=timeout, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(f"PRAGMA busy_timeout={_busy_timeout_ms(timeout)}")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


@contextmanager
def sqlite_immediate(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    conn = connect_sqlite(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()
