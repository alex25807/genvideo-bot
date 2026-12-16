from providers.base import VideoProvider
from providers.veo_adapter import VeoProviderAdapter
from veo_client import VeoClient


class ProviderFactory:
    def __init__(self, video_client: VeoClient, enable_veo: bool | None = None) -> None:
        # enable_veo оставлен в сигнатуре для совместимости со старыми вызовами.
        # Veo 3.1 Fast — единственный рабочий генератор.
        del enable_veo
        self._providers: dict[str, VideoProvider] = {
            "veo": VeoProviderAdapter(video_client),
        }

    def get(self, provider_name: str) -> VideoProvider:
        key = (provider_name or "").strip().lower()
        if key in {"", "sora"}:
            key = "veo"
        if key not in self._providers:
            supported = ", ".join(sorted(self._providers.keys()))
            raise ValueError(f"Неподдерживаемый provider '{provider_name}'. Доступно: {supported}")
        return self._providers[key]

    def list_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._providers.keys()))
