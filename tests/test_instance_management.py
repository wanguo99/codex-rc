"""Codex RC release management uses only the selected user's configuration and release tree."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from codex_rc import cli
from codex_rc.instance import instance_locks


class ReleaseManagementTests(unittest.TestCase):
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

    def test_source_deployment_verbs_are_retired(self):
        for action in ("install", "update", "rollback"):
            with self.subTest(action=action), self.assertRaises(SystemExit) as error:
                cli.main([action])
            self.assertEqual(error.exception.code, 2)
