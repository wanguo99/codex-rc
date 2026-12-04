"""Self-service uses only deployment-pinned SSH and mock Codex servers."""

import tempfile
import unittest
from pathlib import Path
from time import time
from uuid import uuid4

import asyncssh
import httpx

from codex_rc.central.config import CentralConfig
from codex_rc.central.ssh_connector import KeyAuth, PasswordAuth
from codex_rc.central.schemas import PrivateKeyConnect
from codex_rc.central.ssh_credentials import temporary_credential
from codex_rc.central.trusted_hosts import load_trusted_hosts
from codex_rc.central.web import COOKIE, create_central_app
from codex_rc.transport import TransportFailure
from test_central_catalog import FakeWire


class TrustedHostsTests(unittest.TestCase):
    def test_encrypted_private_key_with_bounded_parameters(self):
        encoded = (
            asyncssh.generate_private_key("ssh-ed25519")
            .export_private_key(passphrase="fixture-passphrase", rounds=16)
            .decode()
        )
        data = dict(method="private_key", privateKey=encoded, operationId=str(uuid4()))
        self.assertIsInstance(
            temporary_credential(PrivateKeyConnect(**data, passphrase="fixture-passphrase")), KeyAuth
        )
        with self.assertRaises(ValueError):
            temporary_credential(PrivateKeyConnect(**data, passphrase="wrong"))

    def test_exact_pinned_hosts_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "known_hosts"
            key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()
            path.write_text(f"192.0.2.10 {key}\n[192.0.2.11]:2222 {key}\n")
            path.chmod(0o600)
            self.assertEqual(set(load_trusted_hosts(path)), {("192.0.2.10", 22), ("192.0.2.11", 2222)})
            for address in ("*", "192.0.2.0/24", "host.example", "192.0.2.10,192.0.2.11", "0.0.0.0"):
                path.write_text(f"{address} {key}\n")
                with self.assertRaises(ValueError):
                    load_trusted_hosts(path)
            path.write_text(f"192.0.2.10 {key}\n")
            path.chmod(0o666)
            with self.assertRaises(ValueError):
                load_trusted_hosts(path)


class EnrollmentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.origin = "https://localhost:6202"
        key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        second = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        self.app = create_central_app(
            CentralConfig(
                self.root / "central.db",
                b"d" * 32,
                frozenset({self.origin}),
                self.root,
                self.root,
                self.root,
                ssh_hosts={("192.0.2.10", 22): key, ("192.0.2.11", 2222): second},
            )
        )
        self.repo = self.app.state.repository
        self.runtime = self.app.state.connections
        self.addAsyncCleanup(self.runtime.close)
        self.wires = []
        self.credentials = []
        self.fail = False

        def transport(binding, credential):
            self.credentials.append(type(credential))
            wire = FakeWire(binding.username)
            wire.fail_catalog = self.fail
            self.wires.append((binding, wire))
            return wire

        self.runtime.transport_factory = transport
        self.a, self.ida = self.client(self.repo.bootstrap_admin("fixture-alice", "hash"))
        self.b, self.idb = self.client(self.repo.create_user("fixture-bob", "hash"))

    def client(self, user):
        token = "fixture-" + user["id"]
        self.repo.issue(user["id"], "hash", self.app.state.auth.digest(token), time() + 600)
        web = httpx.AsyncClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        )
        self.addAsyncCleanup(web.aclose)
        return web, self.app.state.auth.identity(token)

    def body(self, address="192.0.2.10", port=22, user="alpha", credential=None):
        return {
            "label": user + "@" + address,
            "address": address,
            "port": port,
            "linuxUser": user,
            "credential": credential
            or {
                "method": "password",
                "password": "synthetic-password",
                "operationId": str(uuid4()),
            },
        }

    async def test_multiple_devices_and_users(self):
        self.assertTrue((await self.a.get("/api/v2/enrollment-policy")).json()["selfService"])
        first = await self.a.post("/api/v2/enroll-ssh", json=self.body())
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(first.json()["state"], "online")
        target = first.json()["targetId"]
        self.assertEqual(
            self.wires[0][0].socket_path, "/home/alpha/.codex/app-server-control/app-server-control.sock"
        )
        self.assertEqual(self.credentials[0], PasswordAuth)
        self.assertEqual([method for method, _ in self.wires[0][1].calls], ["initialize", "thread/list"])
        self.assertTrue(self.wires[0][1].calls[1][1]["currentAccountOnly"])
        self.assertEqual((await self.b.get(f"/api/v2/targets/{target}/status")).status_code, 404)
        # A different Web owner cannot claim the same socket, even with a submitted credential.
        self.assertEqual((await self.b.post("/api/v2/enroll-ssh", json=self.body())).status_code, 409)
        self.assertEqual(len(self.wires), 1)
        private = asyncssh.generate_private_key("ssh-ed25519").export_private_key().decode()
        second = await self.a.post(
            "/api/v2/enroll-ssh",
            json=self.body(
                "192.0.2.11",
                2222,
                credential={
                    "method": "private_key",
                    "privateKey": private,
                    "operationId": str(uuid4()),
                },
            ),
        )
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual(self.credentials[1], KeyAuth)
        third = await self.b.post("/api/v2/enroll-ssh", json=self.body(user="beta"))
        self.assertEqual(third.status_code, 201, third.text)
        self.assertEqual(len(self.repo.targets(self.ida)), 2)
        self.assertEqual(len(self.repo.targets(self.idb)), 1)
        with self.repo.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM target_credentials").fetchone()[0], 0)

    async def test_untrusted_host_and_paths_rejected_without_dialling(self):
        for body in (
            self.body("192.0.2.20"),
            self.body(port=2222),
            self.body(user="root"),
            self.body() | {"socketPath": "/fixture/arbitrary.sock"},
        ):
            result = await self.a.post("/api/v2/enroll-ssh", json=body)
            self.assertIn(result.status_code, {403, 422})
        self.assertEqual(self.wires, [])
        self.assertEqual(self.repo.targets(self.ida), [])

    async def test_failed_verification_no_registration_and_limit(self):
        self.fail = True
        for _ in range(4):
            response = await self.a.post("/api/v2/enroll-ssh", json=self.body())
            self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.repo.targets(self.ida), [])
        self.assertEqual(self.runtime.active, {})
        self.assertEqual(self.runtime.enrolling, {})
        self.assertEqual((await self.a.post("/api/v2/enroll-ssh", json=self.body())).status_code, 429)

    async def test_pending_application_becomes_verified_environment(self):
        body = self.body()
        proposal = {k: v for k, v in body.items() if k != "credential"}
        proposal["socketPath"] = "/home/alpha/.codex/app-server-control/app-server-control.sock"
        self.assertEqual((await self.a.post("/api/v2/environment-requests", json=proposal)).status_code, 200)
        response = await self.a.post("/api/v2/enroll-ssh", json=body)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual((await self.a.get("/api/v2/environment-requests")).json()["items"], [])

    async def test_authentication_failure_and_invalid_key_do_not_create_target(self):
        class Rejected:
            async def connect(self):
                raise TransportFailure("ssh_authentication", retryable=False)

            async def close(self):
                pass

        self.runtime.transport_factory = lambda *_: Rejected()
        result = await self.a.post("/api/v2/enroll-ssh", json=self.body())
        self.assertEqual(result.status_code, 409)
        self.assertIn("SSH 认证失败", result.text)
        result = await self.a.post(
            "/api/v2/enroll-ssh",
            json=self.body(
                credential={
                    "method": "private_key",
                    "privateKey": "synthetic-invalid-private-key",
                    "operationId": str(uuid4()),
                }
            ),
        )
        self.assertEqual(result.status_code, 422)
        self.assertNotIn("synthetic-invalid-private-key", result.text)
        self.assertEqual(self.repo.targets(self.ida), [])
