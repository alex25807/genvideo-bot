"""
Клиент генерации видео через текущий API ProxyAPI.

POST https://api.proxyapi.ru/v1/videos
Модель по умолчанию: google/veo-3.1-fast (720p, без звука).
"""

from __future__ import annotations

import base64
import mimetypes
import os
import time
from pathlib import Path
from typing import Callable, Optional

import requests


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


class VeoError(Exception):
    """Ошибка ProxyAPI Videos / Veo."""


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


class VeoClient:
    """Клиент ProxyAPI Videos API (Veo 3.1 Fast по умолчанию)."""

    def __init__(self, api_key: str, base_url: str = BASE_URL):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {api_key}"})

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
                f"Параметр seconds должен быть одним из {ALLOWED_SECONDS}, получено: {seconds}"
            )
        if size not in ALLOWED_SIZES:
            raise VeoError(
                f"Размер должен быть одним из {ALLOWED_SIZES} (720p), получено: {size}"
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

        resp = self.session.post(url, json=payload, timeout=60)
        if not (200 <= resp.status_code < 300):
            raise VeoError(friendly_http_error(resp.status_code, resp.text))
        data = self._json(resp)
        if not data.get("id"):
            raise VeoError(f"Ответ create_video не содержит id: {data}")
        return data

    def get_status(self, video_id: str) -> dict:
        url = f"{self.base_url}/videos/{video_id}"
        resp = self.session.get(url, timeout=60)
        if not (200 <= resp.status_code < 300):
            raise VeoError(friendly_http_error(resp.status_code, resp.text))
        return self._json(resp)

    def download_video(self, video_id: str, output_path: str = "video.mp4") -> Path:
        url = f"{self.base_url}/videos/{video_id}/content"
        resp = self.session.get(url, stream=True, timeout=120)
        if not (200 <= resp.status_code < 300):
            raise VeoError(friendly_http_error(resp.status_code, resp.text))
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        return path

    def delete_video(self, video_id: str) -> bool:
        url = f"{self.base_url}/videos/{video_id}"
        resp = self.session.delete(url, timeout=30)
        if 200 <= resp.status_code < 300:
            return True
        if resp.status_code in (404, 405, 501):
            return False
        raise VeoError(friendly_http_error(resp.status_code, resp.text))

    def get_balance(self) -> dict:
        resp = self.session.get(BALANCE_URL, timeout=30)
        if not (200 <= resp.status_code < 300):
            raise VeoError(friendly_http_error(resp.status_code, resp.text))
        return self._json(resp)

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
        while True:
            if time.time() - started > timeout_sec:
                raise VeoError("Превышено время ожидания генерации видео")
            time.sleep(poll_interval)
            status_data = self.get_status(video_id)
            status = self.normalize_status_value(status_data.get("status") or "unknown")
            if on_progress:
                on_progress(self.progress_for_status(status_data, status), status)
            if status == TERMINAL_OK:
                break
            if status == TERMINAL_FAIL:
                raise VeoError(
                    f"Генерация видео не удалась: {extract_error_message(status_data)}"
                )
            if status not in ACTIVE_STATUSES:
                raise VeoError(f"Неожиданный статус: {status}")

        return self.download_video(video_id, output_path)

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
            raise VeoError(f"Файл input_reference не найден: {input_reference_path}")
        content_type = mimetypes.guess_type(str(ref_path))[0] or "image/jpeg"
        if content_type not in ("image/png", "image/jpeg", "image/webp"):
            raise VeoError(
                "Референс должен быть PNG/JPEG/WEBP. "
                f"Получено: {content_type}"
            )
        encoded = base64.b64encode(ref_path.read_bytes()).decode("ascii")
        return {
            "type": "image_url",
            "image_url": {"url": f"data:{content_type};base64,{encoded}"},
            "frame_type": "first_frame",
        }

    @staticmethod
    def _json(resp: requests.Response) -> dict:
        try:
            data = resp.json()
        except ValueError as exc:
            raise VeoError("Провайдер вернул не-JSON ответ") from exc
        if not isinstance(data, dict):
            raise VeoError(f"Неожиданный формат ответа: {data!r}")
        return data
