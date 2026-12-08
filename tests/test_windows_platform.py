import os
import socket
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


if sys.platform == "win32":
    import ntsecuritycon
    import win32security

    from codex_rc.platform import windows


@unittest.skipUnless(sys.platform == "win32", "Requires Windows on local NTFS")
class WindowsPlatformTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="codex-rc-platform-中文 ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "private" / "central"
        windows.ensure_private_directory(self.root, parents=True)

    def put(self, path):
        with windows.create_private_exclusive(path) as stream:
            stream.write(b"synthetic state for tests")

    def test_current_user_directory_and_private_file(self):
        self.assertTrue(windows.default_state_directory().is_absolute())
        windows.validate_private_dir(self.root)
        file = self.root / "session-key"
        self.put(file)
        with self.assertRaises(FileExistsError):
            self.put(file)
        with windows.open_private_read(file) as stream:
            self.assertEqual(stream.read(), b"synthetic state for tests")
        with self.assertRaises(ValueError):
            windows.private_file(self.root / "session-key:other")

    def test_broad_permissions_on_existing_file_are_rejected(self):
        file = self.root / "session-key"
        self.put(file)
        descriptor = win32security.GetNamedSecurityInfo(
            str(file), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION
        )
        acl = descriptor.GetSecurityDescriptorDacl()
        everyone = win32security.ConvertStringSidToSid("S-1-1-0")
        acl.AddAccessAllowedAce(win32security.ACL_REVISION, ntsecuritycon.FILE_GENERIC_READ, everyone)
        win32security.SetNamedSecurityInfo(
            str(file),
            win32security.SE_FILE_OBJECT,
            win32security.DACL_SECURITY_INFORMATION,
            None,
            None,
            acl,
            None,
        )
        with self.assertRaisesRegex(ValueError, "permissions"):
            with windows.open_private_read(file):
                self.fail("An overbroad DACL was accepted")

    def test_hard_link_is_rejected(self):
        file = self.root / "session-key"
        self.put(file)
        os.link(file, self.root / "alias")
        with self.assertRaisesRegex(ValueError, "hard links"):
            windows.private_file(file)

    def test_sqlite_sidecars_inherit_private_permissions(self):
        file = self.root / "central.sqlite3"
        with windows.create_private_exclusive(file):
            pass
        with closing(sqlite3.connect(file)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
            db.execute("CREATE TABLE fixture(value TEXT)")
            db.execute("INSERT INTO fixture VALUES ('synthetic')")
            db.commit()
            for name in ("central.sqlite3", "central.sqlite3-wal", "central.sqlite3-shm"):
                windows.private_file(self.root / name)

    def test_lock_deduplicates_case_alias_and_releases_on_exit(self):
        alias = self.root.with_name(self.root.name.upper())
        with windows.lock_state_directories(self.root, alias):
            with self.assertRaisesRegex(ValueError, "Another Codex RC instance"):
                with windows.lock_state_directories(alias):
                    self.fail("The same state directory was locked twice")
        with windows.lock_state_directories(alias):
            pass

    def test_listener_exclusive_and_partial_failure_releases_open_sockets(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
            blocker.bind(("127.0.0.1", 0))
            blocker.listen()
            port = blocker.getsockname()[1]
            with self.assertRaisesRegex(OSError, "Cannot listen on 127.0.0.1"):
                with windows.bind_listeners(("127.0.0.2", "127.0.0.1"), port, 5):
                    self.fail("An occupied address was bound")
            with windows.bind_listeners(("127.0.0.2",), port, 5) as opened:
                self.assertEqual(opened[0].getsockname(), ("127.0.0.2", port))
