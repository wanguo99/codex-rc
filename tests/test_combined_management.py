"""Combined release management uses only the selected user's configuration and release tree."""

import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID

from codex_rc import cli
from codex_rc.auth import Auth
from codex_rc.combined import CombinedProfile
from codex_rc.central.config import initialize_private_directory
from codex_rc.central.repository import CentralRepository
from codex_rc.instance import instance_locks


class CombinedManagementTests(unittest.TestCase):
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

    def test_combined_profile_private_explicit_owner_and_paths(self):
        profile = cli.combined_profile_path()
        profile.parent.mkdir(parents=True)
        owner = UUID(int=1)
        profile.write_text(f'local="local.toml"\ncentral="central.toml"\nlocal_owner_user_id="{owner}"\n')
        profile.chmod(0o600)
        self.assertEqual(
            CombinedProfile.read(profile),
            CombinedProfile(profile.parent / "local.toml", profile.parent / "central.toml", owner),
        )
        profile.chmod(0o644)
        with self.assertRaises(ValueError):
            CombinedProfile.read(profile)
        profile.chmod(0o600)
        for contents in (
            'local="x"',
            'local="x"\ncentral="y"\nowner="fixture"',
            'local="x"\ncentral="y"\nlocal_owner_user_id=""',
        ):
            profile.write_text(contents)
            with self.assertRaises(ValueError):
                CombinedProfile.read(profile)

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
        root = cli.root_path("combined")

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
            return release

        one = build("one")
        private = self.root / "central"
        initialize_private_directory(private)
        central_db = private / "central.sqlite3"
        CentralRepository(central_db).bootstrap_admin("fixture-admin", "fixture-hash")
        local_db = self.root / "local.sqlite3"
        token = "fixture-backup-token-for-tests"
        Auth(token, local_db).close()
        profile_path = cli.combined_profile_path()
        profile_path.parent.mkdir(mode=0o700, parents=True)
        profile_path.write_text('local="local.toml"\ncentral="central.toml"\n')
        profile_path.chmod(0o600)
        for name in ("local", "central"):
            (profile_path.parent / (name + ".toml")).write_text('mode="' + name + '"\n')
        cert = self.root / "tls.crt"
        key = self.root / "tls.key"
        cert.write_text("fixture-certificate")
        key.write_text("fixture-key")
        key.chmod(0o600)
        self.enterContext(
            patch.object(
                cli,
                "combined_configs",
                return_value=(
                    SimpleNamespace(
                        session_db=local_db,
                        token=token,
                        auth_mode="token",
                        local_account=None,
                        tls_cert=cert,
                        tls_key=key,
                    ),
                    SimpleNamespace(database=central_db, ssh_hosts={}),
                ),
            )
        )
        ctl = self.enterContext(patch.object(cli, "systemctl"))
        self.enterContext(patch.object(cli, "verify_unit"))
        active = self.enterContext(patch.object(cli, "active", return_value=False))
        mode = ["--mode", "combined"]

        def install(verb):
            return cli.main([verb, *mode, "--source", str(source)])

        self.assertEqual(install("install"), 0)
        unit = cli.managed_unit("combined")
        self.assertIn("--mode combined --config", unit.read_text())
        self.assertIn(str(cli.combined_profile_path()), unit.read_text())
        self.assertEqual((root / "current").resolve(), one)
        self.assertNotEqual(root, cli.root_path("local"))
        self.assertFalse((unit.parent / cli.unit_name("local")).exists())
        ctl.assert_any_call("enable", "codex-rc-combined.service")
        active.return_value = True
        two = build("two")
        probe = self.enterContext(patch.object(cli, "wait_live", return_value=True))
        self.assertEqual(install("update"), 0)
        self.assertEqual((root / "current").resolve(), two)
        self.assertEqual((root / "previous").resolve(), one)
        build("broken")
        probe.side_effect = [False, True]
        self.assertEqual(install("update"), 1)
        self.assertEqual((root / "current").resolve(), two)
        self.assertEqual((root / "previous").resolve(), one)
        probe.side_effect = None
        self.assertEqual(cli.main(["rollback", *mode]), 0)
        self.assertEqual((root / "current").resolve(), one)
        self.assertEqual((root / "previous").resolve(), two)
        self.assertEqual(len(list((private / "combined-backups").glob("combined-*.rcb"))), 4)
        self.assertTrue((private / "combined-recovery.key").is_file())
