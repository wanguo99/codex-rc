import io
import os
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from codex_rc import portable
from codex_rc.central.config import central_directory
from codex_rc.central.repository import CentralRepository
from codex_rc.platform import host


class PortableStartupTests(unittest.TestCase):
    def setUp(self):
        local = host.default_state_directory().parent.parent if sys.platform == "win32" else None
        if local is not None:
            local = local / "codex-rc-tests"
            host.ensure_private_directory(local, parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix="codex-rc-portable-", dir=local)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "state"
        env = {key: value for key, value in os.environ.items() if not key.startswith("CODEX_RC_")}
        env["CODEX_RC_CENTRAL_DIR"] = str(self.root)
        self.enterContext(patch.dict(os.environ, env, clear=True))

    def prepare(self, interactive=True):
        with host.lock_state_directories(self.root):
            return portable._prepare_instance(self.root, interactive)

    def test_noninteractive_first_run_and_readonly_check_leave_no_state(self):
        for options in ([], ["--check"]):
            with self.subTest(options=options):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
                    portable.main(options)
                self.assertEqual(result.exception.code, 2)
                self.assertFalse(self.root.exists())

    def test_listener_conflict_fails_before_creating_initial_materials(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
            blocker.bind(("127.0.0.1", 0))
            blocker.listen()
            port = blocker.getsockname()[1]
            with (
                patch.dict(os.environ, CODEX_RC_PORT=str(port)),
                patch("sys.stdin.isatty", return_value=True),
                patch("sys.stdout.isatty", return_value=True),
                redirect_stderr(io.StringIO()) as errors,
                self.assertRaises(SystemExit),
            ):
                portable.main([])
            self.assertIn(f"Cannot listen on 127.0.0.1:{port}", errors.getvalue())
            self.assertFalse((self.root / "central.sqlite3").exists())
            self.assertFalse((self.root / "session-key").exists())

    def test_interrupted_setup_reuses_keys_and_prints_the_initial_password_once(self):
        host.ensure_private_directory(self.root)
        with patch.object(portable, "_prepare_tls", side_effect=OSError("fixture interruption")):
            with self.assertRaisesRegex(OSError, "fixture interruption"):
                self.prepare()
        session_key = (self.root / "session-key").read_bytes()
        with redirect_stdout(io.StringIO()) as outputs:
            self.prepare()
            self.prepare(interactive=False)
        self.assertEqual(outputs.getvalue().count("Initial password for admin (shown once)"), 1)
        self.assertEqual((self.root / "session-key").read_bytes(), session_key)
        self.assertFalse((self.root / ".portable-init").exists())
        with CentralRepository.inspect(self.root / "central.sqlite3") as db:
            users = db.execute("SELECT username, must_change_password FROM users").fetchall()
        self.assertEqual([tuple(user) for user in users], [("admin", 1)])

    def test_failure_after_admin_commit_never_replaces_existing_credentials(self):
        def interrupt(text, *values, **options):
            if text.startswith("Initial password for admin"):
                raise OSError("fixture interruption before display")

        host.ensure_private_directory(self.root)
        with patch("builtins.print", side_effect=interrupt):
            with self.assertRaisesRegex(OSError, "before display"):
                self.prepare()
        with CentralRepository.inspect(self.root / "central.sqlite3") as db:
            original = db.execute("SELECT id FROM users").fetchall()
        with redirect_stdout(io.StringIO()) as output:
            self.prepare()
        self.assertIn("offline administrator recovery", output.getvalue())
        self.assertNotIn("Initial password for admin", output.getvalue())
        with CentralRepository.inspect(self.root / "central.sqlite3") as db:
            recovered = db.execute("SELECT id FROM users").fetchall()
        self.assertEqual(original, recovered)

    def test_default_toml_is_used_without_explicit_config_path(self):
        host.ensure_private_directory(self.root)
        (self.root / "central.toml").write_text("port = 26102\n", encoding="utf-8")
        with patch.object(portable, "check_tls"), patch.object(portable.CentralConfig, "from_env") as read:
            read.side_effect = lambda: (central_directory(), os.environ["CODEX_RC_PORT"])
            portable.main(["--check"])
            portable.check_tls.assert_called_once_with((self.root, "26102"), "central")
