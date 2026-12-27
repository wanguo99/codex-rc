"""Successful frozen entry points and the bundler must have silent stderr."""

import hashlib
import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

probe = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/build-platform-probe.py"))


class BuildDiagnosticsTests(unittest.TestCase):
    def test_linux_binary_excludes_image_math_and_native_extension(self):
        modules = {"PIL.Image": None}
        archive = SimpleNamespace(
            toc={"PIL/_imaging.cpython-313.so": None},
            open_embedded_archive=lambda name: SimpleNamespace(toc=modules),
        )
        probe["reject_image_math"](archive)
        for toc, name in (
            (modules, "PIL.ImageMath"),
            (archive.toc, "PIL/_imagingmath.cpython-313-x86_64-linux-gnu.so"),
        ):
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, "ImageMath"):
                toc[name] = None
                probe["reject_image_math"](archive)
            del toc[name]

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

    def test_packaged_predecessor_only_allows_its_exact_build_stamp(self):
        smoke = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/portable-bundle-smoke.py"))
        verify = smoke["verify_packaged_predecessor"]
        commit = "a" * 40
        stamp = f'<meta name="codex-rc-build" content="{commit}">\n'.encode()
        html = b"<head>" + stamp + b"</head>"
        manifest = {
            "previousCommit": commit,
            "previousIndexSha256": hashlib.sha256(b"<head></head>").hexdigest(),
        }
        previous = {"commit": commit, "currentIndexSha256": hashlib.sha256(html).hexdigest()}
        verify(html, previous, manifest)
        for field in previous:
            with self.subTest(field=field), self.assertRaises(AssertionError):
                verify(html, previous | {field: "b" * len(previous[field])}, manifest)
        for changed in (html + b" ", html.replace(stamp, stamp * 2), html.replace(b"a" * 40, b"b" * 40)):
            with self.subTest(changed=changed), self.assertRaises(AssertionError):
                verify(
                    changed, previous | {"currentIndexSha256": hashlib.sha256(changed).hexdigest()}, manifest
                )

    def test_candidate_maintenance_detects_successful_stderr(self):
        smoke = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/portable-bundle-smoke.py"))
        with self.assertRaisesRegex(RuntimeError, "Unexpected stderr"):
            smoke["candidate_command"](
                [sys.executable, "-c", "import sys; print('diagnostic', file=sys.stderr)"],
                capture_output=True,
                check=True,
            )

    def test_service_diagnostics_never_disclose_console(self):
        smoke = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/portable-bundle-smoke.py"))
        check = smoke["check_service_log"]
        complete = "INFO: Application shutdown complete.\n"
        check(complete)
        for line in (
            "\x1b[31mERROR\x1b[0m: timeout",
            "WARNING:root: shutdown incomplete",
            "library.py:13: CryptographyDeprecationWarning: DSA",
            "Traceback (most recent call last):",
            "[PYI-123:ERROR] aborted",
        ):
            with self.subTest(line=line), self.assertRaises(RuntimeError) as caught:
                check("Initial password for admin (shown once): secret\n" + line + "\n" + complete)
            self.assertNotIn("secret", str(caught.exception))
        with self.assertRaises(RuntimeError):
            check("INFO: starting")
