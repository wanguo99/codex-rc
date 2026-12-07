"""Central release management uses only the selected user's configuration and release tree."""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from codex_rc import cli
from codex_rc.central.config import initialize_private_directory
from codex_rc.central.repository import CentralRepository
from codex_rc.instance import instance_locks


class CentralManagementTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "HOME": str(self.root),
                    "XDG_CONFIG_HOME": str(self.root / "config"),
                    "XDG_DATA_HOME": str(self.root / "data"),
                },
                clear=True,
            )
        )

    def test_shared_directories_alias_and_partial_acquisition(self):
        directories = [self.root / name for name in ("a", "b")]
        for directory in directories:
            directory.mkdir()
        a, b = [d / "fixture.sqlite3" for d in directories]
        alias = self.root / "alias"
        alias.symlink_to(b.parent, target_is_directory=True)
        with instance_locks(b, alias / b.name):
            with self.assertRaisesRegex(ValueError, "Another Codex RC"), instance_locks(a, b):
                self.fail("second instance acquired shared state")
            with instance_locks(a):
                self.assertFalse(a.exists())
        with instance_locks(b, a):
            self.assertFalse(b.exists())

    def test_installed_release_update_failure_and_rollback(self):
        # Supply already-built immutable releases. The HTTP/process rehearsal exercises real startup.
        source = self.root / "repository"
        source.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()

        git("init", "--quiet")
        root = cli.root_path("central")

        def build(name):
            git(
                "-c",
                "user.name=fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "commit",
                "--allow-empty",
                "-qm",
                name,
            )
            commit = git("rev-parse", "HEAD")
            release = root / "releases" / commit[:12]
            release.mkdir(parents=True)
            (release / ".ready").write_text(commit + "\n")
            assets = release / "frontend/dist/assets"
            assets.mkdir(parents=True)
            (assets.parent / "index.html").write_text(name)
            (assets / f"chunk-{commit[:8]}.js").write_text(name)
            (assets / "boot.js").write_text(name)
            return release

        one = build("one")
        private = self.root / "central"
        initialize_private_directory(private)
        central_db = private / "central.sqlite3"
        CentralRepository(central_db).bootstrap_admin("fixture-admin", "fixture-hash")
        os.environ["CODEX_RC_CENTRAL_DIR"] = str(private)
        ctl = self.enterContext(patch.object(cli, "systemctl"))
        self.enterContext(patch.object(cli, "verify_unit"))
        active = self.enterContext(patch.object(cli, "active", return_value=False))
        mode = ["--mode", "central"]

        def install(verb):
            return cli.main([verb, *mode, "--source", str(source)])

        self.assertEqual(install("install"), 0)
        unit = cli.managed_unit("central")
        self.assertIn("--mode central", unit.read_text())
        self.assertEqual((root / "current").resolve(), one)
        ctl.assert_any_call("enable", "codex-rc-central.service")
        active.return_value = True
        two = build("two")
        probe = self.enterContext(patch.object(cli, "wait_live", return_value=True))
        self.assertEqual(install("update"), 0)
        self.assertEqual((root / "current").resolve(), two)
        self.assertEqual((root / "previous").resolve(), one)
        retained = two / "frontend/dist/assets" / f"chunk-{one.name[:8]}.js"
        self.assertEqual(retained.read_text(), "one")
        self.assertEqual((two / "frontend/dist/assets/boot.js").read_text(), "two")
        self.assertTrue((two / "frontend/.static-asset-retention.json").is_file())
        build("broken")
        probe.side_effect = [False, True]
        self.assertEqual(install("update"), 1)
        self.assertEqual((root / "current").resolve(), two)
        self.assertEqual((root / "previous").resolve(), one)
        probe.side_effect = None
        self.assertEqual(cli.main(["rollback", *mode]), 0)
        self.assertEqual((root / "current").resolve(), one)
        self.assertEqual((root / "previous").resolve(), two)
        self.assertEqual(len(list((private / "backups").glob("central-*"))), 4)
        self.assertTrue((private / "backup-key").is_file())
