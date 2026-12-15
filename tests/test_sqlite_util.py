import multiprocessing
import shutil
import tempfile
import unittest
from pathlib import Path

from billing import add_credits, get_credits, init_billing
from sqlite_util import connect_sqlite


def _mp_add_credits(db_path: str, n: int) -> None:
    path = Path(db_path)
    init_billing(path)
    for _ in range(n):
        add_credits(path, "u1", 1, reason="mp")


class SqliteUtilTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.mkdtemp()
        self.db_path = Path(self.tmp_dir) / "test.db"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_wal_and_busy_timeout_enabled(self) -> None:
        conn = connect_sqlite(self.db_path)
        try:
            journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
            timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
            self.assertEqual(str(journal).lower(), "wal")
            self.assertGreaterEqual(int(timeout), 30000)
        finally:
            conn.close()

    def test_multiprocess_writes_do_not_lose_credits(self) -> None:
        init_billing(self.db_path)
        ctx = multiprocessing.get_context("spawn")
        procs = [
            ctx.Process(target=_mp_add_credits, args=(str(self.db_path), 25)),
            ctx.Process(target=_mp_add_credits, args=(str(self.db_path), 25)),
        ]
        for p in procs:
            p.start()
        for p in procs:
            p.join(timeout=30)
            self.assertEqual(p.exitcode, 0, f"writer exited with {p.exitcode}")
        self.assertEqual(get_credits(self.db_path, "u1", 0), 50)


if __name__ == "__main__":
    unittest.main()
