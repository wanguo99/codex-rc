import base64
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import shutil
from tempfile import TemporaryDirectory
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid

from codex_rc.auth import Auth, Identity
from codex_rc.instance import instance_locks
from codex_rc.local_push_storage import MARKER, VAPID, PushStorageError, migrate_private_push
from codex_rc.notifications import Push, Subscription
from codex_rc.sessions import SessionManager


class LocalPushStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.path = Path(self.tmp) / "local.sqlite3"
        self.auth = Auth("fixture-password", self.path)
        self.manager = SessionManager(Path("/unused"))
        self.vapid = Vapid()
        self.vapid.generate_keys()
        self.pem = self.vapid.private_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ).decode()
        self.pub = (
            base64.urlsafe_b64encode(
                self.vapid.public_key.public_bytes(
                    serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
                )
            )
            .decode()
            .rstrip("=")
        )
        device_key = (
            ec.generate_private_key(ec.SECP256R1())
            .public_key()
            .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        )
        self.sub = Subscription(
            endpoint="https://fcm.googleapis.com/fixture-secret-path",
            keys={
                "auth": base64.urlsafe_b64encode(os.urandom(16)).decode().rstrip("="),
                "p256dh": base64.urlsafe_b64encode(device_key).decode().rstrip("="),
            },
            paused=True,
            mutedThreads=["fixture-private-thread"],
        )
        self.identity = Identity("fixture-device", "owner")
        Push(self.auth, self.manager)
        with self.auth.db() as db:
            db.execute("INSERT INTO rc_metadata VALUES(?,?)", (VAPID, self.pem))
            db.executemany(
                "INSERT INTO push_subscriptions VALUES(?,?)",
                [(device, self.sub.model_dump_json()) for device in ("fixture-device", "other-device")],
            )

    def push(self):
        return Push(self.auth, self.manager, "mailto:fixture@example.invalid")

    def test_migrate_legacy_wal_key_and_muted_subscriptions(self):
        self.assertFalse(self.push().status(self.identity)["available"])
        with self.auth.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
        with instance_locks(self.path), self.assertRaises(ValueError):
            migrate_private_push(self.path)
        self.assertEqual(migrate_private_push(self.path), "migrated")
        saved = self.push().status(self.identity)
        self.assertEqual(
            saved,
            {
                "available": True,
                "publicKey": self.pub,
                "subscribed": True,
                "paused": True,
                "mutedThreads": ["fixture-private-thread"],
            },
        )
        self.assertEqual(migrate_private_push(self.path), "verified")
        backups = list((self.path.parent / "push-migration-snapshots").glob("*.sqlite3"))
        self.assertEqual(len(backups), 1)
        with closing(sqlite3.connect(backups[0])) as db:
            self.assertEqual(
                db.execute("SELECT value FROM rc_metadata WHERE key=?", (VAPID,)).fetchone()[0], self.pem
            )
        for path in (self.path, Path(str(self.path) + "-wal"), Path(str(self.path) + "-journal")):
            if path.exists():
                for raw in (
                    "BEGIN PRIVATE KEY",
                    self.sub.endpoint,
                    "fixtureSecret",
                    "fixture-private-thread",
                ):
                    self.assertNotIn(raw.encode(), path.read_bytes())
        self.assertEqual((self.path.parent / "local-push.key").stat().st_mode & 0o777, 0o600)

        recovery = self.path.parent / "rehearsal"
        recovery.mkdir(mode=0o700)
        shutil.copy2(self.path, recovery / self.path.name)
        shutil.copy2(self.path.parent / "local-push.key", recovery / "local-push.key")
        restored = Push(
            Auth("fixture-password", recovery / self.path.name),
            self.manager,
            "mailto:fixture@example.invalid",
        )
        self.assertEqual(restored.status(self.identity), saved)

    def test_failed_migration_rolls_back_and_damaged_store_never_rekeys(self):
        with self.auth.db() as db:
            db.execute("""CREATE TRIGGER fixture_abort BEFORE UPDATE ON push_subscriptions
                        WHEN NEW.device='other-device' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            migrate_private_push(self.path)
        with self.auth.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM rc_metadata WHERE key=?", (MARKER,)).fetchone())
            self.assertEqual(
                [r[0] for r in db.execute("SELECT data FROM push_subscriptions")],
                [self.sub.model_dump_json()] * 2,
            )
            db.execute("DROP TRIGGER fixture_abort")
        self.assertEqual(migrate_private_push(self.path), "migrated")
        key = self.path.parent / "local-push.key"
        original = key.read_bytes()
        with self.auth.db() as db:
            rows = db.execute("SELECT * FROM push_subscriptions ORDER BY device").fetchall()
        key.unlink()
        self.assertFalse(self.push().status(self.identity)["available"])
        with self.assertRaises(PushStorageError):
            migrate_private_push(self.path)
        self.assertFalse(key.exists())
        fd = os.open(key, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as output:
            output.write(os.urandom(32))
        self.assertFalse(self.push().status(self.identity)["available"])
        with self.assertRaises(PushStorageError):
            migrate_private_push(self.path)
        key.write_bytes(original)
        self.assertEqual(self.push().public_key, self.pub)
        with self.auth.db() as db:
            self.assertEqual(db.execute("SELECT * FROM push_subscriptions ORDER BY device").fetchall(), rows)
            db.execute("UPDATE push_subscriptions SET data=? WHERE device=?", (rows[1][1], rows[0][0]))
        self.assertFalse(self.push().status(self.identity)["available"])
        with self.assertRaises(PushStorageError):
            migrate_private_push(self.path)

    def test_partially_converted_legacy_data_preserved(self):
        with self.auth.db() as db:
            db.execute("UPDATE push_subscriptions SET data='rc-push-v1.fixture' WHERE device='other-device'")
        with self.assertRaises(PushStorageError):
            migrate_private_push(self.path)
        self.assertFalse((self.path.parent / "local-push.key").exists())
        with self.auth.db() as db:
            self.assertEqual(
                db.execute("SELECT value FROM rc_metadata WHERE key=?", (VAPID,)).fetchone()[0], self.pem
            )
