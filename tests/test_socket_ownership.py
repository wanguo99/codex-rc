import copy
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import asyncssh

from codex_rc.central.ownership import SocketInventory
from codex_rc.central.registry import TargetRegistry
from codex_rc.central.repository import CentralRepository
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.cli import main


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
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
        self.assertEqual((self.repo.path.read_bytes(), self.repo.path.stat().st_mtime_ns), before)
