"""
Совместимость со старыми импортами.

OpenAI Sora / Videos API выключен 24 сентября 2026.
Генерация идёт через VeoClient (ProxyAPI POST /v1/videos, google/veo-3.1-fast).
"""

from veo_client import (  # noqa: F401
    ALLOWED_SECONDS,
    ALLOWED_SIZES,
    VeoClient as SoraClient,
    VeoError as SoraError,
    allowed_models,
    resolve_video_model,
)

ALLOWED_MODELS = allowed_models()
BASE_URL = "https://api.proxyapi.ru/v1"
