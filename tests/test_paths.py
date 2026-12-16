import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import paths


_PATH_ENVS = (
    "DATA_DIR",
    "RAILWAY_VOLUME_MOUNT_PATH",
    "BILLING_DB_PATH",
    "CREDITS_DB_PATH",
    "WEB_TASKS_DB_PATH",
    "WEB_OUTPUT_DIR",
    "TELEGRAM_INPUT_REF_DIR",
    "TELEGRAM_JOBS_DB_PATH",
)


def _env_without_path_vars(**overrides: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _PATH_ENVS}
    env.update(overrides)
    return env


class DataPathTests(unittest.TestCase):
    def test_local_defaults_without_data_dir(self) -> None:
        with patch.dict(os.environ, _env_without_path_vars(), clear=True):
            self.assertIsNone(paths.persistent_data_dir())
            self.assertEqual(paths.billing_db_path(), paths.BASE_DIR / "billing.db")
            self.assertEqual(paths.web_tasks_db_path(), paths.BASE_DIR / "web_tasks.db")
            self.assertEqual(paths.web_output_dir(), paths.BASE_DIR / "web_videos")
            self.assertEqual(
                paths.telegram_input_ref_dir(),
                paths.BASE_DIR / "telegram_input_refs",
            )
            self.assertEqual(
                paths.telegram_jobs_db_path(),
                paths.BASE_DIR / "telegram_jobs.db",
            )

    def test_data_dir_sets_defaults_under_mount(self) -> None:
        with patch.dict(os.environ, _env_without_path_vars(DATA_DIR="/data"), clear=True):
            self.assertEqual(paths.persistent_data_dir(), Path("/data"))
            self.assertEqual(paths.billing_db_path(), Path("/data/billing.db"))
            self.assertEqual(paths.web_tasks_db_path(), Path("/data/web_tasks.db"))
            self.assertEqual(paths.web_output_dir(), Path("/data/web_videos"))
            self.assertEqual(
                paths.telegram_input_ref_dir(),
                Path("/data/telegram_input_refs"),
            )
            self.assertEqual(paths.telegram_jobs_db_path(), Path("/data/telegram_jobs.db"))

    def test_railway_volume_mount_path_is_fallback_data_dir(self) -> None:
        with patch.dict(
            os.environ,
            _env_without_path_vars(RAILWAY_VOLUME_MOUNT_PATH="/data"),
            clear=True,
        ):
            self.assertEqual(paths.persistent_data_dir(), Path("/data"))
            self.assertEqual(paths.billing_db_path(), Path("/data/billing.db"))

    def test_data_dir_wins_over_railway_mount(self) -> None:
        with patch.dict(
            os.environ,
            _env_without_path_vars(
                DATA_DIR="/custom",
                RAILWAY_VOLUME_MOUNT_PATH="/data",
            ),
            clear=True,
        ):
            self.assertEqual(paths.persistent_data_dir(), Path("/custom"))
            self.assertEqual(paths.billing_db_path(), Path("/custom/billing.db"))

    def test_explicit_paths_win_over_data_dir(self) -> None:
        with patch.dict(
            os.environ,
            _env_without_path_vars(
                DATA_DIR="/data",
                BILLING_DB_PATH="/tmp/billing.db",
                WEB_TASKS_DB_PATH="/tmp/tasks.db",
                WEB_OUTPUT_DIR="/tmp/videos",
                TELEGRAM_INPUT_REF_DIR="/tmp/refs",
                TELEGRAM_JOBS_DB_PATH="/tmp/jobs.db",
            ),
            clear=True,
        ):
            self.assertEqual(paths.billing_db_path(), Path("/tmp/billing.db"))
            self.assertEqual(paths.web_tasks_db_path(), Path("/tmp/tasks.db"))
            self.assertEqual(paths.web_output_dir(), Path("/tmp/videos"))
            self.assertEqual(paths.telegram_input_ref_dir(), Path("/tmp/refs"))
            self.assertEqual(paths.telegram_jobs_db_path(), Path("/tmp/jobs.db"))

    def test_legacy_credits_db_path_fallback(self) -> None:
        with patch.dict(
            os.environ,
            _env_without_path_vars(CREDITS_DB_PATH="/legacy/credits.db"),
            clear=True,
        ):
            self.assertEqual(paths.billing_db_path(), Path("/legacy/credits.db"))

    def test_ensure_persistent_data_dir_creates_mount(self) -> None:
        tmp = tempfile.mkdtemp()
        mount = str(Path(tmp) / "volume")
        with patch.dict(os.environ, _env_without_path_vars(DATA_DIR=mount), clear=True):
            created = paths.ensure_persistent_data_dir()
            self.assertEqual(created, Path(mount))
            self.assertTrue(Path(mount).is_dir())


if __name__ == "__main__":
    unittest.main()
