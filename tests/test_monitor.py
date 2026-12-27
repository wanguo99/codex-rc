"""Operational monitoring uses private, read-only, synthetic fixtures."""

import hashlib
import json
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from codex_rc import monitor
from codex_rc.instance import instance_locks


class MonitorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "central.sqlite3"
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript("""
                CREATE TABLE central_operations(target_id, state, updated_at, reviewed_at);
                CREATE TABLE local_legacy_operations(unresolved, updated, reviewed_at);
                CREATE TABLE targets(id, status, kind);
                CREATE TABLE connection_attempts(target_id, operation_id, created_at, error_code);
                INSERT INTO targets VALUES ('failed','unconfigured','ssh'), ('manual','unconfigured','ssh'),
                    ('recovered','unconfigured','ssh'), ('revoked','disabled','ssh'), ('never','unconfigured','ssh'), ('retired','unconfigured','local');
                INSERT INTO connection_attempts VALUES ('failed','1',1,'codex_connection_lost'),
                    ('manual','1',1,'manual_disconnect'), ('recovered','1',1,'codex_connection_lost'),
                    ('recovered','2',2,NULL), ('revoked','1',1,'codex_connection_lost'), ('retired','1',1,'codex_connection_lost');
                """)
            now = time.time()
            db.executemany(
                "INSERT INTO central_operations VALUES (?,?,?,?)",
                [
                    ("failed", "unknown", now - 90, None),
                    ("failed", "unknown", now - 1000, now),
                    ("failed", "confirmed", now - 300, None),
                    ("failed", "submitting", now - 5, None),
                    ("retired", "unknown", now - 200, None),
                ],
            )
            db.executemany(
                "INSERT INTO local_legacy_operations VALUES (?,?,?)",
                [(1, now - 180, None), (0, now - 900, None), (1, now - 900, now)],
            )
        self.db.chmod(0o600)
        self.metrics = {
            "eventStreams": 1,
            "stalledStreams": 0,
            "eventSendFailures": 0,
            "onlineTargets": 1,
            "connectingTargets": 0,
            "degradedTargets": 0,
            "stalledFeeds": 0,
            "inFlightReads": 0,
        }

    def test_private_snapshot_and_instance_lock(self):
        path = monitor.snapshot_path(self.db)
        self.assertIsNone(monitor.lock_owner(self.root))
        with instance_locks(self.db):
            owner = monitor.lock_owner(self.root)
            self.assertEqual(owner, os.getpid())
            monitor.publish_snapshot(path, {**self.metrics, "ignored": "private-fixture"})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            reading = monitor.runtime_status(self.db, owner)
            self.assertEqual(reading["onlineTargets"], 1)
            self.assertNotIn("ignored", reading)
            self.assertNotIn("pid", reading)
            with self.assertRaises(ValueError):
                monitor.runtime_status(self.db, owner + 1)
            with patch.object(monitor.time, "time", return_value=time.time() + 60):
                with self.assertRaises(ValueError):
                    monitor.runtime_status(self.db, owner)
        self.assertIsNone(monitor.lock_owner(self.root))

    def test_lock_observation_reopens_after_miss_and_stops_at_match(self):
        st = self.root.stat()
        device = f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}"
        other = f"1: FLOCK ADVISORY WRITE 33 {device}:{st.st_ino + 1} 0 EOF\n"
        held = f"2: FLOCK ADVISORY WRITE 42 {device}:{st.st_ino} 0 EOF\n"
        for misses in (0, 1, 3):
            with (
                self.subTest(misses=misses),
                patch.object(Path, "read_text", side_effect=[other] * misses + [other + held]) as read,
            ):
                self.assertEqual(monitor.lock_owner(self.root), 42)
                self.assertEqual(read.call_count, misses + 1)

    def test_lock_observation_stops_after_four_misses(self):
        with patch.object(Path, "read_text", return_value="") as read:
            self.assertIsNone(monitor.lock_owner(self.root))
            self.assertEqual(read.call_count, 4)

    def test_lock_observation_propagates_read_error(self):
        with patch.object(Path, "read_text", side_effect=["", PermissionError()]) as read:
            with self.assertRaises(PermissionError):
                monitor.lock_owner(self.root)
            self.assertEqual(read.call_count, 2)

    def test_ledger_aggregation_never_writes_and_excludes_reviewed(self):
        digest = hashlib.sha256(self.db.read_bytes()).digest()
        result = monitor.unknown_operations(self.db)
        self.assertEqual(result["count"], 1)
        self.assertGreaterEqual(result["oldestAgeSeconds"], 89)
        self.assertEqual(monitor.failed_targets(self.db), 1)
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).digest(), digest)
        self.assertFalse((self.root / "central.sqlite3-journal").exists())
        alias = self.root / "alias"
        alias.symlink_to(self.db)
        with self.assertRaises(ValueError):
            monitor.unknown_operations(alias)

    def test_event_progress_is_not_native_traffic(self):
        with patch.object(monitor.time, "monotonic", return_value=100) as clock:
            health = monitor.EventHealth()
            stream = health.opened()
            clock.return_value = 105
            health.progress(stream)
            clock.return_value = 112
            self.assertEqual(health.summary()["stalledStreams"], 0)
            clock.return_value = 116
            self.assertEqual(health.summary()["stalledStreams"], 1)
            health.closed(stream)
            self.assertEqual(health.summary()["eventStreams"], 0)

    def test_backup_freshness_ignores_partial_future_and_symlink(self):
        directory = self.root / "backups"
        directory.mkdir(mode=0o700)
        now = time.time_ns()
        old = directory / f"central-{now - 86400 * 10**9}"
        old.mkdir(mode=0o700)
        for name in ("manifest.json", "central.sqlite3", "key-envelope"):
            (old / name).touch(mode=0o600)
        (directory / f"central-{now}").mkdir(mode=0o700)
        (directory / f"central-{now + 10**12}").symlink_to(old, target_is_directory=True)
        (directory / f"combined-{now}.rcb").touch(mode=0o600)
        self.assertGreaterEqual(monitor.backup_age(directory), 86399)

    def test_alerts_distinguish_readiness_and_degraded_target(self):
        cfg = SimpleNamespace(database=self.db, tls_cert=self.root / "certificate")
        with (
            instance_locks(self.db),
            patch("codex_rc.cli.probe", return_value=True),
            patch.object(monitor, "certificate_seconds", return_value=(100, True)),
        ):
            monitor.publish_snapshot(
                monitor.snapshot_path(self.db),
                {**self.metrics, "stalledFeeds": 1},
            )
            report = monitor.report(cfg)
        self.assertTrue(report["ready"])
        self.assertEqual(report["instanceLock"], "held")
        self.assertEqual(
            set(report["alerts"]),
            {
                "event_delivery_stalled",
                "target_connection_failed",
                "unknown_operations_pending",
                "certificate_expiring_or_invalid",
                "backup_missing_or_stale",
            },
        )
        encoded = json.dumps(report)
        for forbidden in (str(self.root), "codex_connection_lost", "recovered", "private-fixture"):
            self.assertNotIn(forbidden, encoded)

    def test_scan_alerts_clear_on_recovery_without_exposing_unlisted_fields(self):
        cfg = SimpleNamespace(database=self.db, tls_cert=self.root / "certificate")
        path = monitor.snapshot_path(self.db)
        counts = dict(
            staleScans=0,
            degradedScans=0,
            scanRecoveries=2,
            nativeAttachments=8,
            pendingDuringAttach=3,
            resolvedRequests=1,
            transcriptResets=1,
            threadCleanupRetries=2,
            threadCleanupFailed=1,
        )
        with instance_locks(self.db), patch("codex_rc.cli.probe", return_value=True):
            for bad in ("staleScans", "degradedScans"):
                monitor.publish_snapshot(path, {**self.metrics, **counts, bad: 1})
                self.assertIn("session_scan_degraded", monitor.report(cfg)["alerts"])
            monitor.publish_snapshot(path, {**self.metrics, **counts, "targetName": "private-fixture"})
            report = monitor.report(cfg)
            self.assertNotIn("session_scan_degraded", report["alerts"])
            self.assertLessEqual(counts.items(), report["runtime"].items())
            self.assertNotIn("targetName", report["runtime"])
            monitor.publish_snapshot(path, {**self.metrics, **counts, "staleScans": -1})
            self.assertIn("runtime_observation_unavailable", monitor.report(cfg)["alerts"])

    def test_invalid_snapshot_is_unavailable(self):
        path = monitor.snapshot_path(self.db)
        path.write_text("[]")
        path.chmod(0o600)
        cfg = SimpleNamespace(database=self.db, tls_cert=self.root / "certificate")
        with instance_locks(self.db), patch("codex_rc.cli.probe", return_value=True):
            report = monitor.report(cfg)
        self.assertIn("runtime_observation_unavailable", report["alerts"])
        self.assertIsNone(report["runtime"])
