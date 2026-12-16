"""
Пользовательские сообщения об ошибках генерации.

Технические детали (traceback, ConnectionResetError и т.п.) в чат
не показываем — только короткий текст на русском.
"""

from __future__ import annotations

NETWORK_TOKENS = (
    "connection reset",
    "connection aborted",
    "connectionerror",
    "connection reset by peer",
    "remotely closed",
    "broken pipe",
    "protocolerror",
    "remotedisconnected",
    "chunkedencodingerror",
    "read timed out",
    "connect timeout",
    "timed out",
    "timeout",
    "temporarily unavailable",
    "sslerror",
    "ssleoferror",
    "max retries exceeded",
    "errno 104",
    "errno 110",
)

TECHNICAL_TOKENS = (
    "traceback",
    "exception",
    "error(",
    "errno",
    "https://",
    "http://",
    "proxyapi",
    "status_code",
    "requestsexception",
    "urllib3",
)

USER_NETWORK = (
    "Не удалось получить видео из-за сбоя связи. Попробуйте ещё раз через минуту."
)
USER_NETWORK_REFUNDED = (
    "Не удалось получить видео из-за сбоя связи. "
    "Кредиты возвращены. Попробуйте ещё раз через минуту."
)
USER_NETWORK_RECOVERABLE = (
    "Не удалось получить видео из-за сбоя связи. "
    "Нажмите «Повторить» — кредиты повторно не спишутся."
)
USER_GENERIC = "Не удалось завершить генерацию. Попробуйте ещё раз через минуту."


def looks_like_network_error(text: str) -> bool:
    low = (text or "").lower()
    return any(token in low for token in NETWORK_TOKENS)


def looks_like_technical_error(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return True
    low = raw.lower()
    if raw.startswith("(") and "connection" in low:
        return True
    if any(token in low for token in TECHNICAL_TOKENS):
        return True
    if "Error" in raw or "Exception" in raw:
        return True
    return False


def compact_generation_error(
    err: Exception | str,
    max_len: int = 600,
    *,
    refunded: bool = False,
    recoverable: bool = False,
) -> str:
    text = str(err or "").strip()
    low = text.lower()
    stage = getattr(err, "stage", None) if not isinstance(err, str) else None

    if "превышено время ожидания" in low:
        return (
            "Генерация заняла слишком много времени и была остановлена. "
            "Если ролик ещё готовится, нажмите «Повторить» — новое списание не нужно."
        )
    if any(
        token in low
        for token in ("moderat", "safety", "policy", "blocked", "prohibited", "nsfw")
    ):
        return "Запрос отклонён модерацией. Измените описание и попробуйте снова."
    if "service_disabled" in low or "generativelanguage.googleapis.com" in low:
        return "Сервис генерации временно недоступен. Попробуйте позже."
    if "api_key_invalid" in low or "api key not valid" in low or "proxyapi_key" in low:
        return "Сервис генерации сейчас недоступен. Попробуйте позже."

    if looks_like_network_error(text) or stage in {
        "download",
        "poll",
        "create",
        "status",
        "telegram_upload",
    }:
        if recoverable and not refunded:
            return USER_NETWORK_RECOVERABLE
        if refunded:
            return USER_NETWORK_REFUNDED
        return USER_NETWORK

    known_prefixes = (
        "запрос отклонён",
        "сервис генерации",
        "недостаточно средств",
        "провайдер отклонил",
        "генерация видео не удалась",
        "не удалось",
        "нет доступа",
        "слишком много запросов",
        "к этому ролику нельзя",
        "ремикс",
        "параметр seconds",
        "размер должен",
    )
    if any(low.startswith(prefix) for prefix in known_prefixes):
        if len(text) > max_len:
            return text[:max_len].rstrip() + " ...[сообщение сокращено]"
        return text

    if looks_like_technical_error(text):
        if recoverable and not refunded:
            return USER_NETWORK_RECOVERABLE
        if refunded:
            return USER_GENERIC.replace(
                "Попробуйте ещё раз через минуту.",
                "Кредиты возвращены. Попробуйте ещё раз через минуту.",
            )
        return USER_GENERIC

    if len(text) > max_len:
        return text[:max_len].rstrip() + " ...[сообщение сокращено]"
    return text or USER_GENERIC


def technical_error_text(err: Exception | str) -> str:
    if isinstance(err, str):
        return err.strip()
    extra = getattr(err, "technical", None)
    stage = getattr(err, "stage", None)
    parts = []
    if stage:
        parts.append(f"stage={stage}")
    parts.append(repr(err) if not extra else str(extra))
    if extra and extra != str(err):
        parts.append(str(err))
    return " | ".join(parts)
