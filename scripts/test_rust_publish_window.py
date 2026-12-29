"""F24-078. Synthetic Rust lifecycle, simulated journalctl only."""

from contextlib import chdir, redirect_stdout
import io
import json
import os
import subprocess
import unittest
from unittest.mock import Mock, patch

import rust_publish_window as window
from test_rust_publish_source import fixture


class SwitchWindow(unittest.TestCase):
    def setUp(self):
        self.root = fixture(self)
        self.state = self.root / "state/central"
        self.state.mkdir(mode=0o700, parents=True)
        self.executable = self.root / "codex-rc"
        self.executable.write_bytes(b"synthetic, never executed")
        self.executable.chmod(0o700)
        self.sha = "a" * 40
        self.info = dict(
            commit=self.sha,
            rustCommit=self.sha,
            webCommit=self.sha,
            os="linux",
            arch="x86_64",
            buildProfile="update",
        )
        self.log = self.root / "state/publish-events.log"
        self.event()
        self.tx = self.root / "publish-transaction.json"
        self.tx.write_text(json.dumps(dict(to=self.sha, phase="switching")))
        self.tx.chmod(0o600)
        self.rows = [
            self.row(11, "Application shutdown complete."),
            self.row(12, "HTTPS certificate SHA-256: " + "e" * 64),
            self.row(12, "Codex RC is available at https://127.0.0.1:6202/login"),
        ]
        self.runner = Mock(return_value=subprocess.CompletedProcess([], 0, b"", b""))
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(chdir(self.root))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("Real journal is forbidden")))

    def event(self, result="started", **change):
        obj = dict(commit=self.sha, time=100, kind="artifact", result=result, caller="private") | change
        with self.log.open("a") as stream:
            print(json.dumps(obj), file=stream)
        self.log.chmod(0o600)

    def row(self, pid, message, priority=6):
        return dict(
            _PID=str(pid),
            _UID=str(os.geteuid()),
            _SYSTEMD_USER_UNIT=window.UNIT,
            MESSAGE=message,
            PRIORITY=str(priority),
        ) | {"__CURSOR": f"private-{pid}-{message}", "__REALTIME_TIMESTAMP": "110000000"}

    def check(self, rows=None, **overrides):
        rows = self.rows if rows is None else rows
        self.runner.return_value.stdout = b"\n".join(
            json.dumps(row).encode() if isinstance(row, dict) else row for row in rows
        )
        opts = dict(
            root=self.root,
            executable=self.executable,
            state=self.state,
            package=self.info,
            pid=12,
            now=150,
            run=self.runner,
        )
        result = window.report_switch(**(opts | overrides))
        text = self.stdout.getvalue()
        for secret in ("private", "127.0.0.1", "https", "e" * 64, self.sha, str(self.root), "MESSAGE"):
            self.assertNotIn(secret, text)
        return result

    def test_clean_rust_switch_and_completed_recheck(self):
        self.assertEqual(self.check(), dict(result="clean", lines=3, diagnostics={}))
        self.assertTrue(self.stdout.getvalue().startswith("RC_SWITCH_LOG "))
        command = self.runner.call_args.args[0]
        self.assertTrue(
            {
                "/usr/bin/journalctl",
                "--boot",
                "--since=@100",
                "--until=@151",
                "--lines=501",
                "_SYSTEMD_USER_UNIT=codex-rc-rust.service",
                f"_UID={os.geteuid()}",
            }.issubset(command)
        )
        self.assertEqual(self.runner.call_args.kwargs["timeout"], 5)
        env = self.runner.call_args.kwargs["env"]
        self.assertEqual(env["PATH"], "/usr/bin:/bin")
        self.assertNotIn("LD_LIBRARY_PATH", env)
        for key in ("TMPDIR", "TEMP", "TMP", "HOME", "XDG_CACHE_HOME"):
            self.assertEqual(env[key], os.environ["TMPDIR"])
        self.tx.unlink()
        self.event("published", time=120)
        self.assertEqual(self.check(now=720)["result"], "clean")
        self.assertEqual(self.check(now=721)["stage"], "publication")

    def test_dual_listener_and_duplicate_cursor(self):
        foreign = self.rows[0] | {"_SYSTEMD_USER_UNIT": "codex-rc.service"}
        self.assertEqual(self.check([foreign, *self.rows[1:]])["stage"], "records")
        ready = self.row(12, "Codex RC is available at https://192.0.2.4:6202/login")
        self.assertEqual(self.check(self.rows + [ready, ready])["lines"], 4)
        for bad in (ready | {"MESSAGE": "private"}, ready | {"__CURSOR": "extra"}):
            self.assertEqual(self.check(self.rows + [ready, bad])["stage"], "records")

    def test_pressure_and_warnings_are_counted_once(self):
        rows = self.rows + [
            self.row(11, "HTTPS shutdown grace period elapsed"),
            self.row(11, "ERROR: Cancel 0 running task(s), timeout graceful shutdown exceeded private", 3),
            self.row(12, "Workspace read failed view=threads status=409 private"),
            self.row(12, "Workspace read failed view=threads status=503 reason=timeout private"),
            self.row(12, "WARNING ConnectionClosedError private", 3),
            self.row(12, "DeprecationWarning private"),
            self.row(12, "private", 4),
        ]
        for limit in window.LIMITS:
            row = self.row(12, f"Workspace read failed view=item status=429 limit={limit} request_id=private")
            rows.extend([row, row])
        self.assertEqual(
            self.check(rows)["diagnostics"],
            {
                "shutdown_timeout": 1,
                "shutdown_idle": 1,
                "workspace_conflict": 1,
                "workspace_unavailable": 1,
                "websocket": 1,
                "deprecation": 1,
                "other": 1,
                **{"workspace_limit_" + limit: 1 for limit in window.LIMITS},
            },
        )

    def test_incomplete_wrong_scope_or_invalid_records(self):
        for changes in (
            {"PRIORITY": "9"},
            {"_PID": "0"},
            {"_PID": "11"},
            {"_UID": "0"},
            {"_SYSTEMD_USER_UNIT": "other"},
            {"__REALTIME_TIMESTAMP": "99000000"},
            {"__REALTIME_TIMESTAMP": "151000000"},
            {"MESSAGE": None},
            {"MESSAGE": "private"},
            {"__CURSOR": ""},
        ):
            with self.subTest(changes=changes):
                result = self.check([*self.rows[:-1], self.rows[-1] | changes])
                self.assertEqual(result, dict(result="unverified", stage="records"))
        for rows in (
            self.rows[1:],
            self.rows[:-1],
            self.rows[::-1],
            self.rows[::2],
            self.rows + [b"private"],
            self.rows + [b'{"MESSAGE":1,"MESSAGE":2}'],
            self.rows + [self.rows[0] | {"__CURSOR": "repeat"}],
        ):
            self.assertEqual(self.check(rows)["result"], "unverified")
        self.assertEqual(self.check(pid=13)["result"], "unverified")

    def test_500_record_limit_applies_before_deduplication(self):
        full = self.rows + [self.row(12, f"ok {n}") for n in range(497)]
        self.assertEqual(self.check(full), dict(result="clean", lines=500, diagnostics={}))
        self.assertEqual(self.check(full + full[-1:]), dict(result="unverified", stage="overflow"))

    def test_no_records_failure_timeout_and_access_denied(self):
        self.assertEqual(self.check([])["stage"], "journal")
        self.runner.return_value.stderr = b"private"
        self.assertEqual(self.check()["stage"], "journal")
        self.runner.return_value.stderr = b""
        self.runner.return_value.returncode = 1
        self.assertEqual(self.check()["stage"], "journal")
        for exc in (subprocess.TimeoutExpired("private", 5), PermissionError("private")):
            self.runner.side_effect = exc
            self.assertEqual(self.check(), dict(result="unverified", stage="journal"))

    def test_unrelated_or_stale_publication_never_reads_journal(self):
        for change in ({"to": "b" * 40}, {"phase": "prepared"}, {"phase": "rollback"}):
            self.tx.write_text(json.dumps(dict(to=self.sha, phase="switching") | change))
            self.assertEqual(self.check()["stage"], "publication")
        self.tx.unlink()
        for change in (
            {"kind": "migration"},
            {"result": "failed"},
            {"caller": "different"},
            {"time": 99},
            {"commit": "b" * 40},
            {"time": True},
            {"time": 151},
        ):
            self.log.unlink()
            self.event()
            self.event(**(dict(result="published") | change))
            self.assertEqual(self.check()["stage"], "publication")
        self.log.unlink()
        self.log.symlink_to(self.root / "missing")
        self.assertEqual(self.check()["stage"], "publication")
        self.runner.assert_not_called()

    def test_transaction_changed_during_journal_query(self):
        def advance(*args, **kwargs):
            self.tx.unlink()
            self.event("failed")
            return self.runner.return_value

        self.runner.side_effect = advance
        self.assertEqual(self.check(), dict(result="unverified", stage="publication"))

    def test_non_managed_probe_is_silent(self):
        for change in (
            dict(executable=self.root / "other"),
            dict(state=self.root / "state"),
            dict(package=None),
            dict(package=self.info | {"webCommit": "b" * 40}),
            dict(package=self.info | {"buildProfile": "dev"}),
            dict(package=self.info | {"arch": "aarch64"}),
        ):
            self.assertIsNone(self.check(**change))
        with chdir(self.state):
            self.assertIsNone(self.check())
        self.executable.chmod(0o755)
        self.assertIsNone(self.check())
        self.runner.assert_not_called()
        self.assertEqual(self.stdout.getvalue(), "")

    def test_executable_replaced_during_read_is_unverified(self):
        def change(*args, **kwargs):
            self.executable.unlink()
            self.executable.write_bytes(b"other")
            self.executable.chmod(0o700)
            return self.runner.return_value

        self.runner.side_effect = change
        self.assertEqual(self.check(), dict(result="unverified", stage="runtime"))

    def test_only_bounded_recent_complete_event_tail_is_used(self):
        self.log.write_bytes(b"private" * 1800 + b"\n")
        self.event()
        self.assertEqual(self.check()["result"], "clean")
        self.assertEqual(self.check(now=701)["stage"], "publication")
        with self.log.open("ab") as log:
            log.write(b"private")
        self.assertEqual(self.check()["stage"], "publication")
        self.assertEqual(self.runner.call_count, 1)


if __name__ == "__main__":
    unittest.main()
