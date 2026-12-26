import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codex_rc.release_journal import inspect_switch, report_switch


class SwitchLogs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "state").mkdir()
        self.commit = "a" * 40
        self.log = self.root / "state/publish-events.log"
        self.event("started")
        self.tx = self.root / "publish-transaction.json"
        self.tx.write_text(json.dumps(dict(to=self.commit, phase="switching")))
        self.rows = [
            self.row(10, "INFO: Shutting down"),
            self.row(10, "INFO: Application shutdown complete."),
            self.row(11, "INFO: Started server process [11]"),
            self.row(11, "INFO: Application startup complete."),
        ]
        run = patch("codex_rc.release_journal.subprocess.run")
        self.run = run.start()
        self.addCleanup(run.stop)
        self.run.return_value.returncode = 0
        self.run.return_value.stderr = b""

    def row(self, pid, message, priority=6):
        return json.dumps(dict(_PID=str(pid), MESSAGE=message, PRIORITY=str(priority)))

    def event(self, result):
        with self.log.open("a") as stream:
            print(json.dumps(dict(commit=self.commit, kind="artifact", time=100, result=result)), file=stream)

    def inspect(self):
        self.run.return_value.stdout = "\n".join(self.rows).encode()
        result = inspect_switch(self.root, self.commit, 150)
        self.assertNotIn("private", json.dumps(result))
        return result

    def test_switch_and_recheck(self):
        self.assertEqual(self.inspect(), dict(result="clean", lines=4, diagnostics={}))
        command = self.run.call_args.args[0]
        self.assertIn("_SYSTEMD_USER_UNIT=codex-rc.service", command)
        self.assertIn("--since=@100", command)
        self.assertNotIn("LD_LIBRARY_PATH", self.run.call_args.kwargs["env"])
        self.tx.unlink()
        self.event("published")
        self.assertEqual(self.inspect()["result"], "clean")
        self.assertEqual(inspect_switch(self.root, self.commit, 800)["result"], "unverified")

    def test_diagnostics_are_counted_once(self):
        self.rows.insert(
            1, self.row(10, "ERROR: Cancel 0 running task(s), timeout graceful shutdown exceeded private")
        )
        self.rows.extend(
            [self.row(11, "WARNING Workspace read failed private status=409"), self.row(11, "private", 3)]
        )
        result = self.inspect()
        self.assertEqual(result["result"], "diagnostics")
        self.assertEqual(result["diagnostics"], {"shutdown_idle": 1, "workspace_conflict": 1, "other": 1})

    def test_target_read_pressure_is_distinct_from_other_warnings(self):
        self.rows.append(self.row(11, "WARNING Workspace read failed status=429 limit=target private"))
        self.assertEqual(self.inspect()["diagnostics"], {"workspace_limit_target": 1})

    def test_incomplete(self):
        rows = self.rows
        for self.rows in (
            [],
            rows[1:],
            rows[::-1],
            rows + rows,
            rows + ["private"],
            rows + [self.row(11, None)],
            rows + [self.row(11, "x")] * 497,
        ):
            self.assertEqual(self.inspect()["result"], "unverified")

    def test_unavailable(self):
        self.run.return_value.returncode = 1
        self.assertEqual(self.inspect()["result"], "unverified")
        self.run.side_effect = subprocess.TimeoutExpired("private", 5)
        self.assertEqual(self.inspect()["result"], "unverified")

    def test_unrelated(self):
        self.tx.write_text("{}")
        self.assertEqual(self.inspect()["result"], "unverified")
        self.tx.unlink()
        self.event("failed")
        self.assertEqual(self.inspect()["result"], "unverified")
        self.run.assert_not_called()

    def test_only_managed_probe_reports(self):
        (self.root / "web").mkdir()
        (self.root / "web/portable-release.json").write_text(json.dumps(dict(commit=self.commit)))
        self.run.return_value.stdout = "\n".join(self.rows).encode()
        with (
            patch("sys.frozen", True, create=True),
            patch("sys._MEIPASS", str(self.root), create=True),
            patch("sys.executable", str(self.root / "codex-rc")),
            patch.object(Path, "cwd", return_value=self.root),
            patch("time.time", return_value=150),
            patch("builtins.print") as output,
        ):
            report_switch()
            output.assert_not_called()
            with patch.dict("os.environ", CODEX_RC_CENTRAL_DIR=str(self.root / "state/central")):
                report_switch()
            self.assertEqual(output.call_args.args[0], "RC_SWITCH_LOG")
            self.assertEqual(json.loads(output.call_args.args[1])["result"], "clean")
