"""Exercise worker maintenance in a synthetic private deployment without systemd."""

import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
INSTALL = runpy.run_path(str(ROOT / "scripts/install-github-update.py"))
STATE = runpy.run_path(str(ROOT / "backend/codex_rc/server/update_state.py"))
PUBLISH = runpy.run_path(str(ROOT / "scripts/publish-central.py"))


class RefreshWorkerTests(unittest.TestCase):
    def setUp(self):
        if not os.geteuid():
            self.skipTest("Worker refresh requires a non-root owner")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bin = self.root / "bin"
        self.updates = self.root / "state/central/updates"
        for directory in ("bin", "config", "state", "state/central", "state/central/updates"):
            (self.root / directory).mkdir(mode=0o700)
        self.key = self.root / "config/github-public.pem"
        INSTALL["put"](self.key, (ROOT / "scripts/github-release.pub").read_bytes())
        self.sources = [
            ROOT / "backend/codex_rc/server/web_identity.py",
            ROOT / "backend/codex_rc/server/update_state.py",
            ROOT / "scripts/binary-release.py",
            ROOT / "scripts/publish-central.py",
            ROOT / "scripts/github-update.py",
        ]
        for source in self.sources:
            INSTALL["put"](self.bin / source.name, b"old worker")
        for name, content in {
            "policy.json": dict(
                channel="preview", admins=["a", "b"], localPublisher="fixture", policyVersion=2
            ),
            "managed-settings.json": dict(
                period="weekly",
                strategy="auto",
                channel="preview",
                owner="a",
                revision="saved",
                source="local",
            ),
            "automatic-attempt.json": dict(revision="saved", manifest="previous"),
            "job.json": dict(state="completed", id="old"),
            "cache.json": dict(latest="0.0.6", installable=True),
        }.items():
            STATE["write"](self.updates, name, content)
        self.enterContext(patch("os.umask"))
        self.enterContext(patch("sys.stderr"))
        original_run = subprocess.run

        def run(command, **kwargs):
            self.assertEqual(command[0], "/usr/bin/openssl")
            return original_run(command, **kwargs)

        self.enterContext(patch("subprocess.run", run))
        self.enterContext(patch.object(Path, "home", return_value=self.root))

    def refresh(self, *options):
        with patch("sys.argv", ["install", "--root", str(self.root), "--refresh-worker", *options]):
            INSTALL["main"]()

    def assert_unchanged(self):
        for source in self.sources:
            self.assertEqual((self.bin / source.name).read_bytes(), b"old worker")
        self.assertTrue(STATE["read"](self.updates, "cache.json")["installable"])

    def test_refresh_keeps_enrollment_and_automatic_authorization(self):
        kept = [self.key, *(p for p in self.updates.glob("*.json") if p.name != "cache.json")]
        before = {path: (path.stat().st_ino, path.read_bytes()) for path in kept}
        self.refresh()
        self.assertEqual(before, {path: (path.stat().st_ino, path.read_bytes()) for path in kept})
        self.assertEqual(json.loads((self.updates / "cache.json").read_text()), {})
        self.assertFalse((self.root / ".config").exists())
        for source in self.sources:
            target = self.bin / source.name
            self.assertEqual(target.read_bytes(), source.read_bytes())
            self.assertEqual(
                target.stat().st_mode & 0o777, 0o700 if source.parent.name == "scripts" else 0o600
            )
        installed = runpy.run_path(str(self.bin / "github-update.py"))
        self.assertEqual(installed["S"]["preferences"](self.updates, True)["strategy"], "auto")

    def test_cannot_change_trust_channel_or_admins(self):
        for option in ("--public-key", "--channel", "--local-publisher", "--admin"):
            with self.subTest(option=option), self.assertRaises(SystemExit):
                self.refresh(option, "stable")
        self.assert_unchanged()

    def test_refresh_preserves_schedule_and_registry_backoff_without_auto_install(self):
        now = time.time()
        schedule = dict(
            channel="preview",
            period="weekly",
            checkedAt=now - 120,
            nextCheck=now + 7200,
            retryAt=now + 3600,
            currentCommit="a" * 40,
        )
        STATE["write"](
            self.updates,
            "cache.json",
            dict(
                schedule,
                latest="0.0.6",
                installable=True,
                requiresRefresh=True,
                manifestHash="old",
            ),
        )
        self.refresh()
        self.assertEqual(STATE["read"](self.updates, "cache.json"), schedule)
        worker = runpy.run_path(str(self.bin / "github-update.py"))
        with patch.dict(worker["P"], package_info=self.fail):
            worker["tick"](self.root)
        self.assertEqual(STATE["read"](self.updates, "job.json")["state"], "completed")

    def test_requires_owner_private_deployment_and_enrollment(self):
        for uid in (0, os.geteuid() + 1):
            with patch("os.geteuid", return_value=uid), self.assertRaises(SystemExit):
                self.refresh()
        for unsafe in (self.bin, self.updates, self.key):
            mode = unsafe.stat().st_mode & 0o777
            unsafe.chmod(mode | 0o022)
            with self.subTest(unsafe=unsafe.name), self.assertRaises(SystemExit):
                self.refresh()
            unsafe.chmod(mode)
        (self.updates / "policy.json").unlink()
        with self.assertRaises(SystemExit):
            self.refresh()
        self.assert_unchanged()

    def test_missing_or_linked_worker_never_replaces_any_script(self):
        entry = self.bin / "github-update.py"
        original = self.root / "saved-entry"
        entry.rename(original)
        with self.assertRaises(SystemExit):
            self.refresh()
        entry.symlink_to(original)
        with self.assertRaises(SystemExit):
            self.refresh()
        self.assertTrue(entry.is_symlink())
        self.assert_unchanged()

    def test_in_flight_work_and_unresolved_switch_prevent_refresh(self):
        for lock in (STATE["locked"](self.updates), PUBLISH["release_lock"](self.root)):
            with lock, self.assertRaises(BlockingIOError):
                self.refresh()
        for phase in STATE["ACTIVE"]:
            STATE["write"](self.updates, "job.json", dict(state=phase))
            with self.subTest(phase=phase), self.assertRaises(SystemExit):
                self.refresh()
            self.assertEqual(STATE["read"](self.updates, "job.json"), dict(state=phase))
        STATE["write"](self.updates, "job.json", {})
        (self.root / "publish-transaction.json").write_text("{}")
        with self.assertRaisesRegex(RuntimeError, "Unresolved"):
            self.refresh()
        self.assert_unchanged()

    def test_partial_install_failure_restores_previous_scripts(self):
        replace = os.replace

        def interrupt(src, dst):
            if Path(dst) == self.bin / "github-update.py":
                raise OSError("synthetic replace failure")
            replace(src, dst)

        with patch("os.replace", interrupt), self.assertRaisesRegex(OSError, "synthetic"):
            self.refresh()
        self.assert_unchanged()
