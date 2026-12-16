"""Sora больше не доступен: запросы с provider=sora обрабатывает Veo."""

from providers.veo_adapter import VeoProviderAdapter


class SoraProviderAdapter(VeoProviderAdapter):
    def name(self) -> str:
        return "sora"
