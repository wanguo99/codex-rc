"""M3 internal approval and encrypted vault tests. No target is contacted."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from time import time
from unittest.mock import patch

import asyncssh

from codex_rc.central.registry import TargetRegistry
from codex_rc.central.repository import SCHEMA_VERSION, CentralRepository
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.central.vault import CredentialVault, VaultUnavailable, initialize_vault_key, read_vault_key

# Synthetic hash values suffice for repository-level authenticated identities;
# Web Argon2 and session cookies are separately covered by test_central.py.
HASH = "fixture-hash-only"


class RegistryVaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = CentralRepository(self.root / "central.db")
        self.registry = TargetRegistry(self.repo)
        admin = self.repo.bootstrap_admin("fixture-admin", HASH)
        alice = self.repo.create_user("fixture-alice", HASH)
        bob = self.repo.create_user("fixture-bob", HASH)
        self.admin, self.alice, self.bob = (self.login(u) for u in (admin, alice, bob))
        self.binding = ApprovedSSHBinding(
            "127.0.0.1",
            2222,
            "fixture",
            "/fixture/approved.sock",
            asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode(),
        )

    def login(self, user):
        digest = "fixture-session-" + user["id"]
        self.repo.issue(user["id"], HASH, digest, time() + 600)
        return self.repo.identity(digest)

    def link(self, who, label="fixture environment", binding=None):
        approval = self.registry.approve(who.user_id, label, binding or self.binding)
        return approval, self.registry.claim(who, approval)

    def vault(self):
        master = initialize_vault_key(self.registry, self.root)
        return CredentialVault(self.registry, master)

    def test_provisioning_uses_standard_environment_defaults(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from codex_rc.central.provision import provision

        repo = CentralRepository(self.root / "central.sqlite3")
        user = repo.bootstrap_admin("fixture-owner", HASH)
        repo.issue(user["id"], HASH, "fixture-defaults-session", time() + 600)
        identity = repo.identity("fixture-defaults-session")
        host_key = self.root / "fixture-host.pub"
        host_key.write_text(self.binding.host_public_key)
        with patch.dict(os.environ, {"CODEX_RC_CENTRAL_DIR": str(self.root)}), redirect_stdout(StringIO()):
            self.assertEqual(
                provision(
                    [
                        "approve-target",
                        "--user",
                        user["username"],
                        "--address",
                        "192.0.2.20",
                        "--linux-user",
                        "fixture",
                        "--host-key-file",
                        str(host_key),
                    ]
                ),
                0,
            )
        item = TargetRegistry(repo).available(identity)[0]
        self.assertEqual(item["label"], "fixture@192.0.2.20")
        self.assertEqual(
            item["socketPath"], "/home/fixture/.codex/app-server-control/app-server-control.sock"
        )

    def test_v2_upgrade_preserves_users_sessions_and_targets(self):
        path = self.root / "v2.db"
        with patch("codex_rc.central.repository.SCHEMA_VERSION", 2):
            old = CentralRepository(path)
        user = old.bootstrap_admin("fixture-old", HASH)
        old.issue(user["id"], HASH, "old-fixture-session", time() + 600)
        ident = old.identity("old-fixture-session")
        target = old.add_placeholder(user["id"], "old fixture target")
        reopened = CentralRepository(path)
        self.assertEqual(reopened.identity("old-fixture-session"), ident)
        self.assertEqual(reopened.targets(ident, target)[0]["label"], "old fixture target")
        self.assertEqual(TargetRegistry(reopened).available(ident), [])
        self.assertEqual(reopened.targets(ident, target)[0]["status"], "unconfigured")

    def test_exact_reapproval_and_conflicting_source_aliases(self):
        first = self.registry.approve(self.alice.user_id, "one", self.binding)
        self.assertEqual(self.registry.approve(self.alice.user_id, "two", self.binding), first)
        with self.repo.db(write=True) as db:
            self.repo.upgrade(db, 24, allow_upgrade=True)
            self.repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
        second = self.registry.approve(self.bob.user_id, "independent", self.binding)
        self.assertNotEqual(first, second)
        self.assertEqual(self.registry.approve(self.alice.user_id, "same", self.binding), first)
        for conflict in (
            replace(self.binding, address="192.0.2.33"),
            replace(self.binding, username="other"),
        ):
            with self.assertRaises(ValueError):
                self.registry.approve(self.bob.user_id, "conflict", conflict)
        self.registry.revoke(first)
        self.assertEqual(self.registry.approve(self.bob.user_id, "new", self.binding), second)

    def test_v3_ambiguous_bindings_disabled_on_upgrade(self):
        path = self.root / "v3.db"
        with patch("codex_rc.central.repository.SCHEMA_VERSION", 3):
            old = CentralRepository(path)
        alice = old.bootstrap_admin("fixture-user", HASH)
        bob = old.create_user("fixture-other", HASH)
        key = self.binding.host_public_key.strip()
        with old.db(write=True) as conn:
            for user in (alice, bob):
                workspace = conn.execute(
                    "SELECT id FROM workspaces WHERE owner_id=?", (user["id"],)
                ).fetchone()[0]
                target = "t-" + user["id"]
                conn.execute(
                    "INSERT INTO targets VALUES (?,?,?,'ssh','unconfigured',0)", (target, workspace, "old")
                )
                conn.execute(
                    "INSERT INTO approved_bindings VALUES (?,?,?,?,?,?,?,?,?,1,?,0)",
                    (
                        user["id"],
                        workspace,
                        user["id"],
                        "old",
                        self.binding.address,
                        22,
                        "fixture",
                        self.binding.socket_path,
                        key + " " + user["id"],
                        target,
                    ),
                )
        reopened = CentralRepository(path)
        with reopened.db() as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM approved_bindings WHERE enabled=1").fetchone()[0], 0
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM targets WHERE status='disabled'").fetchone()[0], 2
            )

    def test_approvals_are_immutable_and_owner_scoped(self):
        approval = self.registry.approve(self.alice.user_id, "approved fixture", self.binding)
        self.assertEqual([v["id"] for v in self.registry.available(self.alice)], [approval])
        self.assertEqual(self.registry.available(self.admin), [])
        self.assertEqual(self.registry.available(self.bob), [])
        for other in (self.bob, self.admin):
            with self.assertRaises(KeyError):
                self.registry.claim(other, approval)
        target = self.registry.claim(self.alice, approval)
        self.assertEqual(self.registry.claim(self.alice, approval), target)
        self.assertEqual(self.registry.resolve(self.alice, target).socket_path, self.binding.socket_path)
        self.assertEqual(self.repo.targets(self.bob), [])
        self.assertEqual(self.repo.targets(self.admin), [])
        for other in (self.admin, self.bob):
            with self.assertRaises(KeyError):
                self.registry.resolve(other, target)
        with self.assertRaises(PermissionError):
            self.registry.resolve(replace(self.alice, workspace_id=self.bob.workspace_id), target)
        with self.assertRaises(sqlite3.IntegrityError), self.repo.db(write=True) as conn:
            conn.execute("UPDATE approved_bindings SET linux_user='different' WHERE id=?", (approval,))
        self.registry.revoke(approval)
        with self.assertRaises(sqlite3.IntegrityError), self.repo.db(write=True) as conn:
            conn.execute("UPDATE approved_bindings SET enabled=1 WHERE id=?", (approval,))
        self.assertEqual(self.registry.available(self.alice), [])
        self.assertEqual(self.repo.targets(self.alice, target)[0]["status"], "disabled")
        with self.assertRaises(KeyError):
            self.registry.resolve(self.alice, target)
        with self.assertRaises(KeyError):
            self.registry.claim(self.alice, approval)
        next_approval, next_target = self.link(
            self.alice, binding=replace(self.binding, socket_path="/fixture/new.sock")
        )
        self.assertNotEqual((approval, target), (next_approval, next_target))

    def test_vault_encryption_rotation_no_secret_metadata(self):
        _, target = self.link(self.alice)
        session_key = self.root / "session-key"
        session_secret = os.urandom(32)
        session_key.write_bytes(session_secret)
        session_key.chmod(0o600)
        vault = self.vault()
        self.assertNotEqual(read_vault_key(self.root), session_secret)
        self.assertEqual(session_key.read_bytes(), session_secret)
        first = vault.generate(self.alice, target, 0)
        self.assertEqual(first["revision"], 1)
        self.assertEqual(set(first), {"kind", "revision", "publicKey", "fingerprint", "hasPrivateKey"})
        self.assertTrue(first["hasPrivateKey"])
        self.assertNotIn("PRIVATE", first["publicKey"])
        key = vault.load_for_connection(self.alice, target, 1).key
        self.assertEqual(vault.canonical_public(key.export_public_key().decode()), first["publicKey"])
        private = key.export_private_key()
        with self.repo.db() as conn:
            row = conn.execute(
                "SELECT nonce,ciphertext FROM target_credentials WHERE target_id=?", (target,)
            ).fetchone()
            self.assertEqual(len(row["nonce"]), 12)
            self.assertNotEqual(row["ciphertext"], private)
        self.assertNotIn(private, self.repo.path.read_bytes())
        self.assertNotIn(b"OPENSSH PRIVATE KEY", self.repo.path.read_bytes())
        # Secret can survive restart, but no key material is sent in metadata.
        restarted = CredentialVault(
            TargetRegistry(CentralRepository(self.repo.path)), read_vault_key(self.root)
        )
        self.assertEqual(restarted.metadata(self.alice, target), first)
        for who in (self.bob, self.admin):
            with self.assertRaises(KeyError):
                restarted.metadata(who, target)
            with self.assertRaises(KeyError):
                restarted.generate(who, target, 1)
            with self.assertRaises(KeyError):
                restarted.load_for_connection(who, target, 1)
        second = restarted.generate(self.alice, target, 1)
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])
        self.assertEqual(second["revision"], 2)
        with self.assertRaises(VaultUnavailable):
            restarted.load_for_connection(self.alice, target, 1)
        with self.assertRaises(ValueError):
            restarted.generate(self.alice, target, 1)
        self.assertEqual(restarted.metadata(self.alice, target), second)

    def test_master_rotation_batches_expiry_and_restart_after_file_switch(self):
        from codex_rc.central.vault_rotation import rotate_vault
        from codex_rc.central.vault import vault_available
        from codex_rc.instance import instance_locks

        _, target = self.link(self.alice)
        vault = self.vault()
        old_key = read_vault_key(self.root)
        active = vault.generate(self.alice, target, 0)
        candidate = vault.prepare_rotation(self.alice, target, 1)
        with self.repo.db(write=True) as db:
            prepared = vault.prepare_password(db, self.alice, target, "fixture-only-password")
            vault.commit_password(db, self.alice, target, prepared)
        with instance_locks(self.repo.path), self.assertRaises(ValueError):
            rotate_vault(self.repo.path, 1)
        result = rotate_vault(self.repo.path, 1, batch_size=1, one_batch=True)
        self.assertEqual(result, {"version": 1, "remaining": 2, "complete": False})
        self.assertFalse(vault_available(self.root, self.repo))
        with self.assertRaises(VaultUnavailable):
            vault.load_password(self.alice, target, prepared.revision)
        staged = self.root / "vault-key.next-2"
        correct = staged.read_bytes()
        staged.write_bytes(os.urandom(32))
        with self.assertRaises(VaultUnavailable):
            rotate_vault(self.repo.path, 1)
        staged.write_bytes(correct)
        with self.repo.db(write=True) as db:
            db.execute("UPDATE vault_manifest SET decrypt_until=0")
        with self.assertRaises(VaultUnavailable):
            rotate_vault(self.repo.path, 1)
        with self.repo.db(write=True) as db:
            db.execute("""CREATE TRIGGER fixture_crash BEFORE INSERT ON audit WHEN NEW.action='vault.rotate.finish'
                          BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            rotate_vault(self.repo.path, 1, batch_size=1, renew=True)
        self.assertEqual(read_vault_key(self.root), correct)
        self.assertFalse(staged.exists())
        with self.repo.db(write=True) as db:
            self.assertEqual(db.execute("SELECT pending FROM vault_manifest").fetchone()[0], 2)
            db.execute("DROP TRIGGER fixture_crash")
        for _ in range(2):
            self.assertEqual(
                rotate_vault(self.repo.path, 1), {"version": 2, "remaining": 0, "complete": True}
            )
        self.assertTrue(vault_available(self.root, self.repo))
        with self.assertRaises(VaultUnavailable):
            CredentialVault(self.registry, old_key)
        new = CredentialVault(self.registry, read_vault_key(self.root))
        with self.assertRaises(VaultUnavailable), self.repo.db(write=True) as db:
            vault.commit_password(db, self.alice, target, prepared)
        self.assertEqual(
            new.load_password(self.alice, target, prepared.revision).secret, "fixture-only-password"
        )
        self.assertEqual(
            CredentialVault.canonical_public(
                new.load_for_connection(self.alice, target, 1).key.export_public_key().decode()
            ),
            active["publicKey"],
        )
        self.assertEqual(
            CredentialVault.canonical_public(
                new.load_for_connection(self.alice, target, 2, candidate["id"])
                .key.export_public_key()
                .decode()
            ),
            candidate["publicKey"],
        )
        with self.assertRaises(KeyError):
            new.load_password(self.bob, target, prepared.revision)
        with self.repo.db(write=True) as db:
            new.promote(db, target, candidate["id"], 2)
        self.assertEqual(new.generate(self.alice, target, 2)["revision"], 3)
        self.assertEqual(rotate_vault(self.repo.path, 2, batch_size=1)["version"], 3)
        third = CredentialVault(self.registry, read_vault_key(self.root))
        third.load_for_connection(self.alice, target, 3)
        self.assertEqual(
            third.load_password(self.alice, target, prepared.revision).secret, "fixture-only-password"
        )

    def test_master_rotation_rejects_wrong_object_before_cutover(self):
        from codex_rc.central.vault_rotation import rotate_vault

        _, target = self.link(self.alice)
        vault = self.vault()
        vault.generate(self.alice, target, 0)
        original = read_vault_key(self.root)
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE target_credentials SET ciphertext=randomblob(length(ciphertext)) WHERE target_id=?",
                (target,),
            )
        with self.assertRaises(VaultUnavailable):
            rotate_vault(self.repo.path, 1)
        self.assertEqual(read_vault_key(self.root), original)
        with self.repo.db() as db:
            self.assertEqual(db.execute("SELECT key_version FROM target_credentials").fetchone()[0], 1)

    def test_public_key_import_is_not_signing_credential(self):
        _, target = self.link(self.alice)
        vault = self.vault()
        key = asyncssh.generate_private_key("ssh-ed25519")
        public = key.export_public_key().decode().strip() + " user-comment"
        info = vault.import_public(self.alice, target, 0, public)
        self.assertFalse(info["hasPrivateKey"])
        self.assertEqual(info["kind"], "public_only")
        self.assertNotIn("user-comment", info["publicKey"])
        with self.assertRaises(VaultUnavailable):
            vault.load_for_connection(self.alice, target, 1)
        with self.assertRaises(ValueError):
            vault.import_public(self.alice, target, 1, key.export_private_key().decode())
        with self.repo.db() as conn:
            row = conn.execute(
                "SELECT ciphertext,nonce FROM target_credentials WHERE target_id=?", (target,)
            ).fetchone()
            self.assertEqual(tuple(row), (None, None))

    def test_wrong_missing_key_and_cross_target_ciphertext_fail_closed(self):
        _, a = self.link(self.alice, "fixture A")
        _, b = self.link(self.alice, "fixture B", replace(self.binding, socket_path="/fixture/b.sock"))
        vault = self.vault()
        vault.generate(self.alice, a, 0)
        vault.generate(self.alice, b, 0)
        with self.assertRaises(VaultUnavailable):
            CredentialVault(self.registry, os.urandom(32))
        # Ciphertext substitution across authorized targets must not decrypt.
        with self.repo.db(write=True) as conn:
            row = conn.execute(
                "SELECT ciphertext,nonce FROM target_credentials WHERE target_id=?", (a,)
            ).fetchone()
            conn.execute(
                "UPDATE target_credentials SET ciphertext=?,nonce=? WHERE target_id=?", (row[0], row[1], b)
            )
        with self.assertRaises(VaultUnavailable):
            vault.load_for_connection(self.alice, b, 1)
        self.assertEqual(vault.metadata(self.alice, a)["revision"], 1)
        # Missing master is not silently regenerated.
        keyfile = self.root / "vault-key"
        self.assertEqual(keyfile.stat().st_mode & 0o777, 0o600)
        keyfile.chmod(0o644)
        with self.assertRaises(VaultUnavailable):
            read_vault_key(self.root)
        keyfile.chmod(0o600)
        keyfile.rename(self.root / "backup-fixture-key")
        with self.assertRaises(VaultUnavailable):
            initialize_vault_key(self.registry, self.root)
        self.assertFalse(keyfile.exists())
        with self.assertRaises(VaultUnavailable):
            read_vault_key(self.root)

    def test_revocation_and_db_relationships(self):
        approval, target = self.link(self.alice)
        other, _ = self.link(
            self.alice, "fixture other", replace(self.binding, socket_path="/fixture/other.sock")
        )
        vault = self.vault()
        vault.generate(self.alice, target, 0)
        with self.assertRaises(sqlite3.IntegrityError), self.repo.db(write=True) as conn:
            conn.execute("UPDATE target_credentials SET binding_id=? WHERE target_id=?", (other, target))
        self.repo.revoke(self.alice.user_id, self.alice.device_id)
        with self.assertRaises(PermissionError):
            self.registry.resolve(self.alice, target)
        with self.assertRaises(PermissionError):
            vault.generate(self.alice, target, 1)
        with self.assertRaises(PermissionError):
            vault.load_for_connection(self.alice, target, 1)
        self.registry.revoke(approval)
        self.assertFalse(self.repo.targets(self.bob))
