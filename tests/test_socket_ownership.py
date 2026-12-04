import copy
from contextlib import redirect_stdout
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from time import time
from uuid import uuid4
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import asyncssh

from codex_rc.central.ownership import SocketInventory, activate_inventory, active_inventory
from codex_rc.combined import check_local_reservation
from codex_rc.central.registry import TargetRegistry
from codex_rc.central.repository import BASE_SCHEMA_VERSION, CentralRepository
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.cli import main
from codex_rc.instance import instance_locks
from codex_rc.central.backup import backup_central, stage_restore
from codex_rc.central.config import initialize_private_directory


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        with patch("codex_rc.central.repository.SCHEMA_VERSION", 11):
            self.repo = CentralRepository(self.root / "central.sqlite3")
        self.registry = TargetRegistry(self.repo)
        self.key, self.key2 = [
            asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()
            for _ in range(2)
        ]
        self.address, self.alias = "192.0.2.1", "192.0.2.2"
        self.pins = {(self.address, 22): self.key, (self.alias, 2222): self.key2}
        self.a = self.repo.bootstrap_admin("fixture-a", "hash")["id"]
        self.b = self.repo.create_user("fixture-b", "hash")["id"]
        with self.repo.db() as db:
            self.workspaces = {
                r["owner_id"]: r["id"] for r in db.execute("SELECT id,owner_id FROM workspaces")
            }
        self.config = {
            "hosts": [{"id": "server", "endpoints": [self.address, f"[{self.alias}]:2222"]}],
            "sockets": [
                {
                    "id": "one",
                    "host": "server",
                    "linux_user": "alice",
                    "paths": ["/fixture/a", "/aliases/a"],
                    "user_id": self.a,
                    "workspace_id": self.workspaces[self.a],
                    "local_socket": "/fixture/local",
                },
                {
                    "id": "two",
                    "host": "server",
                    "linux_user": "bob",
                    "paths": ["/fixture/b"],
                    "user_id": self.b,
                    "workspace_id": self.workspaces[self.b],
                },
            ],
        }

    def binding(self, user, path, *, alias=False):
        address, port = (self.alias, 2222) if alias else (self.address, 22)
        return ApprovedSSHBinding(address, port, user, path, self.pins[address, port])

    def test_known_host_aliases_and_distinct_linux_users(self):
        policy = SocketInventory(self.config, self.pins)
        for user, binding, ident in (
            (self.a, self.binding("alice", "/fixture/a"), "one"),
            (self.a, self.binding("alice", "/aliases/a", alias=True), "one"),
            (self.b, self.binding("bob", "/fixture/b", alias=True), "two"),
        ):
            status, reason, owner = policy.assess(binding, user, self.workspaces[user])
            self.assertEqual((status, reason, owner.socket_id), ("confirmed", "matches_inventory", ident))
        for binding, user, reason in (
            (self.binding("alice", "/fixture/a"), self.b, "owner_mismatch"),
            (self.binding("bob", "/fixture/a"), self.a, "owner_mismatch"),
            (
                ApprovedSSHBinding(self.address, 22, "alice", "/fixture/a", self.key2),
                self.a,
                "host_key_changed",
            ),
        ):
            self.assertEqual(policy.assess(binding, user, self.workspaces[user])[:2], ("conflict", reason))
        self.assertEqual(
            policy.assess(self.binding("alice", "/unknown"), self.a, self.workspaces[self.a])[:2],
            ("unverified", "unknown_socket"),
        )

    def test_manifest_rejects_ambiguous_or_unpinned_mappings(self):
        for change in (
            lambda c: c["sockets"][1].update(paths=["/aliases/a"]),
            lambda c: c["sockets"][1].update(local_socket="/elsewhere"),
            lambda c: c["hosts"][0]["endpoints"].append("192.0.2.9"),
            lambda c: c["sockets"][0].update(paths=["/fixture/../a"]),
        ):
            config = copy.deepcopy(self.config)
            change(config)
            with self.assertRaises(ValueError):
                SocketInventory(config, self.pins)

    def test_activation_is_atomic_aliases_claim_once_and_revoke_is_durable(self):
        binding = self.binding("alice", "/fixture/a")
        alias = self.binding("alice", "/aliases/a", alias=True)
        # A pending, conflicting legacy approval must never revive after policy replacement.
        conflict = self.registry.approve(self.b, "unverified", binding)
        inventory = SocketInventory(self.config, self.pins)
        wrong_config = copy.deepcopy(self.config)
        wrong_config["sockets"][0]["workspace_id"] = str(uuid4())
        with self.assertRaises(ValueError):
            activate_inventory(self.repo, SocketInventory(wrong_config, self.pins))
        with self.repo.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 11)
        activate_inventory(self.repo, inventory)

        with self.repo.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 12)

        def approve(endpoint):
            return TargetRegistry(CentralRepository(self.repo.path)).approve(self.a, "owned", endpoint)

        with ThreadPoolExecutor(2) as pool:
            original, other = pool.map(approve, (binding, alias))
        self.assertEqual(original, other)
        with self.assertRaises(ValueError):
            self.registry.approve(self.b, "wrong owner", alias)
        with self.assertRaises(ValueError):
            self.registry.approve(
                self.a, "changed pin", ApprovedSSHBinding(self.address, 22, "alice", "/fixture/a", self.key2)
            )
        bob = self.registry.approve(self.b, "second user", self.binding("bob", "/fixture/b"))
        self.assertNotEqual(bob, original)
        activate_inventory(self.repo, inventory)
        with self.repo.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], BASE_SCHEMA_VERSION)
            self.assertTrue(active_inventory(db))
            self.assertEqual(
                db.execute("SELECT enabled FROM approved_bindings WHERE id=?", (conflict,)).fetchone()[0], 0
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM socket_claims").fetchone()[0], 2)
        self.registry.revoke(original)
        self.assertNotEqual(approve(alias), original)

    def test_strict_backup_keeps_verified_binding_and_rejects_a_pre_policy_binary(self):
        # This synthetic state includes the original session-key, as a normal initialized install does.
        key = self.root / "session-key"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        initialize_private_directory(self.root)
        activate_inventory(self.repo, SocketInventory(self.config, self.pins))
        binding_id = self.registry.approve(self.a, "fixture", self.binding("alice", "/fixture/a"))
        with patch("codex_rc.central.repository.SCHEMA_VERSION", 11), self.assertRaises(ValueError):
            CentralRepository(self.repo.path)
        snapshot = backup_central(self.root)
        recovery = self.root / "rehearsal"
        stage_restore(snapshot, recovery, self.root / "backup-key")
        restored = TargetRegistry(CentralRepository(recovery / "central.sqlite3"))
        self.assertEqual(
            restored.approve(self.a, "fixture alias", self.binding("alice", "/aliases/a", alias=True)),
            binding_id,
        )
        with self.assertRaises(ValueError):
            restored.approve(self.b, "fixture alias", self.binding("alice", "/aliases/a", alias=True))

    def test_target_catalog_retains_unverified_metadata_without_manage_rights(self):
        self.repo.issue(self.a, "hash", "fixture-session", time() + 600)
        owner = self.repo.identity("fixture-session")
        unknown = self.registry.approve(self.a, "unknown", self.binding("alice", "/fixture/old"))
        target = self.registry.claim(owner, unknown)
        verified = self.registry.approve(self.a, "verified", self.binding("alice", "/fixture/a"))
        other = self.registry.claim(owner, verified)
        activate_inventory(self.repo, SocketInventory(self.config, self.pins))
        targets = {r["id"]: bool(r["manageable"]) for r in self.repo.targets(owner)}
        self.assertEqual(targets, {target: False, other: True})
        self.assertEqual([r["id"] for r in self.registry.available(owner)], [verified])
        with self.assertRaises(KeyError):
            self.registry.resolve(owner, target)
        self.assertEqual(self.registry.resolve(owner, other).socket_path, "/fixture/a")

    def test_combined_strict_requires_reserved_linux_identity_path_and_owner(self):
        local = SimpleNamespace(socket=Path("/fixture/local"))
        central = SimpleNamespace(database=self.repo.path)
        activate_inventory(self.repo, SocketInventory(self.config, self.pins))
        with patch("codex_rc.combined.pwd.getpwuid", return_value=SimpleNamespace(pw_name="alice")):
            check_local_reservation(local, central, self.a)
            for sock, user in (
                (local, self.b),
                (SimpleNamespace(socket=Path("/other.sock")), self.a),
                (local, None),
            ):
                with self.assertRaises(ValueError):
                    check_local_reservation(sock, central, user)
        with (
            patch("codex_rc.combined.pwd.getpwuid", return_value=SimpleNamespace(pw_name="bob")),
            self.assertRaises(ValueError),
        ):
            check_local_reservation(local, central, self.a)

    def test_cli_reads_existing_database_without_network_or_mutation(self):
        one = self.registry.approve(self.a, "first", self.binding("alice", "/fixture/a"))
        alias = self.registry.approve(self.b, "second", self.binding("alice", "/aliases/a", alias=True))
        good = self.registry.approve(self.b, "third", self.binding("bob", "/fixture/b"))
        with self.repo.db(write=True) as db:
            db.execute(
                "INSERT INTO environment_requests VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    "fixture-request",
                    self.workspaces[self.a],
                    self.a,
                    "private label",
                    self.address,
                    22,
                    "alice",
                    "/fixture/a",
                    0,
                ),
            )
        pins, inventory = self.root / "pins", self.root / "inventory"
        pins.write_text(f"{self.address} {self.key}\n[{self.alias}]:2222 {self.key2}\n")
        pins.chmod(0o600)
        inventory.write_text(
            '[[hosts]]\nid="server"\nendpoints=["192.0.2.1","[192.0.2.2]:2222"]\n'
            + "".join(
                "[[sockets]]\n" + "".join(f"{k}={json.dumps(v)}\n" for k, v in row.items())
                for row in self.config["sockets"]
            )
        )
        inventory.chmod(0o600)
        before = self.repo.path.read_bytes(), self.repo.path.stat().st_mtime_ns
        with (
            patch.dict(os.environ, {"CODEX_RC_CENTRAL_DIR": str(self.root)}),
            patch("socket.socket.connect", side_effect=AssertionError("unexpected dial")),
        ):
            for args in ([], ["--inventory", str(inventory), "--known-hosts", str(pins)]):
                output = StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(["check-socket-owners", *args]), 0)
                raw = output.getvalue()
                self.assertFalse(
                    any(
                        secret in raw
                        for secret in (self.key, self.address, "/fixture/a", "private label", self.a)
                    )
                )
                rows = {r["id"]: r for r in json.loads(raw)["items"]}
                if args:
                    self.assertEqual(
                        [rows[i]["reason"] for i in (one, alias, good, "fixture-request")],
                        ["multiple_bindings", "multiple_bindings", "matches_inventory", "pending_approval"],
                    )
                else:
                    self.assertEqual({r["reason"] for r in rows.values()}, {"no_inventory"})
        with patch.dict(os.environ, {"CODEX_RC_CENTRAL_DIR": str(self.root)}), instance_locks(self.repo.path):
            self.assertEqual(
                main(["activate-socket-owners", "--inventory", str(inventory), "--known-hosts", str(pins)]), 1
            )
        self.assertEqual((self.repo.path.read_bytes(), self.repo.path.stat().st_mtime_ns), before)
