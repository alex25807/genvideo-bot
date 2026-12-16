from providers.base import VideoProvider
from providers.models import (
    ProviderCapabilities,
    ProviderJobRef,
    ProviderResult,
    ProviderStatus,
    VideoRequest,
)
from veo_client import (
    ACTIVE_STATUSES,
    ALLOWED_SECONDS,
    ALLOWED_SIZES,
    TERMINAL_FAIL,
    TERMINAL_OK,
    VeoClient,
    VeoError,
    allowed_models,
    extract_error_message,
    resolve_video_model,
)


class VeoProviderAdapter(VideoProvider):
    def __init__(self, client: VeoClient) -> None:
        self.client = client

    def name(self) -> str:
        return "veo"

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider=self.name(),
            supports_remix=False,
            supports_input_reference=True,
            allowed_seconds=ALLOWED_SECONDS,
            allowed_models=allowed_models(),
            allowed_sizes=ALLOWED_SIZES,
            supports_reference_images=False,
            max_reference_images=0,
            supported_reference_types=(),
            is_stub=False,
        )

    def create(self, request: VideoRequest) -> ProviderJobRef:
        if request.input_reference_paths:
            raise VeoError(
                "Текущая модель Veo 3.1 Fast принимает одно референс-изображение "
                "(первый кадр), не набор referenceImages."
            )
        payload = self.client.create_video(
            prompt=request.prompt,
            seconds=request.seconds,
            model=resolve_video_model(request.model),
            size=request.size,
            input_reference_path=request.input_reference_path,
        )
        external_id = payload.get("id")
        if not external_id:
            raise VeoError(f"Ответ create_video не содержит id: {payload}")
        status = self.client.normalize_status_value(payload.get("status") or "queued")
        return ProviderJobRef(
            provider=self.name(),
            external_id=external_id,
            status=status,
            metadata={"raw_create": payload},
        )

    def get_status(self, job: ProviderJobRef) -> ProviderStatus:
        raw = self.client.get_status(job.external_id)
        status = self.client.normalize_status_value(raw.get("status") or "queued")
        if status == TERMINAL_FAIL:
            return ProviderStatus(
                status="failed",
                progress=0,
                error=extract_error_message(raw),
                raw=raw,
            )
        if status == TERMINAL_OK:
            return ProviderStatus(status="completed", progress=100, raw=raw)
        if status not in ACTIVE_STATUSES:
            return ProviderStatus(
                status="failed",
                progress=0,
                error=f"Неожиданный статус: {status}",
                raw=raw,
            )
        return ProviderStatus(
            status=status,
            progress=self.client.progress_for_status(raw, status),
            raw=raw,
        )

    def download(self, job: ProviderJobRef, output_path: str) -> ProviderResult:
        self.client.download_video(job.external_id, output_path=output_path)
        return ProviderResult(file_path=output_path, raw={"video_id": job.external_id})

    def remix(self, source_id: str, prompt: str) -> ProviderJobRef:
        raise VeoError(
            "Ремикс для Veo 3.1 Fast не поддерживается. Сгенерируйте новое видео по описанию."
        )

    def cancel(self, job: ProviderJobRef) -> bool:
        try:
            return self.client.delete_video(job.external_id)
        except VeoError:
            return False
