"""Successful frozen entry points and the bundler must have silent stderr."""

import runpy
import subprocess
import sys
import unittest
from pathlib import Path

probe = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/build-platform-probe.py"))


class BuildDiagnosticsTests(unittest.TestCase):
    def test_import_ssh_without_deprecations(self):
        subprocess.run([sys.executable, "-W", "error", "-c", "import asyncssh"], check=True)

    def test_even_successful_commands_must_not_warn(self):
        result = subprocess.CompletedProcess(["fixture"], 0, b"ok", b"unexpected diagnostic")
        with self.assertRaisesRegex(RuntimeError, "unexpected diagnostic"):
            probe["require_clean"](result)

    def test_failed_commands_preserve_exit_status(self):
        result = subprocess.CompletedProcess(["fixture"], 12, b"", b"")
        with self.assertRaises(subprocess.CalledProcessError) as error:
            probe["require_clean"](result)
        self.assertEqual(error.exception.returncode, 12)

    def test_clean_command(self):
        probe["require_clean"](subprocess.CompletedProcess(["fixture"], 0, b"ok", b""))

    def test_candidate_maintenance_detects_successful_stderr(self):
        smoke = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/portable-bundle-smoke.py"))
        with self.assertRaisesRegex(RuntimeError, "Unexpected stderr"):
            smoke["candidate_command"](
                [sys.executable, "-c", "import sys; print('diagnostic', file=sys.stderr)"],
                capture_output=True,
                check=True,
            )
