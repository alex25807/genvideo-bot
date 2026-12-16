import tempfile
import unittest
from pathlib import Path

from telegram_jobs import get_job, init_jobs, is_recoverable, save_job


class TelegramJobsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "jobs.db"
        init_jobs(self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_save_and_resume_completed_download(self) -> None:
        save_job(
            self.db,
            42,
            video_id="job-abc",
            provider="veo",
            prompt="кот",
            seconds=4,
            model="google/veo-3.1-fast",
            size="1280x720",
            status="download_failed",
            charged_credits=1,
            credits_refunded=False,
        )
        record = get_job(self.db, 42)
        self.assertIsNotNone(record)
        self.assertEqual(record["video_id"], "job-abc")
        self.assertTrue(is_recoverable(record))
        self.assertEqual(record["prompt"], "кот")
        self.assertFalse(record["credits_refunded"])

    def test_sent_job_is_not_recoverable(self) -> None:
        save_job(self.db, 7, video_id="job-1", status="sent", prompt="x")
        self.assertFalse(is_recoverable(get_job(self.db, 7)))

    def test_failed_without_video_id_is_not_recoverable(self) -> None:
        save_job(self.db, 8, video_id="", status="failed", prompt="x")
        self.assertFalse(is_recoverable(get_job(self.db, 8)))


if __name__ == "__main__":
    unittest.main()
