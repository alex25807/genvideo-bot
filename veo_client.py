"""
Клиент генерации видео через текущий API ProxyAPI.

POST https://api.proxyapi.ru/v1/videos
Модель по умолчанию: google/veo-3.1-fast (720p, без звука).

Готовый ролик: GET /v1/videos/{id}/content (Authorization: Bearer),
либо unsigned_urls из статуса completed (см. docs/video-generation).
"""

from __future__ import annotations

import base64
import logging
import mimetypes
import os
import time
from pathlib import Path
from typing import Callable, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from user_errors import USER_NETWORK, looks_like_network_error


DEFAULT_VIDEO_MODEL = "google/veo-3.1-fast"
ALLOWED_SECONDS = (4, 6, 8)
ALLOWED_SIZES = ("1280x720", "720x1280")
SIZE_TO_RESOLUTION = {
    "1280x720": "720p",
    "720x1280": "720p",
}
ACTIVE_STATUSES = ("queued", "pending", "in_progress", "processing")
TERMINAL_OK = "completed"
TERMINAL_FAIL = "failed"

BASE_URL = "https://api.proxyapi.ru/v1"
BALANCE_URL = "https://api.proxyapi.ru/proxyapi/balance"

_LEGACY_MODELS = {
    "sora-2",
    "sora-2-pro",
    "veo-3.1-generate-preview",
}

log = logging.getLogger("genvideo.proxyapi")

TRANSIENT_HTTP = {429, 500, 502, 503, 504}
DEFAULT_RETRY_ATTEMPTS = 5
CONNECT_TIMEOUT = 15.0
READ_TIMEOUT_JSON = 60.0
READ_TIMEOUT_DOWNLOAD = 180.0


class VeoError(Exception):
    """Ошибка ProxyAPI Videos / Veo."""

    def __init__(
        self,
        message: str,
        *,
        stage: str | None = None,
        technical: str | None = None,
        recoverable: bool = False,
    ) -> None:
        super().__init__(message)
        self.stage = stage
        self.technical = technical or message
        self.recoverable = recoverable


def resolve_video_model(model: str | None = None) -> str:
    """
    Канонический id модели для POST /v1/videos.

    DEFAULT_MODEL / PROXYAPI_VIDEO_MODEL задают модель.
    Старые id Sora и preview-Veo автоматически заменяются на google/veo-3.1-fast.
    Короткий id вроде veo-3.1-fast дополняется префиксом google/.
    """
    raw = (
        (model or "").strip()
        or (os.getenv("PROXYAPI_VIDEO_MODEL") or "").strip()
        or (os.getenv("DEFAULT_MODEL") or "").strip()
        or DEFAULT_VIDEO_MODEL
    )
    if raw in _LEGACY_MODELS:
        return DEFAULT_VIDEO_MODEL
    if "/" not in raw:
        return f"google/{raw}"
    return raw


def allowed_models() -> tuple[str, ...]:
    return (resolve_video_model(),)


def friendly_http_error(status_code: int, body: str) -> str:
    text = (body or "").strip()
    low = text.lower()
    if any(
        token in low
        for token in ("moderat", "safety", "policy", "blocked", "prohibited", "nsfw")
    ):
        return "Запрос отклонён модерацией. Измените описание и попробуйте снова."
    if status_code in (401, 403):
        return "Нет доступа к API генерации. Проверьте PROXYAPI_KEY."
    if status_code == 402:
        return "Недостаточно средств на балансе ProxyAPI."
    if status_code == 404:
        return "Сервис генерации не нашёл задачу или модель. Проверьте настройки модели."
    if status_code == 429:
        return "Слишком много запросов. Подождите минуту и попробуйте снова."
    if status_code >= 500:
        return "Сервис генерации временно недоступен. Попробуйте позже."
    if status_code == 400:
        short = text[:400] if text else "некорректные параметры"
        return f"Провайдер отклонил запрос: {short}"
    short = text[:400] if text else f"HTTP {status_code}"
    return f"Ошибка провайдера (HTTP {status_code}): {short}"


def extract_error_message(payload: dict | None) -> str:
    if not isinstance(payload, dict):
        return "Неизвестная ошибка генерации"
    err = payload.get("error")
    if isinstance(err, str) and err.strip():
        return err.strip()
    if isinstance(err, dict):
        for key in ("message", "msg", "detail", "code"):
            val = err.get(key)
            if val:
                return str(val)
    for key in ("message", "detail", "reason"):
        val = payload.get(key)
        if val:
            return str(val)
    return "Неизвестная ошибка генерации"


def content_urls_from_status(payload: dict | None, video_id: str, base_url: str) -> list[str]:
    """Ссылки на готовый файл из статуса completed + канонический /content."""
    urls: list[str] = []
    if isinstance(payload, dict):
        for key in ("unsigned_urls", "signed_urls", "urls"):
            raw = payload.get(key)
            if isinstance(raw, str) and raw.strip():
                urls.append(raw.strip())
            elif isinstance(raw, list):
                for item in raw:
                    if isinstance(item, str) and item.strip():
                        urls.append(item.strip())
                    elif isinstance(item, dict):
                        for inner in ("url", "href", "content_url"):
                            val = item.get(inner)
                            if isinstance(val, str) and val.strip():
                                urls.append(val.strip())
        for key in ("url", "video_url", "download_url", "content_url"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip().startswith("http"):
                urls.append(val.strip())
    canonical = f"{base_url.rstrip('/')}/videos/{video_id}/content"
    urls.append(canonical)
    urls.append(f"{canonical}?index=0")
    seen: set[str] = set()
    out: list[str] = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            out.append(url)
    return out


def _is_transient_exception(exc: BaseException) -> bool:
    if isinstance(
        exc,
        (
            requests.Timeout,
            requests.ConnectionError,
            requests.exceptions.ChunkedEncodingError,
            ConnectionResetError,
            ConnectionError,
            BrokenPipeError,
            TimeoutError,
        ),
    ):
        return True
    return looks_like_network_error(repr(exc))


def _backoff_seconds(attempt: int) -> float:
    return min(2**attempt, 16)


class VeoClient:
    """Клиент ProxyAPI Videos API (Veo 3.1 Fast по умолчанию)."""

    def __init__(self, api_key: str, base_url: str = BASE_URL):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {api_key}"})
        retry = Retry(
            total=DEFAULT_RETRY_ATTEMPTS,
            connect=DEFAULT_RETRY_ATTEMPTS,
            read=DEFAULT_RETRY_ATTEMPTS,
            status=DEFAULT_RETRY_ATTEMPTS,
            backoff_factor=1.0,
            status_forcelist=tuple(TRANSIENT_HTTP),
            allowed_methods=frozenset({"GET", "HEAD", "DELETE"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=2, pool_maxsize=2)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def create_video(
        self,
        prompt: str,
        seconds: int = 4,
        model: str | None = None,
        size: str = "1280x720",
        input_reference_path: Optional[str] = None,
        generate_audio: bool = False,
    ) -> dict:
        if seconds not in ALLOWED_SECONDS:
            raise VeoError(
                f"Параметр seconds должен быть одним из {ALLOWED_SECONDS}, получено: {seconds}",
                stage="create",
            )
        if size not in ALLOWED_SIZES:
            raise VeoError(
                f"Размер должен быть одним из {ALLOWED_SIZES} (720p), получено: {size}",
                stage="create",
            )
        resolved_model = resolve_video_model(model)
        url = f"{self.base_url}/videos"
        payload: dict = {
            "prompt": prompt,
            "model": resolved_model,
            "duration": int(seconds),
            "resolution": SIZE_TO_RESOLUTION[size],
            "size": size,
            "generate_audio": bool(generate_audio),
        }
        if input_reference_path:
            payload["frame_images"] = [self._frame_image_from_path(input_reference_path)]

        # POST create не ретраим: повтор может списать деньги за вторую задачу,
        # если первый запрос на самом деле дошёл.
        try:
            resp = self.session.post(
                url,
                json=payload,
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT_JSON),
            )
        except requests.RequestException as exc:
            log.warning("proxyapi create failed (no retry): %s", exc)
            raise VeoError(
                USER_NETWORK,
                stage="create",
                technical=repr(exc),
                recoverable=False,
            ) from exc
        if not (200 <= resp.status_code < 300):
            raise VeoError(
                friendly_http_error(resp.status_code, resp.text),
                stage="create",
                technical=f"HTTP {resp.status_code} {resp.text[:500]}",
            )
        data = self._json(resp, stage="create")
        if not data.get("id"):
            raise VeoError(
                f"Ответ create_video не содержит id: {data}",
                stage="create",
                technical=repr(data),
            )
        log.info("proxyapi create ok video_id=%s status=%s", data.get("id"), data.get("status"))
        return data

    def get_status(self, video_id: str) -> dict:
        url = f"{self.base_url}/videos/{video_id}"
        resp = self._request_with_retries(
            "GET",
            url,
            stage="poll",
            video_id=video_id,
            timeout=(CONNECT_TIMEOUT, READ_TIMEOUT_JSON),
        )
        if not (200 <= resp.status_code < 300):
            raise VeoError(
                friendly_http_error(resp.status_code, resp.text),
                stage="poll",
                technical=f"HTTP {resp.status_code} {resp.text[:500]}",
                recoverable=resp.status_code != 404,
            )
        return self._json(resp, stage="poll")

    def download_video(
        self,
        video_id: str,
        output_path: str = "video.mp4",
        status_payload: dict | None = None,
    ) -> Path:
        # После долгого polling keep-alive сокет US→RU часто уже мёртв.
        # Сбрасываем пул, чтобы GET /content пошёл по новому TCP.
        self._drop_pooled_connections()
        urls = content_urls_from_status(status_payload, video_id, self.base_url)
        last_error: Exception | None = None
        for url in urls:
            try:
                path = self._download_url(video_id, url, output_path)
                log.info("proxyapi download ok video_id=%s url=%s bytes=%s", video_id, url, path.stat().st_size)
                return path
            except VeoError as exc:
                last_error = exc
                log.warning(
                    "proxyapi download video_id=%s url=%s failed: %s",
                    video_id,
                    url,
                    exc.technical,
                )
                continue
        if last_error:
            raise last_error
        raise VeoError(
            USER_NETWORK,
            stage="download",
            technical="no content urls",
            recoverable=True,
        )

    def delete_video(self, video_id: str) -> bool:
        url = f"{self.base_url}/videos/{video_id}"
        resp = self._request_with_retries(
            "DELETE",
            url,
            stage="delete",
            video_id=video_id,
            timeout=(CONNECT_TIMEOUT, 30.0),
        )
        if 200 <= resp.status_code < 300:
            return True
        if resp.status_code in (404, 405, 501):
            return False
        raise VeoError(
            friendly_http_error(resp.status_code, resp.text),
            stage="delete",
            technical=f"HTTP {resp.status_code} {resp.text[:500]}",
        )

    def get_balance(self) -> dict:
        resp = self._request_with_retries(
            "GET",
            BALANCE_URL,
            stage="balance",
            timeout=(CONNECT_TIMEOUT, 30.0),
        )
        if not (200 <= resp.status_code < 300):
            raise VeoError(
                friendly_http_error(resp.status_code, resp.text),
                stage="balance",
                technical=f"HTTP {resp.status_code} {resp.text[:500]}",
            )
        return self._json(resp, stage="balance")

    def generate(
        self,
        prompt: str,
        seconds: int = 4,
        model: str | None = None,
        size: str = "1280x720",
        input_reference_path: Optional[str] = None,
        output_path: str = "video.mp4",
        poll_interval: float = 3.0,
        timeout_sec: int = 1800,
        on_progress: Optional[Callable[[int, str], None]] = None,
        on_job_created: Optional[Callable[[str, str], None]] = None,
        generate_audio: bool = False,
    ) -> Path:
        job = self.create_video(
            prompt=prompt,
            seconds=seconds,
            model=model,
            size=size,
            input_reference_path=input_reference_path,
            generate_audio=generate_audio,
        )
        video_id = job["id"]
        job_status = self.normalize_status_value(job.get("status") or "pending")
        if on_job_created:
            on_job_created(video_id, job_status)
        if on_progress:
            on_progress(self.progress_for_status(job, job_status), job_status)

        started = time.time()
        status_data: dict = job
        while True:
            if time.time() - started > timeout_sec:
                raise VeoError(
                    "Превышено время ожидания генерации видео",
                    stage="poll",
                    recoverable=True,
                )
            time.sleep(poll_interval)
            status_data = self.get_status(video_id)
            status = self.normalize_status_value(status_data.get("status") or "unknown")
            if on_progress:
                on_progress(self.progress_for_status(status_data, status), status)
            if status == TERMINAL_OK:
                break
            if status == TERMINAL_FAIL:
                raise VeoError(
                    f"Генерация видео не удалась: {extract_error_message(status_data)}",
                    stage="poll",
                    technical=repr(status_data),
                    recoverable=False,
                )
            if status not in ACTIVE_STATUSES:
                raise VeoError(
                    f"Неожиданный статус: {status}",
                    stage="poll",
                    technical=repr(status_data),
                    recoverable=False,
                )

        return self.download_video(video_id, output_path, status_payload=status_data)

    @staticmethod
    def normalize_status_value(status: str) -> str:
        raw = (status or "").strip().lower()
        if raw in {"pending", "queued"}:
            return "queued"
        if raw in {"in_progress", "processing", "running"}:
            return "in_progress"
        if raw in {"completed", "succeeded", "success", "done"}:
            return "completed"
        if raw in {"failed", "error", "canceled", "cancelled"}:
            return "failed"
        return raw or "queued"

    @staticmethod
    def progress_for_status(payload: dict, status: str) -> int:
        if status == "completed":
            return 100
        if status == "failed":
            return 0
        raw = payload.get("progress")
        try:
            progress = int(raw)
            return max(0, min(99, progress))
        except (TypeError, ValueError):
            if status == "in_progress":
                return 50
            return 5

    @staticmethod
    def _frame_image_from_path(input_reference_path: str) -> dict:
        ref_path = Path(input_reference_path)
        if not ref_path.exists():
            raise VeoError(f"Файл input_reference не найден: {input_reference_path}", stage="create")
        content_type = mimetypes.guess_type(str(ref_path))[0] or "image/jpeg"
        if content_type not in ("image/png", "image/jpeg", "image/webp"):
            raise VeoError(
                "Референс должен быть PNG/JPEG/WEBP. "
                f"Получено: {content_type}",
                stage="create",
            )
        encoded = base64.b64encode(ref_path.read_bytes()).decode("ascii")
        return {
            "type": "image_url",
            "image_url": {"url": f"data:{content_type};base64,{encoded}"},
            "frame_type": "first_frame",
        }

    def _json(self, resp: requests.Response, stage: str = "request") -> dict:
        try:
            data = resp.json()
        except ValueError as exc:
            raise VeoError(
                "Провайдер вернул не-JSON ответ",
                stage=stage,
                technical=resp.text[:500],
            ) from exc
        if not isinstance(data, dict):
            raise VeoError(
                f"Неожиданный формат ответа: {data!r}",
                stage=stage,
                technical=repr(data),
            )
        return data

    def _drop_pooled_connections(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass

    def _request_with_retries(
        self,
        method: str,
        url: str,
        *,
        stage: str,
        video_id: str | None = None,
        timeout: tuple[float, float] = (CONNECT_TIMEOUT, READ_TIMEOUT_JSON),
        stream: bool = False,
        headers: dict | None = None,
        attempts: int = DEFAULT_RETRY_ATTEMPTS,
    ) -> requests.Response:
        method_u = method.upper()
        last_exc: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                http_call = getattr(self.session, method_u.lower())
                resp = http_call(
                    url,
                    timeout=timeout,
                    stream=stream,
                    headers=headers,
                )
            except requests.RequestException as exc:
                last_exc = exc
                log.warning(
                    "proxyapi %s network error video_id=%s url=%s attempt=%s/%s: %s",
                    stage,
                    video_id or "-",
                    url,
                    attempt,
                    attempts,
                    exc,
                )
                self._drop_pooled_connections()
                if attempt < attempts and _is_transient_exception(exc):
                    time.sleep(_backoff_seconds(attempt))
                    continue
                raise VeoError(
                    USER_NETWORK,
                    stage=stage,
                    technical=repr(exc),
                    recoverable=True,
                ) from exc
            if resp.status_code in TRANSIENT_HTTP:
                log.warning(
                    "proxyapi %s HTTP %s video_id=%s url=%s attempt=%s/%s body=%s",
                    stage,
                    resp.status_code,
                    video_id or "-",
                    url,
                    attempt,
                    attempts,
                    (resp.text or "")[:200],
                )
                if attempt < attempts:
                    retry_after = resp.headers.get("Retry-After")
                    delay = _backoff_seconds(attempt)
                    try:
                        if retry_after:
                            delay = max(delay, float(retry_after))
                    except ValueError:
                        pass
                    time.sleep(delay)
                    continue
            return resp
        raise VeoError(
            USER_NETWORK,
            stage=stage,
            technical=repr(last_exc) if last_exc else f"{method_u} {url} exhausted retries",
            recoverable=True,
        )

    def _download_url(self, video_id: str, url: str, output_path: str) -> Path:
        headers = {"Authorization": f"Bearer {self.api_key}", "Connection": "close"}
        resp = self._request_with_retries(
            "GET",
            url,
            stage="download",
            video_id=video_id,
            timeout=(CONNECT_TIMEOUT, READ_TIMEOUT_DOWNLOAD),
            stream=True,
            headers=headers,
        )
        try:
            if not (200 <= resp.status_code < 300):
                raise VeoError(
                    friendly_http_error(resp.status_code, resp.text),
                    stage="download",
                    technical=f"HTTP {resp.status_code} {(resp.text or '')[:500]}",
                    recoverable=resp.status_code != 404,
                )
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = path.with_suffix(path.suffix + ".part")
            written = 0
            try:
                with open(tmp_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=64 * 1024):
                        if chunk:
                            f.write(chunk)
                            written += len(chunk)
            except (requests.RequestException, OSError, ConnectionError) as exc:
                log.warning(
                    "proxyapi download stream reset video_id=%s url=%s bytes=%s: %s",
                    video_id,
                    url,
                    written,
                    exc,
                )
                raise VeoError(
                    USER_NETWORK,
                    stage="download",
                    technical=repr(exc),
                    recoverable=True,
                ) from exc
            if written < 4:
                raise VeoError(
                    USER_NETWORK,
                    stage="download",
                    technical=f"empty content {written} bytes from {url}",
                    recoverable=True,
                )
            tmp_path.replace(path)
            return path
        finally:
            try:
                resp.close()
            except Exception:
                pass
