import os
import unittest
from unittest.mock import patch

import entrypoint


class EntrypointGunicornTests(unittest.TestCase):
    def test_default_bind_is_5000(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != "PORT"}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(entrypoint.gunicorn_bind_hostport(), "0.0.0.0:5000")

    def test_bind_uses_port_env(self) -> None:
        with patch.dict(os.environ, {"PORT": "8080"}):
            self.assertEqual(entrypoint.gunicorn_bind_hostport(), "0.0.0.0:8080")

    def test_empty_port_falls_back_to_5000(self) -> None:
        with patch.dict(os.environ, {"PORT": ""}):
            self.assertEqual(entrypoint.gunicorn_bind_hostport(), "0.0.0.0:5000")

    def test_invalid_port_raises(self) -> None:
        with patch.dict(os.environ, {"PORT": "abc"}):
            with self.assertRaises(RuntimeError):
                entrypoint.gunicorn_bind_hostport()

    def test_gunicorn_argv_includes_workers_and_bind(self) -> None:
        with patch.dict(os.environ, {"PORT": "1234", "GUNICORN_WORKERS": "2"}):
            argv = entrypoint.gunicorn_argv()
            self.assertEqual(argv[1:3], ["-m", "gunicorn"])
            self.assertIn("-w", argv)
            self.assertEqual(argv[argv.index("-w") + 1], "2")
            self.assertEqual(argv[argv.index("-b") + 1], "0.0.0.0:1234")
            self.assertEqual(argv[-1], "app:app")


if __name__ == "__main__":
    unittest.main()
