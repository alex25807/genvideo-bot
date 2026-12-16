import unittest

from services import build_orchestrator, list_provider_capabilities, normalize_provider
from veo_client import ALLOWED_SECONDS, ALLOWED_SIZES


class ProviderCapabilitiesTests(unittest.TestCase):
    def test_veo_is_the_only_provider(self) -> None:
        orchestrator = build_orchestrator(api_key="stub")
        caps = list_provider_capabilities(orchestrator)
        self.assertEqual(set(caps), {"veo"})
        veo = caps["veo"]
        self.assertFalse(veo.supports_remix)
        self.assertTrue(veo.supports_input_reference)
        self.assertFalse(veo.supports_reference_images)
        self.assertEqual(veo.max_reference_images, 0)
        self.assertEqual(veo.allowed_seconds, ALLOWED_SECONDS)
        self.assertEqual(veo.allowed_sizes, ALLOWED_SIZES)
        self.assertIn("google/veo-3.1-fast", veo.allowed_models)
        self.assertFalse(veo.is_stub)

    def test_sora_name_maps_to_veo(self) -> None:
        self.assertEqual(normalize_provider("sora"), "veo")
        self.assertEqual(normalize_provider(""), "veo")
        orchestrator = build_orchestrator(api_key="stub")
        provider = orchestrator.factory.get("sora")
        self.assertEqual(provider.name(), "veo")


if __name__ == "__main__":
    unittest.main()
