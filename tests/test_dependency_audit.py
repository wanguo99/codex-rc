import io
import json
import runpy
import subprocess
import unittest
from contextlib import redirect_stderr
from datetime import date
from pathlib import Path

verify = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/audit-dependencies.py"))["verify"]


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.finding = {"id": "CVE-2026-137940", "fix_versions": []}
        self.pillow = {"name": "pillow", "version": "13.0.0", "vulns": [self.finding]}
        self.other = {"name": "example", "version": "1", "vulns": []}

    def check(self, code=1, today=date(2026, 12, 27)):
        deps = [self.pillow, self.other]
        result = subprocess.CompletedProcess([], code, json.dumps({"dependencies": deps}))
        with redirect_stderr(io.StringIO()) as log:
            verify(result, {(d["name"], d["version"]) for d in deps}, today)
        return log.getvalue()

    def test_only_unfixed_advisory_before_deadline_is_warned(self):
        self.assertIn("::warning::Pillow 13.0.0 CVE-2026-137940", self.check())
        with self.assertRaises(ValueError):
            self.check(today=date(2027, 1, 15))
        self.finding["fix_versions"] = ["13.1.0"]
        with self.assertRaises(ValueError):
            self.check()
        self.pillow["vulns"] = []
        self.assertEqual(self.check(code=0, today=date(2027, 1, 15)), "")

    def test_other_findings_and_version_changes_fail_closed(self):
        self.other["vulns"] = [self.finding]
        with self.assertRaises(ValueError):
            self.check()
        self.other["vulns"] = []
        self.pillow["version"] = "13.0.1"
        with self.assertRaises(ValueError):
            self.check()
        self.pillow["version"] = "13.0.0"
        self.finding["id"] = "OTHER"
        with self.assertRaises(ValueError):
            self.check()

    def test_failed_or_incomplete_scans_are_not_exempt(self):
        for code in (0, 2):
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.check(code=code)
        self.other["skip_reason"] = "unavailable"
        with self.assertRaises(ValueError):
            self.check()
        for raw in ("", json.dumps({"dependencies": [self.pillow]})):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                verify(
                    subprocess.CompletedProcess([], 1, raw),
                    {("pillow", "13.0.0"), ("example", "1")},
                    date(2026, 12, 27),
                )
