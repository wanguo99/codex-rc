"""Exercise Central Local enrollment through an owned, synthetic Unix App Server."""

import asyncio
import sqlite3
from contextlib import closing
import hashlib
import hmac
import json
from os import geteuid
import os
import pwd
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, time
import unittest
from unittest.mock import patch
from uuid import uuid4

from codex_rc.passwords import hash_password

import httpx
import asyncssh
from websockets.asyncio.server import unix_serve

from codex_rc.central.config import CentralConfig, LocalTargetConfig, SelfSSHConfig
from codex_rc.central.repository import CentralRepository, SCHEMA_VERSION
from codex_rc.central.registry import TargetRegistry
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.central.web import COOKIE, create_central_app
from codex_rc.domain import Conflict
from test_central_catalog import FakeWire, T

ORIGIN = "https://localhost:7002"


class PreviousCentralRepository(CentralRepository):
    def migrate(self):
        with self.db(write=True) as db:
            self.upgrade(db, 17)


class LocalTargetTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        database = root / "central.sqlite3"
        legacy = root / "local.sqlite3"
        socket = root / "fixture.sock"
        repo = PreviousCentralRepository(database)
        self.repo = repo
        self.owner = repo.bootstrap_admin("fixture-local-owner", "hash")
        self.viewer = repo.create_user("fixture-remote-user", "hash")
        with repo.db(write=True) as db:
            self.admin = repo.user_view(repo.insert_user(db, "fixture-other-admin", "hash", "admin"))
        host_key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        known_hosts = root / "known_hosts"
        known_hosts.write_text(f"192.0.2.2 {host_key}")
        known_hosts.chmod(0o600)
        self.app = create_central_app(
            CentralConfig(
                database,
                b"l" * 32,
                frozenset({ORIGIN}),
                root,
                root,
                root,
                local_target=LocalTargetConfig(self.owner["id"], socket, legacy_db=self.seed_auth(legacy)),
                ssh_hosts={("127.0.0.1", 22): host_key},
                ssh_direct_only=True,
                ssh_user_known_hosts=known_hosts,
            )
        )
        self.runtime = self.app.state.connections
        with repo.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
        self.wires = []
        server = await unix_serve(self.handle, path=str(socket))
        socket.chmod(0o600)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        self.addAsyncCleanup(self.runtime.close)
        self.a, device = self.client(self.owner)
        self.b, _ = self.client(self.viewer)
        self.legacy_id = str(uuid4())
        with closing(sqlite3.connect(legacy)) as db, db:
            db.execute(
                "INSERT INTO operations(id,device,fingerprint,state,updated) VALUES (?,?,?,'unknown',?)",
                (self.legacy_id, "central:" + device, "synthetic-fingerprint", time()),
            )
        self.legacy_before = hashlib.sha256(legacy.read_bytes()).hexdigest()
        self.legacy = legacy

    def seed_auth(self, path):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE schema_migrations (version INTEGER)")
            db.execute("INSERT INTO schema_migrations VALUES (1)")
            db.execute(
                "CREATE TABLE operations (id TEXT, device TEXT, fingerprint TEXT, state TEXT, updated REAL)"
            )
            db.execute("CREATE TABLE rc_metadata (key TEXT, value TEXT)")
            db.execute("CREATE TABLE preferences (scope TEXT, revision INTEGER, data TEXT)")
            key = bytes.fromhex("ab" * 32)
            db.execute("INSERT INTO rc_metadata VALUES (?,?)", ("preference_scope_secret", key.hex()))
            scope = hmac.digest(key, b"synthetic-native-user:fixture-account", "sha256").hex()
            db.execute("INSERT INTO preferences VALUES (?,?,?)", (scope, 2, '{"pins":["' + T + '"]}'))
        path.chmod(0o600)
        return path

    def client(self, user):
        token = str(uuid4())
        auth = self.app.state.auth
        device = self.repo.issue(user["id"], "hash", auth.digest(token), time() + 600)
        client = httpx.AsyncClient(
            base_url=ORIGIN,
            headers={"Origin": ORIGIN, "X-RC-Device": device},
            cookies={COOKIE: token},
            transport=httpx.ASGITransport(app=self.app),
        )
        self.addAsyncCleanup(client.aclose)
        return client, device

    async def handle(self, connection):
        wire = FakeWire("Local fixture")
        self.wires.append(wire)

        async def replies():
            async for message in wire:
                await connection.send(message)

        producer = asyncio.create_task(replies())
        try:
            async for message in connection:
                await wire.send(message)
        finally:
            producer.cancel()
            await asyncio.gather(producer, return_exceptions=True)

    async def connected(self):
        body = {"operationId": str(uuid4())}
        response = await self.a.post("/api/v2/local-target/connect", json=body)
        self.assertEqual(response.status_code, 202, response.text)
        ident = response.json()["id"]
        self.assertEqual(response.json()["kind"], "local")
        self.assertEqual((await self.a.post("/api/v2/local-target/connect", json=body)).json()["id"], ident)
        async with asyncio.timeout(3):
            while not self.runtime.active[ident].online:
                await asyncio.sleep(0.01)
        return ident

    async def test_login_restores_only_existing_verified_local_owner_target(self):
        with self.repo.db(write=True) as db:
            encoded = hash_password("synthetic-login-password")
            db.execute(
                "UPDATE users SET password_hash=? WHERE id IN (?,?)",
                (encoded, self.owner["id"], self.viewer["id"]),
            )
        async with httpx.AsyncClient(
            base_url=ORIGIN,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": ORIGIN},
        ) as login:

            async def sign_in(user):
                result = await login.post(
                    "/api/v2/auth/login",
                    json={"username": user["username"], "password": "synthetic-login-password"},
                )
                self.assertEqual(result.status_code, 200, result.text)

            await sign_in(self.owner)
            self.assertFalse(self.wires, "Login must not claim a local target never connected by the owner")
            target = await self.connected()
            await self.runtime.stop(target)
            await sign_in(self.viewer)
            self.assertFalse(self.runtime.active)
            await sign_in(self.owner)
            async with asyncio.timeout(3):
                while not (self.runtime.active.get(target) and self.runtime.active[target].online):
                    await asyncio.sleep(0.01)
            self.assertEqual(len(self.wires), 2)
            self.assertEqual(
                (await login.get(f"/api/v2/targets/{target}")).json()["connectionState"], "online"
            )
            self.assertEqual((await login.post("/api/v2/local-target/disconnect", json={})).status_code, 200)
            await login.get("/api/v2/auth/session")
            self.assertFalse(self.runtime.active)

    async def test_local_access_and_migration_keep_central_scope(self):
        self.assertTrue((await self.a.get("/api/v2/enrollment-policy")).json()["localAvailable"])
        self.assertFalse((await self.b.get("/api/v2/enrollment-policy")).json()["localAvailable"])
        self.assertFalse(self.wires)
        connect = "/api/v2/local-target/connect"
        command = {"operationId": str(uuid4())}
        self.assertEqual((await self.b.post(connect, json=command)).status_code, 404)
        self.assertEqual(
            (await self.a.post(connect, json={**command, "socket": "/fixture/elsewhere"})).status_code, 422
        )
        self.assertFalse(self.wires)
        target = await self.connected()
        base = f"/api/v2/targets/{target}"
        self.assertEqual(len(self.wires), 1)
        response = await self.a.get(base + "/threads")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["threads"][0]["id"], T)
        self.assertEqual((await self.a.get("/api/v2/threads")).json()["items"][0]["targetId"], target)
        self.assertEqual((await self.b.get(base + "/threads")).status_code, 404)
        self.assertEqual((await self.a.get(base + "/credentials")).status_code, 404)
        preferences = await self.a.get(base + "/preferences")
        self.assertEqual(preferences.status_code, 200, preferences.text)
        self.assertEqual(preferences.json()["data"]["pins"], [T])
        self.assertEqual(preferences.json()["revision"], 2)
        legacy = "/api/v2/local-target/legacy-operations"
        self.assertEqual((await self.b.get(legacy)).status_code, 404)
        self.assertEqual((await self.a.get(legacy)).json()["items"][0]["operationId"], self.legacy_id)
        self.assertEqual(
            (await self.a.post(f"{legacy}/{self.legacy_id}/review", json={"confirmed": True})).status_code,
            200,
        )
        self.assertEqual((await self.a.get(legacy)).json()["items"], [])
        self.assertEqual(hashlib.sha256(self.legacy.read_bytes()).hexdigest(), self.legacy_before)
        self.assertEqual((await self.a.post("/api/v2/local-target/disconnect", json={})).status_code, 200)
        self.assertEqual((await self.a.get(base)).json()["connectionState"], "offline")
        self.assertEqual(await self.connected(), target)
        self.assertEqual(len(self.wires), 2)
        self.assertEqual((await self.a.delete(base)).status_code, 200)
        self.assertEqual((await self.a.get(base + "/threads")).status_code, 404)
        self.assertEqual((await self.a.get("/api/v2/health/ready")).status_code, 200)
        self.assertFalse(any(method.startswith("turn/") for wire in self.wires for method, _ in wire.calls))

    async def test_two_devices_receive_one_native_request_and_send_one_response(self):
        target = await self.connected()
        wire = self.wires[0]
        manager = self.runtime.active[target].manager
        async with asyncio.timeout(3):
            while T not in manager.states or not manager.states[T].attached:
                await asyncio.sleep(0.01)
        await wire.q.put(
            json.dumps(
                {
                    "id": 42,
                    "method": "item/commandExecution/requestApproval",
                    "params": {"threadId": T, "command": "fixture", "availableDecisions": ["decline"]},
                }
            )
        )
        async with asyncio.timeout(3):
            while not manager.states[T].pending:
                await asyncio.sleep(0.01)
        other_device, _ = self.client(self.owner)
        root = f"/api/v2/targets/{target}/threads/{T}/interactions"
        key = (await self.a.get(root)).json()["pending"][0]["key"]
        self.assertEqual((await other_device.get(root)).json()["pending"][0]["key"], key)
        denial = {"connectionEpoch": manager.epoch, "operationId": str(uuid4()), "choice": "decline"}
        reply = root + "/" + key + "/responses"
        self.assertEqual((await self.a.post(reply, json=denial)).status_code, 409)
        self.assertFalse(wire.responses)
        old = "/api/v2/local-target/legacy-operations/" + self.legacy_id + "/review"
        self.assertEqual((await self.a.post(old, json={"confirmed": True})).status_code, 200)
        self.assertEqual(
            (await self.a.post(reply, json={**denial, "operationId": self.legacy_id})).status_code, 409
        )
        self.assertEqual((await self.a.post(reply, json=denial)).json()["state"], "awaiting_confirmation")
        results = await asyncio.gather(self.a.post(reply, json=denial), other_device.post(reply, json=denial))
        self.assertTrue(all(response.status_code == 200 for response in results))
        self.assertEqual(wire.responses, [{"id": 42, "result": {"decision": "decline"}}])
        await wire.q.put(
            json.dumps({"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}})
        )
        async with asyncio.timeout(2):
            while manager.states[T].pending:
                await asyncio.sleep(0.01)
        self.assertEqual((await other_device.get(root)).json()["pending"], [])
        self.runtime.active[target].touched = monotonic() - 901
        await asyncio.sleep(1.1)
        self.assertTrue(self.runtime.active[target].online)

    async def test_direct_ssh_and_local_can_coexist_with_no_per_target_approval(self):
        local = await self.connected()
        attempts = []

        def transport(binding, credential):
            attempts.append(binding.username)
            return FakeWire(binding.username)

        self.runtime.transport_factory = transport
        endpoint = "/api/v2/enroll-ssh"

        def enroll(username, host):
            return {
                "label": "Synthetic SSH",
                "address": host,
                "port": 22,
                "linuxUser": username,
                "credential": {"method": "password", "password": "synthetic", "operationId": str(uuid4())},
            }

        current = pwd.getpwuid(geteuid()).pw_name
        for address in ("127.0.0.1", "192.0.2.2"):
            self.assertEqual((await self.a.post(endpoint, json=enroll(current, address))).status_code, 409)
        self.assertEqual((await self.a.post(endpoint, json=enroll("nobody", "192.0.2.3"))).status_code, 403)
        self.assertFalse(attempts)
        body = enroll("nobody", "127.0.0.1")
        response = await self.a.post(endpoint, json=body)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["state"], "online")
        self.assertEqual((await self.b.post(endpoint, json=body)).status_code, 409)
        self.assertEqual(attempts, ["nobody"])
        self.assertTrue((await self.a.get("/api/v2/auth/session")).json()["canUseLocal"])
        self.assertFalse((await self.b.get("/api/v2/auth/session")).json()["canUseLocal"])
        self.assertTrue((await self.a.get("/api/v2/enrollment-policy")).json()["directOnly"])
        self.assertEqual(
            {row["id"] for row in (await self.a.get("/api/v2/targets")).json()["items"]},
            {local, response.json()["targetId"]},
        )

    async def test_local_requires_the_bound_admin_role_even_for_an_existing_target(self):
        target = await self.connected()
        admin, _ = self.client(self.admin)
        self.assertFalse((await admin.get("/api/v2/enrollment-policy")).json()["localAvailable"])
        with self.repo.db(write=True) as db:
            db.execute("UPDATE users SET platform_role='user' WHERE id=?", (self.owner["id"],))
        self.assertFalse((await self.a.get("/api/v2/auth/session")).json()["canUseLocal"])
        self.assertFalse((await self.a.get("/api/v2/enrollment-policy")).json()["localAvailable"])
        self.assertEqual((await self.a.get("/api/v2/targets")).json()["items"], [])
        base = f"/api/v2/targets/{target}"
        self.assertEqual((await self.a.get(base)).status_code, 404)
        self.assertEqual((await self.a.get(base + "/threads")).status_code, 404)
        self.assertEqual(
            (
                await self.a.post("/api/v2/local-target/connect", json={"operationId": str(uuid4())})
            ).status_code,
            404,
        )

    async def test_local_disabled_does_not_grant_ssh_access_to_the_service_account(self):
        with patch.dict(os.environ, {"CODEX_RC_LOCAL_ENABLED": "0"}, clear=True):
            self.assertIsNone(LocalTargetConfig.from_env())
        direct_hosts = self.runtime.registry.direct_hosts
        registry = TargetRegistry(self.repo, direct_hosts=direct_hosts)
        identity = self.app.state.auth.identity(self.b.cookies.get(COOKIE))
        linux_user = pwd.getpwuid(geteuid()).pw_name
        endpoint = ("127.0.0.1", 22)
        binding = ApprovedSSHBinding(
            *endpoint, linux_user, f"/home/{linux_user}/fixture.sock", direct_hosts.get(endpoint)
        )
        with self.assertRaises(Conflict):
            registry.check_enrollment(identity, binding)

    async def test_explicit_self_ssh_grant_is_owner_pin_and_socket_scoped(self):
        from dataclasses import replace

        direct_hosts = self.runtime.registry.direct_hosts
        identity = self.app.state.auth.identity(self.b.cookies.get(COOKIE))
        other = self.app.state.auth.identity(self.a.cookies.get(COOKIE))
        socket = self.runtime.registry.local.socket
        alias = socket.with_name("fixture-link.sock")
        alias.symlink_to(socket)
        endpoint = ("127.0.0.1", 22)
        binding = ApprovedSSHBinding(
            *endpoint, pwd.getpwuid(geteuid()).pw_name, str(alias), direct_hosts.get(endpoint)
        )
        grant = SelfSSHConfig(identity.user_id, endpoint, alias)
        registry = TargetRegistry(self.repo, direct_hosts=direct_hosts, self_ssh=grant)
        with self.assertRaises(Conflict):
            registry.check_enrollment(other, binding)
        with self.assertRaises(Conflict):
            registry.check_enrollment(identity, replace(binding, socket_path=str(socket)))
        with self.assertRaises(Conflict):
            registry.check_enrollment(identity, replace(binding, address="192.0.2.2"))
        self.assertIsNone(registry.check_enrollment(identity, binding))
        # Populate a verified synthetic binding; canonicalization changes only
        # the transport, not the persisted original binding or ownership.
        target = registry.enroll_verified(identity, "Fixture self SSH", binding, str(uuid4()))
        resolved = registry.resolve(identity, target)
        self.assertEqual(resolved.socket_path, str(socket))
        with self.assertRaises(KeyError):
            registry.resolve(other, target)
        with self.repo.db() as db:
            self.assertEqual(registry.owned_ssh(db, identity, target)["socket_path"], str(alias))
        # An alias cannot be repointed to another socket after deployment.
        alias.unlink()
        alias.symlink_to(socket.with_name("other.sock"))
        with self.assertRaises(Conflict):
            registry.resolve(identity, target)
        alias.unlink()
        alias.symlink_to(socket)
        socket.chmod(0o622)
        try:
            with self.assertRaises(Conflict):
                registry.resolve(identity, target)
        finally:
            socket.chmod(0o600)
        self.assertEqual(registry.resolve(identity, target).socket_path, str(socket))
        socket.parent.chmod(0o722)
        try:
            with self.assertRaises(Conflict):
                registry.resolve(identity, target)
        finally:
            socket.parent.chmod(0o700)
        with self.assertRaises(ValueError):
            TargetRegistry(self.repo, self.runtime.registry.local, direct_hosts=direct_hosts, self_ssh=grant)

    async def test_self_ssh_configuration_requires_all_fields(self):
        with patch.dict(os.environ, {"CODEX_RC_SELF_SSH_OWNER_USER_ID": self.viewer["id"]}, clear=True):
            with self.assertRaises(ValueError):
                SelfSSHConfig.from_env()
        with patch.dict(
            os.environ,
            {
                "CODEX_RC_SELF_SSH_OWNER_USER_ID": self.viewer["id"],
                "CODEX_RC_SELF_SSH_ENDPOINT": "127.0.0.1",
                "CODEX_RC_SELF_SSH_SOCKET": str(self.runtime.registry.local.socket),
            },
            clear=True,
        ):
            grant = SelfSSHConfig.from_env()
            self.assertEqual(grant.owner, self.viewer["id"])
            self.assertEqual(grant.endpoint, ("127.0.0.1", 22))

    async def test_explicit_self_ssh_connect_uses_existing_authorization_and_canonical_socket(self):
        direct = self.runtime.registry.direct_hosts
        socket = self.runtime.registry.local.socket
        alias = socket.with_name("fixture-ssh.sock")
        alias.symlink_to(socket)
        owner = self.app.state.auth.identity(self.b.cookies.get(COOKIE))
        root = socket.parent
        config = CentralConfig(
            self.repo.path,
            b"l" * 32,
            frozenset({ORIGIN}),
            root,
            root,
            root,
            ssh_hosts=direct.pins,
            ssh_direct_only=True,
            self_ssh=SelfSSHConfig(owner.user_id, ("127.0.0.1", 22), alias),
        )
        app = create_central_app(config)
        runtime = app.state.connections
        self.addAsyncCleanup(runtime.close)
        binding = ApprovedSSHBinding(
            "127.0.0.1", 22, pwd.getpwuid(geteuid()).pw_name, str(alias), direct.get(("127.0.0.1", 22))
        )
        target = runtime.registry.enroll_verified(owner, "Fixture self SSH", binding, str(uuid4()))
        wires = []

        def transport(resolved, credential):
            self.assertEqual(resolved.socket_path, str(socket))
            wire = FakeWire("Self SSH fixture")
            wires.append(wire)
            return wire

        runtime.transport_factory = transport
        async with (
            httpx.AsyncClient(
                base_url=ORIGIN,
                headers={"Origin": ORIGIN},
                cookies={COOKIE: self.a.cookies.get(COOKIE)},
                transport=httpx.ASGITransport(app=app),
            ) as other,
            httpx.AsyncClient(
                base_url=ORIGIN,
                headers={"Origin": ORIGIN},
                cookies={COOKIE: self.b.cookies.get(COOKIE)},
                transport=httpx.ASGITransport(app=app),
            ) as web,
        ):
            path = f"/api/v2/targets/{target}"
            body = {"method": "password", "password": "synthetic", "operationId": str(uuid4())}
            self.assertEqual((await other.post(path + "/connect", json=body)).status_code, 404)
            self.assertFalse(wires)
            response = await web.post(path + "/connect", json=body)
            self.assertEqual(response.status_code, 202, response.text)
            async with asyncio.timeout(3):
                while not runtime.active[target].online:
                    await asyncio.sleep(0.01)
            self.assertEqual((await web.get(path + "/status")).json()["state"], "online")
            self.assertEqual((await other.get(path + "/threads")).status_code, 404)
            self.assertFalse((await web.get("/api/v2/enrollment-policy")).json()["localAvailable"])
            self.assertEqual(len(wires), 1)
            self.assertFalse(any(method.startswith("turn/") for method, _ in wires[0].calls))
