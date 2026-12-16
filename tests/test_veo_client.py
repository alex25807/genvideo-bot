import json
import unittest
from unittest.mock import MagicMock, patch

from veo_client import (
    VeoClient,
    VeoError,
    friendly_http_error,
    resolve_video_model,
)


class _FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        if text:
            self.text = text
        elif isinstance(payload, (bytes, bytearray)):
            self.text = ""
        elif payload is not None:
            self.text = json.dumps(payload)
        else:
            self.text = ""

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload

    def iter_content(self, chunk_size=8192):
        if isinstance(self._payload, (bytes, bytearray)):
            yield bytes(self._payload)
            return
        if self.text:
            yield self.text.encode("utf-8")


class ResolveVideoModelTests(unittest.TestCase):
    def test_default_is_veo_fast(self) -> None:
        with patch.dict("os.environ", {"PROXYAPI_VIDEO_MODEL": "", "DEFAULT_MODEL": ""}):
            self.assertEqual(resolve_video_model(None), "google/veo-3.1-fast")

    def test_legacy_ids_map_to_veo_fast(self) -> None:
        self.assertEqual(resolve_video_model("sora-2"), "google/veo-3.1-fast")
        self.assertEqual(resolve_video_model("sora-2-pro"), "google/veo-3.1-fast")
        self.assertEqual(resolve_video_model("veo-3.1-generate-preview"), "google/veo-3.1-fast")
        self.assertEqual(resolve_video_model("veo-3.1-fast"), "google/veo-3.1-fast")

    def test_env_override(self) -> None:
        with patch.dict("os.environ", {"PROXYAPI_VIDEO_MODEL": "google/veo-3.1-lite"}):
            self.assertEqual(resolve_video_model(None), "google/veo-3.1-lite")


class FriendlyErrorTests(unittest.TestCase):
    def test_moderation(self) -> None:
        msg = friendly_http_error(400, '{"error":{"message":"Request blocked by safety policy"}}')
        self.assertIn("модерац", msg.lower())

    def test_unauthorized(self) -> None:
        self.assertIn("PROXYAPI_KEY", friendly_http_error(401, "unauthorized"))

    def test_server_error(self) -> None:
        self.assertIn("временно недоступен", friendly_http_error(503, "oops"))


class VeoClientHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = VeoClient(api_key="test-key")
        self.client.session = MagicMock()

    def test_create_video_payload(self) -> None:
        self.client.session.post.return_value = _FakeResponse(
            200,
            {"id": "video_1", "status": "pending"},
        )
        payload = self.client.create_video(
            prompt="кот на крыше",
            seconds=6,
            model="sora-2",
            size="720x1280",
        )
        self.assertEqual(payload["id"], "video_1")
        args, kwargs = self.client.session.post.call_args
        self.assertEqual(args[0], "https://api.proxyapi.ru/v1/videos")
        body = kwargs["json"]
        self.assertEqual(body["model"], "google/veo-3.1-fast")
        self.assertEqual(body["duration"], 6)
        self.assertEqual(body["resolution"], "720p")
        self.assertEqual(body["size"], "720x1280")
        self.assertFalse(body["generate_audio"])
        self.assertEqual(body["prompt"], "кот на крыше")

    def test_create_rejects_old_duration(self) -> None:
        with self.assertRaises(VeoError):
            self.client.create_video(prompt="x", seconds=12)

    def test_create_http_error(self) -> None:
        self.client.session.post.return_value = _FakeResponse(402, None, "payment required")
        with self.assertRaises(VeoError) as ctx:
            self.client.create_video(prompt="x", seconds=4)
        self.assertIn("Недостаточно средств", str(ctx.exception))

    def test_status_normalizes_pending(self) -> None:
        self.assertEqual(self.client.normalize_status_value("pending"), "queued")
        self.assertEqual(self.client.normalize_status_value("processing"), "in_progress")
        self.assertEqual(self.client.normalize_status_value("succeeded"), "completed")

    def test_generate_polls_and_downloads(self) -> None:
        self.client.session.post.return_value = _FakeResponse(
            200, {"id": "video_9", "status": "queued"}
        )
        self.client.session.get.side_effect = [
            _FakeResponse(200, {"id": "video_9", "status": "in_progress", "progress": 40}),
            _FakeResponse(200, {"id": "video_9", "status": "completed", "progress": 100}),
            _FakeResponse(200, b"mp4-bytes"),
        ]
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.mp4"
            path = self.client.generate(
                prompt="test",
                seconds=4,
                output_path=str(out),
                poll_interval=0,
            )
            self.assertTrue(path.exists())
            self.assertEqual(path.read_bytes(), b"mp4-bytes")


if __name__ == "__main__":
    unittest.main()
