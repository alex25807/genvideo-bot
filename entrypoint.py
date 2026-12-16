#!/usr/bin/env python3
"""
Production-супервизор: gunicorn (web) + telegram_bot.py в одном контейнере.

Нужен на Railway: Volume можно примонтировать только к одному сервису,
а billing.db общий для web и bot. Если любой дочерний процесс падает —
останавливаем второй и выходим, чтобы платформа перезапустила сервис.

gunicorn слушает $PORT (fallback 5000).
"""

from __future__ import annotations

import atexit
import os
import signal
import sys
import time
from subprocess import Popen

from dotenv import load_dotenv

from paths import describe_data_paths, ensure_persistent_data_dir

_PROCS: list[Popen] = []


def gunicorn_bind_hostport() -> str:
    port = (os.getenv("PORT") or "5000").strip() or "5000"
    if not port.isdigit() or not (1 <= int(port) <= 65535):
        raise RuntimeError(f"Некорректный PORT={port!r}, нужен порт 1–65535")
    return f"0.0.0.0:{port}"


def gunicorn_workers() -> str:
    workers = (os.getenv("GUNICORN_WORKERS") or "2").strip() or "2"
    if not workers.isdigit() or int(workers) < 1:
        raise RuntimeError(f"Некорректный GUNICORN_WORKERS={workers!r}")
    return workers


def gunicorn_argv() -> list[str]:
    return [
        sys.executable,
        "-m",
        "gunicorn",
        "-w",
        gunicorn_workers(),
        "-b",
        gunicorn_bind_hostport(),
        "app:app",
    ]


def bot_argv() -> list[str]:
    return [sys.executable, "telegram_bot.py"]


def _terminate_all() -> None:
    for p in _PROCS:
        if p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass
    deadline = time.time() + 10.0
    for p in _PROCS:
        while p.poll() is None and time.time() < deadline:
            time.sleep(0.1)
        if p.poll() is None:
            try:
                p.kill()
            except Exception:
                pass


def _on_signal(_signum: int, _frame: object | None) -> None:
    print("\nОстанавливаю web и bot...", flush=True)
    _terminate_all()
    sys.exit(0)


def _env_flag(name: str, default: str = "1") -> bool:
    raw = (os.getenv(name, default) or default).strip().lower()
    return raw not in {"0", "false", "no", "off"}


def main() -> int:
    load_dotenv()
    ensure_persistent_data_dir()

    run_web = _env_flag("RUN_WEB", "1")
    run_bot = _env_flag("RUN_TELEGRAM_BOT", "1")
    if not run_web and not run_bot:
        print("Нужно включить RUN_WEB и/или RUN_TELEGRAM_BOT", flush=True)
        return 2

    paths = describe_data_paths()
    print("Data paths:", flush=True)
    for key, value in paths.items():
        print(f"  {key}={value or '(default local)'}", flush=True)

    atexit.register(_terminate_all)
    signal.signal(signal.SIGINT, _on_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _on_signal)

    if run_web:
        web = Popen(gunicorn_argv())
        _PROCS.append(web)
        print(
            f"Запущен gunicorn {gunicorn_bind_hostport()} workers={gunicorn_workers()}",
            flush=True,
        )
    if run_bot:
        bot = Popen(bot_argv())
        _PROCS.append(bot)
        print("Запущен telegram_bot.py", flush=True)

    try:
        while True:
            for p in _PROCS:
                code = p.poll()
                if code is not None:
                    print(
                        f"Один из процессов завершился (код {code}), останавливаю остальные...",
                        flush=True,
                    )
                    _terminate_all()
                    return int(code) if code else 1
            time.sleep(0.4)
    except KeyboardInterrupt:
        _on_signal(signal.SIGINT, None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
