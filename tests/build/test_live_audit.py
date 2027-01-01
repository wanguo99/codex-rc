"""Audit retries are limited to transport failures, never policy results."""

import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.build.artifacts import IncompleteAudit, receipt
from scripts.build.common import read
from scripts.build.testing import online


class LiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.task = SimpleNamespace(offline=False)
        self.command = "python -B scripts/audit-dependencies.py"
        self.report = self.work / "result/audit.json"
        for name in ("sys.stderr", "sys.stdout", "scripts.build.testing.time.sleep"):
            context = patch(name)
            context.start()
            self.addCleanup(context.stop)

    def responses(self, errors):
        def run(task, work, command, *, network, label):
            self.assertEqual((task, work, label, network), (self.task, self.work, "audit", True))
            self.assertIn(self.command, command)
            body = errors.pop(0)
            (work / "audit.log").write_text(body or "passed")
            if body:
                raise subprocess.CalledProcessError(1, ["audit"])

        return patch("scripts.build.testing.run", side_effect=run)

    def test_no_network_without_explicit_permission_offline(self):
        self.task.offline = True
        with patch.dict(os.environ, {}, clear=True), self.responses([]) as run:
            with self.assertRaises(IncompleteAudit):
                online(self.task, self.work, self.command)
            run.assert_not_called()

    def test_transient_failure_rechecks_full_scan(self):
        network = "requests.exceptions.SSLError: connection lost\njson.decoder.JSONDecodeError: missing"
        with self.responses([network, None]) as run:
            online(self.task, self.work, self.command)
            self.assertEqual(run.call_count, 2)
        self.assertEqual(read(self.report), dict(scanner="pip-audit", attempts=2, status="verified"))

    def test_rejected_reports_are_not_retried(self):
        for command, reason in (
            (self.command, "Python dependency audit failed"),
            (self.command, "Incomplete Python dependency audit"),
            ("npm --prefix frontend audit --omit=dev", "2 vulnerabilities"),
        ):
            self.command = command
            with self.responses([reason]) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    online(self.task, self.work, self.command)
                self.assertEqual(run.call_count, 1)
                self.assertEqual(read(self.report)["status"], "failed")

    def test_network_errors_remain_blocking(self):
        self.command = "npm --prefix frontend audit --omit=dev"
        with self.responses(["npm error code EAI_AGAIN"] * 3) as run:
            with self.assertRaises(IncompleteAudit):
                online(self.task, self.work, self.command)
            self.assertEqual(run.call_count, 3)
        self.assertEqual(read(self.report), dict(scanner="npm", attempts=3, status="unavailable"))

    def test_only_explicit_incomplete_evidence_records_incomplete(self):
        for status, error in (
            ("incomplete", IncompleteAudit()),
            ("failed", subprocess.CalledProcessError(2, [])),
        ):
            task = SimpleNamespace(reports=self.work, name=status, record=lambda **x: x)
            with self.assertRaises(type(error)), receipt(task):
                raise error
            record = read(self.work / (status + ".json"))
            self.assertEqual((record["status"], record["exitCode"]), (status, 2))
