"""Only a complete and independently pinned report can satisfy the audit."""

from datetime import UTC, datetime
import json
from pathlib import Path
import runpy
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.build.artifacts import IncompleteAudit, receipt
from scripts.build.audit_receipt import audit_receipt, npm_counts, sha
from scripts.build.common import read


class AuditTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "audit.json"
        self.commit = "1" * 40
        self.locks = {"python": "2" * 64, "npm": "3" * 64}
        self.packages = {"": {}, "node_modules/example": {"dev": True}}
        self.runtime = {("example", "1.0")}
        self.policy = runpy.run_path(
            str(Path(__file__).resolve().parents[2] / "scripts/audit-dependencies.py")
        )
        self.data = {
            "format": 1,
            "commit": self.commit,
            "auditedAt": "2026-12-01T00:00:00Z",
            "python": {
                "exitCode": 0,
                "lockSha256": self.locks["python"],
                "report": {"dependencies": [{"name": "example", "version": "1.0", "vulns": []}]},
            },
            "npm": {
                "exitCode": 0,
                "lockSha256": self.locks["npm"],
                "omit": ["dev"],
                "report": {
                    "auditReportVersion": 2,
                    "vulnerabilities": {},
                    "metadata": {
                        "dependencies": npm_counts(self.packages),
                        "vulnerabilities": dict.fromkeys(
                            ("info", "low", "moderate", "high", "critical", "total"), 0
                        ),
                    },
                },
            },
        }

    def result(self, trusted=None):
        data = json.dumps(self.data).encode()
        self.file.write_bytes(data)
        result = audit_receipt(
            self.file,
            trusted or sha(data),
            self.commit,
            self.locks,
            self.policy,
            self.runtime,
            self.packages,
            datetime(2026, 12, 2, tzinfo=UTC),
        )
        return result["python"], result["npm"]

    def test_commit_time_digest_and_lock(self):
        self.assertEqual(self.result(), ("passed", "passed"))
        self.assertEqual(self.result("0" * 64), ("incomplete", "incomplete"))
        self.data["npm"]["lockSha256"] = "0" * 64
        self.assertEqual(self.result(), ("passed", "incomplete"))
        self.data["commit"] = "4" * 40
        self.assertEqual(self.result(), ("incomplete", "incomplete"))
        self.data.update(commit=self.commit, auditedAt="2026-12-03T00:00:00Z")
        self.assertEqual(self.result(), ("incomplete", "incomplete"))

    def test_failed_scans_are_distinct_from_missing_evidence(self):
        self.data["npm"]["exitCode"] = 1
        self.assertEqual(self.result(), ("passed", "failed"))
        self.data["python"]["report"]["dependencies"] = []
        self.assertEqual(self.result(), ("failed", "failed"))

    def test_only_explicit_incomplete_evidence_records_incomplete(self):
        for status, error in (
            ("incomplete", IncompleteAudit()),
            ("failed", subprocess.CalledProcessError(2, [])),
        ):
            task = SimpleNamespace(reports=self.file.parent, name=status, record=lambda **x: x)
            with self.assertRaises(type(error)), receipt(task):
                raise error
            record = read(self.file.parent / (status + ".json"))
            self.assertEqual((record["status"], record["exitCode"]), (status, 2))
