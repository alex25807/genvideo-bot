import unittest

from providers.models import ProviderCapabilities
from telegram_bot import (
    build_help,
    build_welcome,
    compact_generation_error,
    format_reference_line,
    format_seconds_label,
    format_size_label,
    settings_keyboard,
    settings_text,
    user_generation_summary,
)


def _caps() -> ProviderCapabilities:
    return ProviderCapabilities(
        provider="veo",
        supports_remix=False,
        supports_input_reference=True,
        allowed_seconds=(4, 6, 8),
        allowed_models=("google/veo-3.1-fast",),
        allowed_sizes=("1280x720", "720x1280"),
        supports_reference_images=True,
        max_reference_images=1,
        supported_reference_types=("asset",),
        is_stub=False,
    )


def _draft(**overrides) -> dict:
    data = {
        "prompt": "Кот играет на пианино",
        "provider": "veo",
        "reference_image_type": "asset",
        "reference_images_count": 0,
        "seconds": 4,
        "model": "google/veo-3.1-fast",
        "size": "1280x720",
    }
    data.update(overrides)
    return data


class UserFacingCopyTests(unittest.TestCase):
    def test_size_and_seconds_labels(self) -> None:
        self.assertEqual(format_size_label("1280x720"), "Горизонтальное 16:9")
        self.assertEqual(format_size_label("720x1280"), "Вертикальное 9:16")
        self.assertEqual(format_seconds_label(4), "4 сек")
        self.assertIsNone(format_reference_line(0))
        self.assertEqual(format_reference_line(1), "Референс: 1 фото")

    def test_confirmation_hides_technical_fields(self) -> None:
        text = settings_text(_draft(), credits_balance=20)
        self.assertIn("Проверьте параметры перед запуском", text)
        self.assertIn("Описание:\nКот играет на пианино", text)
        self.assertIn("Длительность: 4 сек", text)
        self.assertIn("Формат: Горизонтальное 16:9", text)
        self.assertIn("Стоимость: 1 кр.", text)
        self.assertIn("Баланс: 20 кр.", text)
        for forbidden in (
            "provider",
            "veo",
            "reference_type",
            "reference_images",
            "model",
            "google/veo-3.1-fast",
            "1280x720",
            "sora",
            "Prompt",
        ):
            self.assertNotIn(forbidden, text)

    def test_confirmation_shows_reference_only_when_attached(self) -> None:
        without_ref = settings_text(_draft(reference_images_count=0), credits_balance=5)
        with_ref = settings_text(_draft(reference_images_count=1), credits_balance=5)
        self.assertNotIn("Референс", without_ref)
        self.assertIn("Референс: 1 фото", with_ref)

    def test_keyboard_has_duration_format_and_actions_only(self) -> None:
        kb = settings_keyboard(
            _draft(),
            provider_names=("veo",),
            provider_caps={"veo": _caps()},
        )
        labels = [btn["text"] for row in kb["inline_keyboard"] for btn in row]
        callbacks = [btn["callback_data"] for row in kb["inline_keyboard"] for btn in row]
        joined = " ".join(labels)
        self.assertTrue(any("4 сек" in item for item in labels))
        self.assertTrue(any("Горизонтальное 16:9" in item for item in labels))
        self.assertTrue(any("Вертикальное 9:16" in item for item in labels))
        self.assertIn("cfg:start", callbacks)
        self.assertIn("cfg:cancel", callbacks)
        self.assertFalse(any(cb.startswith("cfg:set:provider:") for cb in callbacks))
        self.assertFalse(any(cb.startswith("cfg:set:model:") for cb in callbacks))
        self.assertNotIn("veo", joined.lower())
        self.assertNotIn("google/veo-3.1-fast", joined)
        self.assertFalse(any("Refs" in item for item in labels))

    def test_keyboard_clear_photo_only_when_reference_attached(self) -> None:
        empty = settings_keyboard(_draft(reference_images_count=0), provider_caps={"veo": _caps()})
        filled = settings_keyboard(_draft(reference_images_count=1), provider_caps={"veo": _caps()})
        empty_cb = [btn["callback_data"] for row in empty["inline_keyboard"] for btn in row]
        filled_cb = [btn["callback_data"] for row in filled["inline_keyboard"] for btn in row]
        self.assertNotIn("cfg:clearrefs", empty_cb)
        self.assertIn("cfg:clearrefs", filled_cb)

    def test_welcome_and_help_are_plain_russian(self) -> None:
        welcome = build_welcome()
        help_text = build_help()
        admin_help = build_help(include_admin=True)
        for blob in (welcome, help_text):
            self.assertNotIn("prompt", blob.lower())
            self.assertNotIn("sora", blob.lower())
            self.assertNotIn("client_token", blob.lower())
            self.assertNotIn("veo", blob.lower())
        self.assertIn("длительность", help_text.lower())
        self.assertNotIn("/admin", help_text)
        self.assertIn("/admin", admin_help)

    def test_compact_error_hides_api_key_name(self) -> None:
        msg = compact_generation_error("API_KEY_INVALID: check PROXYAPI_KEY")
        self.assertNotIn("PROXYAPI_KEY", msg)
        self.assertIn("недоступен", msg.lower())

    def test_compact_error_hides_connection_reset(self) -> None:
        raw = "('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))"
        msg = compact_generation_error(raw)
        self.assertNotIn("ConnectionResetError", msg)
        self.assertNotIn("104", msg)
        self.assertIn("сбоя связи", msg)

    def test_compact_error_recoverable_mentions_retry_without_charge(self) -> None:
        msg = compact_generation_error(
            "('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))",
            recoverable=True,
        )
        self.assertIn("Повторить", msg)
        self.assertIn("не спишутся", msg)

    def test_compact_error_refunded_network(self) -> None:
        msg = compact_generation_error(
            "ConnectionResetError(104, 'Connection reset by peer')",
            refunded=True,
        )
        self.assertIn("Кредиты возвращены", msg)

    def test_summary_helper(self) -> None:
        text = user_generation_summary(8, "720x1280", refs_count=2)
        self.assertEqual(
            text,
            "Длительность: 8 сек\nФормат: Вертикальное 9:16\nРеференс: 2 фото",
        )


if __name__ == "__main__":
    unittest.main()
