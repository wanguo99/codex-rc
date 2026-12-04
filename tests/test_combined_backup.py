from contextlib import closing, redirect_stdout
import os
from io import StringIO
import json
import sqlite3
from time import time
from unittest.mock import patch
from uuid import UUID
from dataclasses import replace

import asyncssh

from codex_rc import combined_backup as archive, cli
from codex_rc.auth import Auth
from codex_rc.central.registry import TargetRegistry
from codex_rc.central.repository import CentralRepository
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.combined import CombinedProfile
from codex_rc.operations import Operations
from test_combined import CombinedFixture, LOCAL as LOCAL_PASSWORD, USERNAME


class CombinedBackupTests(CombinedFixture):
    def setUp(self):
        super().setUp()
        self.root = self.central.database.parent
        (self.root / "session-key").write_bytes(self.central.session_key)
        (self.root / "session-key").chmod(0o600)
        self.local.tls_cert.write_text("fixture certificate")
        self.local.tls_key.write_text("fixture private key")
        self.local.tls_key.chmod(0o600)
        self.profile = CombinedProfile(self.root / "local.toml", self.root / "central.toml", UUID(self.owner))
        for file in (self.profile.local, self.profile.central):
            file.write_text("# fixture reference")
        self.key = self.root / "recovery.key"
        self.output = self.root / "archives"
        self.repo = self.repository
        self.repo.issue(
            self.owner,
            self.repo.login_record("fixture-admin")["password_hash"],
            "fixture-web-digest",
            time() + 600,
        )
        self.identity = self.repo.identity("fixture-web-digest")
        registry = TargetRegistry(self.repo)
        binding = ApprovedSSHBinding(
            "192.0.2.7",
            22,
            "fixture",
            "/fixture/socket",
            asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode(),
        )
        self.binding = registry.approve(self.owner, "fixture", binding)
        self.target = registry.claim(self.identity, self.binding)
        self.auth = Auth(
            self.local.token,
            self.local.session_db,
            mode=self.local.auth_mode,
            account=self.local.local_account,
        )
        self.device = self.auth.identity(self.auth.login(LOCAL_PASSWORD, True, username=USERNAME))
        self.ops = Operations(self.auth)
        self.ops.begin(self.device, "fixture-uncertain", "answer:fixture", {})
        self.ops.update("fixture-uncertain", "unknown")
        with self.repo.db(write=True) as db:
            db.execute(
                "INSERT INTO prompt_library VALUES('fixture-scope',1,?)", ('["fixture-private-prompt"]',)
            )
            db.execute(
                """INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    self.target,
                    self.identity.workspace_id,
                    self.owner,
                    "fixture-op",
                    "fixture-thread",
                    "message",
                    "fixture-digest",
                    "unknown",
                    time(),
                    time(),
                ),
            )

    def create(self):
        return archive.make_archive(
            self.local, self.central, self.profile, "fixture-build", self.output, self.key
        )

    def test_snapshot_and_restore_both_stores_with_revocation_comparison(self):
        called = []
        copy = archive.db_copy

        def observed(path, dest):
            if not called:
                for source in (self.local.session_db, self.central.database):
                    with (
                        closing(sqlite3.connect(source, timeout=0)) as connection,
                        self.assertRaises(sqlite3.OperationalError),
                    ):
                        connection.execute("BEGIN IMMEDIATE")
            called.append(path)
            copy(path, dest)

        with patch.object(archive, "db_copy", observed):
            output = self.create()
        self.assertEqual(set(called), {self.local.session_db, self.central.database})
        for part in (
            b"SQLite format",
            b"fixture-private-prompt",
            self.local.token.encode(),
            self.central.session_key,
        ):
            self.assertNotIn(part, output.read_bytes())
        compare = (self.local.session_db, self.central.database)
        destination = self.root / "recovered"
        verified = archive.restore_archive(output, self.key, compare=compare)
        self.assertEqual(verified["changedSinceSnapshot"], {"local": [], "central": []})
        result = archive.restore_archive(output, self.key, destination=destination, compare=compare)
        self.assertGreaterEqual(result["stagingSeconds"], 0)
        with self.assertRaises(ValueError):
            archive.restore_archive(output, self.key, destination=destination)
        restored = CentralRepository(destination / archive.CENTRAL)
        self.assertIsNone(restored.identity("fixture-web-digest"))
        with restored.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT enabled,target_id FROM approved_bindings WHERE id=?", (self.binding,)
                ).fetchone()[:],
                (1, self.target),
            )
            self.assertEqual(db.execute("SELECT state FROM central_operations").fetchone()[0], "unknown")
            self.assertIn(
                "fixture-private-prompt", db.execute("SELECT items FROM prompt_library").fetchone()[0]
            )
        with closing(sqlite3.connect(destination / archive.LOCAL)) as db:
            self.assertEqual(
                db.execute("SELECT state FROM operations WHERE id='fixture-uncertain'").fetchone()[0],
                "unknown",
            )
            self.assertFalse(db.execute("SELECT 1 FROM devices WHERE revoked=0").fetchone())
        self.assertIsNotNone(self.repo.identity("fixture-web-digest"))
        self.assertTrue(self.auth.device_active(self.device.device_id))
        TargetRegistry(self.repo).revoke(self.binding)
        self.assertIn(
            "revokedBindings",
            archive.restore_archive(output, self.key, compare=compare)["changedSinceSnapshot"]["central"],
        )
        with self.assertRaises(ValueError):
            archive.restore_archive(output, self.key, destination=self.root / "obsolete", compare=compare)
        self.assertFalse((self.root / "obsolete").exists())

    def test_quarantined_recovery_reconciles_departure_devices_and_targets(self):
        from codex_rc.central.offboarding import depart
        from codex_rc.central.web import create_central_app
        from codex_rc.web import create_app
        from codex_rc.recovery import inspect_restore, reconcile
        from codex_rc.instance import instance_locks

        repo = self.repo
        member = repo.create_user("fixture-departed", "fixture-hash")
        repo.issue(member["id"], "fixture-hash", "fixture-departing", time() + 600)
        identity = repo.identity("fixture-departing")
        target = repo.add_placeholder(identity.user_id, "fixture leaver data")
        output = self.create()
        destination = self.root / "staged"
        archive.restore_archive(output, self.key, destination=destination)
        self.assertEqual(inspect_restore(destination)["authorization"], "isolated")
        for factory, config in (
            (create_central_app, replace(self.central, database=destination / archive.CENTRAL)),
            (create_app, replace(self.local, session_db=destination / archive.LOCAL)),
        ):
            with self.assertRaisesRegex(ValueError, "isolated"):
                factory(config)
        depart(repo, identity.user_id, self.identity)
        repo.revoke(self.owner, self.identity.device_id)
        TargetRegistry(repo).revoke(self.binding)
        options = dict(
            current_local=self.local.session_db,
            current_owner=self.owner,
            local_token=self.local.token,
            local_account=self.local.local_account_path,
        )
        before = reconcile(destination, self.central.database, **options)
        self.assertFalse(before["conflicts"])
        self.assertEqual(before["changes"]["departedUsers"], 1)
        with instance_locks(self.central.database), self.assertRaises(ValueError):
            reconcile(destination, self.central.database, **options, apply=True)
        with self.assertRaisesRegex(ValueError, "isolated"):
            create_central_app(replace(self.central, database=destination / archive.CENTRAL))
        applied = reconcile(destination, self.central.database, **options, apply=True)
        self.assertEqual(applied["authorization"], "released", applied)
        self.assertFalse(applied["conflicts"])
        self.assertEqual(applied["changes"]["revokedBindings"], 1)
        self.assertEqual(applied["changes"]["disabledTargets"], 2)
        restored = CentralRepository(destination / archive.CENTRAL)
        with restored.db() as db:
            self.assertIsNotNone(
                db.execute("SELECT departed_at FROM users WHERE id=?", (identity.user_id,)).fetchone()[0]
            )
            self.assertEqual(
                db.execute("SELECT status FROM targets WHERE id=?", (target,)).fetchone()[0], "disabled"
            )
            self.assertFalse(db.execute("SELECT 1 FROM devices WHERE revoked_at IS NULL").fetchone())
            self.assertFalse(db.execute("SELECT 1 FROM target_grants").fetchone())
        repeat = reconcile(destination, self.central.database, **options, apply=True)
        self.assertFalse(any(repeat["changes"].values()), repeat)
        create_central_app(replace(self.central, database=destination / archive.CENTRAL))

    def test_restore_conflict_keeps_both_stores_isolated(self):
        from codex_rc.recovery import reconcile, require_released

        output = self.create()
        destination = self.root / "conflict"
        archive.restore_archive(output, self.key, destination=destination)
        with self.repo.db(write=True) as db:
            db.execute("UPDATE central_operations SET reviewed_at=123")
        result = reconcile(
            destination,
            self.central.database,
            current_local=self.local.session_db,
            current_owner=self.owner,
            local_token=self.local.token,
            local_account=self.local.local_account_path,
            apply=True,
        )
        self.assertEqual(result["conflicts"], ["central_operations"])
        for file in (archive.LOCAL, archive.CENTRAL):
            with self.assertRaisesRegex(ValueError, "isolated"):
                require_released(destination / file)

    def test_offsite_cli_restore_without_live_configuration(self):
        output = self.create()
        for verb in ("verify-backup", "stage-restore"):
            args = [verb, "--mode", "combined", "--backup-dir", str(output), "--recovery-key", str(self.key)]
            if verb == "stage-restore":
                args.extend(["--restore-dir", str(self.root / "independent")])
            text = StringIO()
            with (
                redirect_stdout(text),
                patch.object(cli, "combined_configs", side_effect=AssertionError("live access")),
            ):
                self.assertEqual(cli.main(args), 0)
            report = json.loads(text.getvalue())
            self.assertEqual(report["build"], "fixture-build")
        self.assertTrue((self.root / "independent" / archive.LOCAL).is_file())

    def test_inflight_interruption_and_wrong_key_or_tampered_archive(self):
        self.ops.begin(self.device, "pending-fixture", "answer:test", {})
        with self.assertRaises(ValueError):
            self.create()
        self.assertFalse(list(self.output.glob("*.rcb")))
        self.ops.update("pending-fixture", "unknown")
        with patch.object(archive, "seal", side_effect=OSError("fixture")), self.assertRaises(OSError):
            self.create()
        self.assertFalse(list(self.output.glob("*.rcb")))
        output = self.create()
        bad = self.root / "wrong"
        bad.write_bytes(os.urandom(32))
        bad.chmod(0o600)
        destination = self.root / "bad-restore"
        with self.assertRaises(ValueError):
            archive.restore_archive(output, bad, destination=destination)
        with output.open("rb+") as raw:
            raw.seek(64)
            byte = raw.read(1)
            raw.seek(64)
            raw.write(bytes([byte[0] ^ 1]))
        with self.assertRaises(ValueError):
            archive.restore_archive(output, self.key, destination=destination)
        self.assertFalse(destination.exists())
