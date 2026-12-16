from providers.models import VideoRequest


class PricingPolicy:
    def __init__(
        self,
        sora2_price_per_second_rub: float = 11.58,
        sora2_pro_price_per_second_rub: float = 11.58,
        veo31_price_per_second_rub: float = 11.58,
    ) -> None:
        # sora2_* оставлены в сигнатуре, чтобы не ломать старые вызовы.
        del sora2_price_per_second_rub, sora2_pro_price_per_second_rub
        self.veo31_price_per_second_rub = veo31_price_per_second_rub

    def estimate_rub(self, request: VideoRequest) -> float:
        return round(self.veo31_price_per_second_rub * request.seconds, 2)
