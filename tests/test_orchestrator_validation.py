import unittest

from providers import VideoRequest
from services import build_orchestrator


class OrchestratorValidationTests(unittest.TestCase):
    def test_rejects_single_and_multi_references_together(self) -> None:
        orchestrator = build_orchestrator(api_key="stub")
        request = VideoRequest(
            provider="veo",
            prompt="test",
            model="google/veo-3.1-fast",
            seconds=8,
            size="1280x720",
            input_reference_path="single.png",
            input_reference_paths=["a.png"],
            reference_image_type="asset",
        )
        with self.assertRaises(ValueError):
            orchestrator.start_generation(request)

    def test_rejects_legacy_sora_duration(self) -> None:
        orchestrator = build_orchestrator(api_key="stub")
        request = VideoRequest(
            provider="veo",
            prompt="test",
            model="sora-2",
            seconds=12,
            size="1280x720",
        )
        with self.assertRaises(ValueError):
            orchestrator.start_generation(request)

    def test_rejects_multi_reference_images(self) -> None:
        orchestrator = build_orchestrator(api_key="stub")
        request = VideoRequest(
            provider="veo",
            prompt="test",
            model="google/veo-3.1-fast",
            seconds=8,
            size="1280x720",
            input_reference_paths=["a.png", "b.png"],
            reference_image_type="asset",
        )
        with self.assertRaises(ValueError):
            orchestrator.start_generation(request)

    def test_allows_single_first_frame(self) -> None:
        orchestrator = build_orchestrator(api_key="stub")
        request = VideoRequest(
            provider="veo",
            prompt="test",
            model="google/veo-3.1-fast",
            seconds=4,
            size="1280x720",
            input_reference_path="first.png",
            reference_image_type="asset",
        )
        orchestrator._validate_request(request)


if __name__ == "__main__":
    unittest.main()
