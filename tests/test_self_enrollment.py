"""Self-service uses only deployment-pinned SSH and mock Codex servers."""

import asyncio
from base64 import b64encode
import hmac
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from time import time
from uuid import uuid4

import asyncssh
import httpx
from browser_client import PREFIX
from browser_client import AsyncBrowserClient

from codex_rc.central.config import CentralConfig
from codex_rc.central.ownership import SocketInventory, activate_inventory
from codex_rc.central.ssh_connector import KeyAuth, PasswordAuth
from codex_rc.central.schemas import PrivateKeyConnect
from codex_rc.central.ssh_credentials import temporary_credential
from codex_rc.central.vault import initialize_vault_key, CredentialVault, VaultUnavailable
from codex_rc.central.repository import CentralRepository
from codex_rc.central.registry import TargetRegistry
from codex_rc.central.trusted_hosts import (
    DirectSSHHosts,
    RemoteOnlySSHHosts,
    canonical_host_key,
    load_trusted_hosts,
    load_user_known_hosts,
)
from codex_rc.central.web import create_central_app
from browser_client import COOKIE
from codex_rc.transport import TransportFailure
from codex_rc.passwords import hash_password
from codex_rc.platform import host
from central_catalog_fixture import FakeWire


class TrustedHostsTests(unittest.TestCase):
    def test_user_known_hosts_support_exact_and_hashed_pins_without_wildcard_grants(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "known_hosts"
            key = canonical_host_key(asyncssh.generate_private_key("ssh-ed25519").export_public_key())
            other = canonical_host_key(asyncssh.generate_private_key("ssh-ed25519").export_public_key())
            salt = b"s" * 20
            digest = hmac.digest(salt, b"[192.0.2.10]:2222", "sha1")
            hashed = f"|1|{b64encode(salt).decode()}|{b64encode(digest).decode()}"
            path.write_text(
                f"{hashed} {key}\n192.0.2.11 {key}\n127.0.0.1 {other}\n"
                f"192.0.2.12 {key}\n@revoked 192.0.2.12 {key}\n192.0.2.* {key}\n"
                f"192.0.2.13 {key}\n192.0.2.13 {other}\n"
            )
            path.chmod(0o600)
            pins = DirectSSHHosts({("127.0.0.1", 22): key}, load_user_known_hosts(path))
            self.assertEqual(pins.get(("127.0.0.1", 22)), key)
            self.assertEqual(pins.get(("192.0.2.10", 2222)), key)
            self.assertEqual(pins.get(("192.0.2.11", 22)), key)
            for endpoint in (
                ("192.0.2.10", 22),
                ("192.0.2.11", 2222),
                ("192.0.2.12", 22),
                ("192.0.2.13", 22),
                ("192.0.2.14", 22),
            ):
                self.assertIsNone(pins.get(endpoint))

    def test_encrypted_private_key_with_bounded_parameters(self):
        # The deliberately low-cost legacy key is an import fixture only.
        with self.assertWarnsRegex(UserWarning, r"bcrypt\.kdf\(\) called with only 16 round"):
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
        local = None
        if sys.platform == "win32":
            local = host.default_state_directory().parent.parent / "codex-rc-tests"
            host.ensure_private_directory(local, parents=True, exist_ok=True)
        directory = tempfile.TemporaryDirectory(dir=local)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        if local is not None:
            self.root = self.root / "state"
            host.ensure_private_directory(self.root)
        self.origin = "https://localhost:6202"
        key = canonical_host_key(asyncssh.generate_private_key("ssh-ed25519").export_public_key())
        second = canonical_host_key(asyncssh.generate_private_key("ssh-ed25519").export_public_key())
        self.windows_key = canonical_host_key(
            asyncssh.generate_private_key("ssh-ed25519").export_public_key()
        )
        self.windows_pins = {("192.0.2.40", 22): self.windows_key, ("192.0.2.41", 22): self.windows_key}
        self.pins = {("192.0.2.10", 22): key, ("192.0.2.11", 2222): second}
        self.app = create_central_app(
            CentralConfig(
                self.root / "central.db",
                b"d" * 32,
                frozenset({self.origin}),
                self.root,
                self.root,
                self.root,
                ssh_hosts=self.pins,
                windows_ssh_hosts=self.windows_pins,
            )
        )
        self.repo = self.app.state.repository
        self.runtime = self.app.state.connections
        self.addAsyncCleanup(self.runtime.close)
        self.wires = []
        self.credentials = []
        self.fail_catalog = False

        def transport(binding, credential, **kwargs):
            self.credentials.append(type(credential))
            wire = FakeWire(binding.username)
            wire.fail_catalog = self.fail_catalog
            self.wires.append((binding, wire))
            return wire

        self.runtime.transport_factory = transport
        self.a, self.ida = self.client(self.repo.bootstrap_admin("fixture-alice", "hash"))
        self.b, self.idb = self.client(self.repo.create_user("fixture-bob", "hash"))

    def client(self, user, *, token=None):
        token = token or "fixture-" + user["id"]
        self.repo.issue(user["id"], "hash", self.app.state.auth.digest(token), time() + 600)
        web = AsyncBrowserClient(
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

    async def wait_online(self, target):
        async with asyncio.timeout(3):
            while not (self.runtime.active.get(target) and self.runtime.active[target].online):
                await asyncio.sleep(0.01)

    async def test_windows_host_rechecks_remote_identity_before_enrollment_and_restore(self):
        registry = self.runtime.registry
        addresses = {"127.0.0.1", "192.0.2.11"}
        registry.remote_guard = RemoteOnlySSHHosts(
            {endpoint: canonical_host_key(key) for endpoint, key in self.pins.items()},
            {endpoint: canonical_host_key(key) for endpoint, key in self.windows_pins.items()},
            local_addresses=lambda: frozenset(addresses),
            local_public_key=lambda: self.windows_key,
        )
        initialize_vault_key(registry, self.root)

        enrollment = "/api/v2/enroll-ssh"
        local = await self.a.post(enrollment, json=self.body("192.0.2.11", 2222))
        self.assertEqual(local.status_code, 409, local.text)
        loopback_key = self.body("192.0.2.41")
        loopback_key["windowsUser"] = loopback_key.pop("linuxUser")
        alias = await self.a.post("/api/v2/enroll-windows-ssh", json=loopback_key)
        self.assertEqual(alias.status_code, 409, alias.text)
        saved_addresses = addresses.copy()
        addresses.clear()
        unverifiable = await self.a.post(enrollment, json=self.body())
        self.assertEqual(unverifiable.status_code, 409, unverifiable.text)
        self.assertFalse(self.wires)
        addresses.update(saved_addresses)

        body = self.body()
        body["credential"]["remember"] = True
        remote = await self.a.post(enrollment, json=body)
        self.assertEqual(remote.status_code, 201, remote.text)
        target = remote.json()["targetId"]
        await self.wait_online(target)
        initial_epoch = self.runtime.active[target].manager.epoch
        await self.runtime.stop(target)

        addresses.add("192.0.2.10")
        path = f"/api/v2/targets/{target}"
        explicit = await self.a.post(path + "/connect", json=self.body()["credential"])
        self.assertEqual(explicit.status_code, 409, explicit.text)
        reconnect = await self.a.post(path + "/reconnect", json={"operationId": str(uuid4())})
        self.assertEqual(reconnect.status_code, 409, reconnect.text)
        self.runtime.restore_after_login(self.ida, self.root)
        self.assertNotIn(target, self.runtime.active)
        self.assertEqual(len(self.wires), 1)

        addresses.remove("192.0.2.10")
        self.runtime.restore_after_login(self.ida, self.root)
        await self.wait_online(target)
        self.assertNotEqual(self.runtime.active[target].manager.epoch, initial_epoch)
        self.assertEqual(len(self.wires), 2)

    async def test_user_cleanup_only_stops_preexisting_connection_attempts(self):
        previous = await self.a.post("/api/v2/enroll-ssh", json=self.body())
        self.assertEqual(previous.status_code, 201, previous.text)
        previous_target = previous.json()["targetId"]
        reservation = ("inventory", "fixture-retiring-enrollment")
        started, cancelled, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def old_enrollment():
            try:
                started.set()
                await asyncio.Future()
            finally:
                cancelled.set()
                await release.wait()
                self.runtime.enrolling.pop(reservation, None)

        pending = asyncio.create_task(old_enrollment())
        self.runtime.enrolling[reservation] = (self.ida.user_id, pending)
        await started.wait()
        self.repo.revoke(self.ida.user_id, self.ida.device_id)
        cleanup = asyncio.create_task(self.runtime.stop_user(self.ida.user_id))
        try:
            await asyncio.wait_for(cancelled.wait(), 3)
            token = "replacement-login-fixture"
            auth = self.app.state.auth
            device = self.repo.issue(self.ida.user_id, "hash", auth.digest(token), time() + 600)
            async with AsyncBrowserClient(
                base_url=self.origin,
                transport=httpx.ASGITransport(app=self.app),
                headers={"origin": self.origin, "X-RC-Device": device},
                cookies={COOKIE: token},
            ) as web:
                replacement = await web.post("/api/v2/enroll-ssh", json=self.body(user="beta"))
                self.assertEqual(replacement.status_code, 201, replacement.text)
                target = replacement.json()["targetId"]
                entry = self.runtime.active[target]
        finally:
            release.set()
            await asyncio.wait_for(cleanup, 3)
        self.assertNotIn(previous_target, self.runtime.active)
        self.assertIs(self.runtime.active.get(target), entry)
        self.assertTrue(entry.online)
        self.assertFalse(entry.rpc.closed.is_set())

    async def test_windows_enrollment_uses_pins_and_rejects_conflicting_aliases(self):
        endpoint = "/api/v2/enroll-windows-ssh"

        def request(address="192.0.2.40", name="Fixture"):
            body = self.body(address, user=name)
            body["windowsUser"] = body.pop("linuxUser")
            return body

        self.assertTrue((await self.a.get("/api/v2/enrollment-policy")).json()["windowsAvailable"])
        for body, status in (
            (request("192.0.2.10"), 403),
            (request(name="DOMAIN\\Fixture"), 422),
            (request() | {"command": "unexpected"}, 422),
            (request() | {"socketPath": "unexpected"}, 422),
        ):
            self.assertEqual((await self.b.post(endpoint, json=body)).status_code, status)
        self.assertEqual(self.wires, [])
        response = await self.b.post(endpoint, json=request())
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        self.assertEqual(result["binding"]["sshPlatform"], "windows")
        self.assertEqual(result["binding"]["linuxUser"], "fixture")
        self.assertTrue(self.wires[0][0].windows)
        target = "/api/v2/targets/" + result["targetId"]
        self.assertEqual((await self.a.get(target + "/status")).status_code, 404)
        self.assertEqual(
            (await self.a.post(endpoint, json=request("192.0.2.41", "another"))).status_code, 409
        )
        self.assertEqual((await self.b.post(endpoint, json=request(name="FIXTURE"))).status_code, 409)
        self.pins["192.0.2.40", 22] = self.windows_key
        self.assertEqual(
            (await self.a.post("/api/v2/enroll-ssh", json=self.body("192.0.2.40"))).status_code, 409
        )
        self.assertEqual(len(self.wires), 1)
        self.assertEqual((await self.b.post(target + "/disconnect")).status_code, 200)
        self.assertEqual(
            (await self.b.post(target + "/connect", json=request()["credential"])).status_code, 202
        )
        await self.wait_online(result["targetId"])
        self.assertTrue(self.wires[1][0].windows)
        self.assertEqual((await self.b.post(target + "/disconnect")).status_code, 200)
        self.runtime.registry.windows_hosts.clear()
        self.assertEqual(
            (await self.b.post(target + "/connect", json=request()["credential"])).status_code, 409
        )
        self.assertEqual(len(self.wires), 2)

    async def test_windows_targets_on_the_new_host_cannot_reuse_saved_credentials(self):
        addresses = {"127.0.0.1"}
        registry = self.runtime.registry
        registry.remote_guard = RemoteOnlySSHHosts(
            self.pins,
            self.windows_pins,
            local_addresses=lambda: frozenset(addresses),
            local_public_key=lambda: None,
        )
        initialize_vault_key(registry, self.root)
        body = self.body("192.0.2.40", user="fixture")
        body["windowsUser"] = body.pop("linuxUser")
        body["credential"]["remember"] = True
        response = await self.a.post("/api/v2/enroll-windows-ssh", json=body)
        self.assertEqual(response.status_code, 201, response.text)
        target = response.json()["targetId"]
        await self.wait_online(target)
        initial = self.runtime.active[target].manager.epoch
        await self.runtime.stop(target)

        addresses.add(body["address"])
        path = f"/api/v2/targets/{target}"
        explicit = await self.a.post(
            path + "/connect",
            json=body["credential"] | {"operationId": str(uuid4())},
        )
        self.assertEqual(explicit.status_code, 409, explicit.text)
        quick = await self.a.post(path + "/reconnect", json={"operationId": str(uuid4())})
        self.assertEqual(quick.status_code, 409, quick.text)
        self.runtime.restore_after_login(self.ida, self.root)
        self.assertNotIn(target, self.runtime.active)
        self.assertEqual(len(self.wires), 1)

        addresses.remove(body["address"])
        self.runtime.restore_after_login(self.ida, self.root)
        await self.wait_online(target)
        self.assertNotEqual(self.runtime.active[target].manager.epoch, initial)
        self.assertEqual(len(self.wires), 2)

    async def test_remote_directory_is_preserved_and_reauthorized_at_creation(self):
        # The peers use documentation addresses and synthetic SSH host keys.
        # Exercise the same remote guard on both native CI hosts.
        guard = self.runtime.registry.remote_guard or RemoteOnlySSHHosts(
            self.pins, self.windows_pins, local_addresses=lambda: frozenset(), local_public_key=lambda: None
        )
        guard.local_addresses = lambda: frozenset({"127.0.0.1"})
        guard.local_public_key = lambda: None
        self.runtime.registry.remote_guard = guard
        linux = self.body()
        windows = self.body("192.0.2.40", user="fixture")
        windows["windowsUser"] = windows.pop("linuxUser")
        for mode, body, cwd, alternate in (
            ("ssh", linux, "/fixture/合成 Project", "/fixture/another"),
            ("windows-ssh", windows, r"D:\合成 Project\测试", "D:/合成 Project/测试"),
        ):
            with self.subTest(target_type=mode):
                response = await self.a.post("/api/v2/enroll-" + mode, json=body)
                self.assertEqual(response.status_code, 201, response.text)
                target = "/api/v2/targets/" + response.json()["targetId"]
                wire = self.wires[-1][1]
                wire.cwd = cwd
                first = (await self.a.get(target + "/directories")).json()
                self.assertEqual(first["paths"], [cwd])
                self.assertEqual((await self.b.get(target + "/directories")).status_code, 404)
                next_page = await self.a.get(target + "/directories", params={"cursor": first["nextCursor"]})
                self.assertEqual(next_page.json()["paths"], [cwd])
                self.assertIsNone(next_page.json()["nextCursor"])

                def payload(path):
                    return {"cwd": path, "operationId": str(uuid4()), "connectionEpoch": first["epoch"]}

                changed = await self.a.post(target + "/threads", json=payload(alternate))
                self.assertEqual(changed.json()["state"], "rejected")
                self.assertFalse(any(method == "fs/getMetadata" for method, _ in wire.calls))
                created = await self.a.post(target + "/threads", json=payload(cwd))
                self.assertEqual(created.json()["state"], "confirmed")
                self.assertEqual(
                    [
                        call
                        for call in wire.calls
                        if call[0] in {"fs/getMetadata", "thread/start", "turn/start"}
                    ],
                    [("fs/getMetadata", {"path": cwd}), ("thread/start", {"cwd": cwd})],
                )

    async def test_windows_policy_rejects_loopback_and_strict_ownership(self):
        from unittest.mock import patch

        endpoint = "/api/v2/enroll-windows-ssh"
        data = self.body("127.0.0.1", user="fixture")
        data["windowsUser"] = data.pop("linuxUser")
        pin = canonical_host_key(self.windows_key)
        self.runtime.registry.windows_hosts["127.0.0.1", 22] = pin
        self.assertEqual((await self.b.post(endpoint, json=data)).status_code, 409)
        self.runtime.registry.local_guard.loopback_keys.add(pin)
        self.assertEqual(
            (await self.b.post(endpoint, json=data | {"address": "192.0.2.40"})).status_code, 409
        )
        self.runtime.registry.local_guard.loopback_keys.remove(pin)
        with (
            patch("codex_rc.central.registry.has_policy", return_value=True),
            patch("codex_rc.central.environments.has_policy", return_value=True),
        ):
            self.assertFalse((await self.b.get("/api/v2/enrollment-policy")).json()["windowsAvailable"])
            self.assertEqual(
                (await self.b.post(endpoint, json=data | {"address": "192.0.2.40"})).status_code, 409
            )
        self.assertEqual(self.wires, [])

    async def test_offboarding_rolls_back_and_retries_with_other_owner_online(self):
        from unittest.mock import patch

        key = initialize_vault_key(self.runtime.registry, self.root)
        survivor = (await self.a.post("/api/v2/enroll-ssh", json=self.body())).json()["targetId"]
        body = self.body("192.0.2.11", 2222, "beta")
        body["credential"]["remember"] = True
        target = (await self.b.post("/api/v2/enroll-ssh", json=body)).json()["targetId"]
        vault = CredentialVault(self.runtime.registry, key)
        vault.generate(self.idb, target, 0)
        vault.prepare_rotation(self.idb, target, 1)
        with self.repo.db(write=True) as db:
            db.execute(
                "INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at) VALUES (?,?,?,'fixture-unknown','thread','message','digest','submitting',1,1)",
                (target, self.idb.workspace_id, self.idb.user_id),
            )
            db.execute(
                "INSERT INTO central_push_subscriptions VALUES(?,?,?,?)",
                (self.idb.device_id, self.idb.user_id, "fixture-digest", "fixture-private"),
            )
            db.execute(
                "CREATE TRIGGER fail_departure BEFORE DELETE ON target_grants BEGIN SELECT RAISE(ABORT,'synthetic interruption'); END"
            )
        endpoint = f"/api/v2/admin/users/{self.idb.user_id}/offboard"
        self.assertEqual((await self.b.post(endpoint)).status_code, 403)
        self.assertEqual((await self.a.post(endpoint)).status_code, 503)
        self.assertTrue(self.repo.active_device(self.idb.user_id, self.idb.device_id))
        self.assertTrue(self.runtime.active[target].online)
        with self.repo.db(write=True) as db:
            db.execute("DROP TRIGGER fail_departure")
        entered = asyncio.Event()

        async def delayed(*args):
            entered.set()
            await asyncio.Event().wait()

        with patch.object(self.runtime, "verify_catalog", delayed):
            new = asyncio.create_task(self.b.post("/api/v2/enroll-ssh", json=self.body(user="pending")))
            await asyncio.wait_for(entered.wait(), 3)
            response = await self.a.post(endpoint)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.json()["departed"])
            self.assertEqual((await asyncio.wait_for(new, 3)).status_code, 403)
        self.assertFalse(self.runtime.enrolling)
        self.assertNotIn(target, self.runtime.active)
        self.assertTrue(self.runtime.active[survivor].online)
        self.assertEqual((await self.a.post(endpoint)).json(), response.json())
        self.assertEqual(
            (
                await self.a.patch(f"/api/v2/admin/users/{self.idb.user_id}", json={"enabled": True})
            ).status_code,
            409,
        )
        self.assertEqual((await self.b.get("/api/v2/targets")).status_code, 401)
        with self.repo.db() as db:
            for table in (
                "candidate_credentials",
                "target_credentials",
                "target_passwords",
                "central_push_subscriptions",
            ):
                self.assertFalse(db.execute(f"SELECT 1 FROM {table}").fetchone(), table)
            self.assertEqual(
                db.execute("SELECT state FROM central_operations WHERE target_id=?", (target,)).fetchone()[0],
                "unknown",
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM audit WHERE action='user.offboard'").fetchone()[0], 1
            )
            self.assertEqual(
                {r[0] for r in db.execute("SELECT kind FROM revocations")},
                {"user", "device", "binding", "target", "departure"},
            )
        replacement = (
            await self.a.post("/api/v2/enroll-ssh", json=self.body("192.0.2.11", 2222, "beta"))
        ).json()["targetId"]
        self.assertNotEqual(replacement, target)
        self.assertFalse(
            any(
                method in {"turn/interrupt", "thread/archive", "thread/delete"}
                for _, wire in self.wires
                for method, _ in wire.calls
            )
        )

    async def test_fresh_login_restores_only_verified_saved_owner_connections(self):
        initialize_vault_key(self.runtime.registry, self.root)

        async def enroll(web, name, remember):
            body = self.body(user=name)
            body["credential"]["remember"] = remember
            result = await web.post("/api/v2/enroll-ssh", json=body)
            self.assertEqual(result.status_code, 201, result.text)
            return result.json()["targetId"]

        remembered = await enroll(self.a, "remembered", True)
        manual = await enroll(self.a, "manual", False)
        dedicated = await enroll(self.a, "dedicated", False)
        other = await enroll(self.b, "other", True)
        key_path = f"/api/v2/targets/{dedicated}"
        await self.runtime.stop(dedicated)
        created = await self.a.post(key_path + "/credentials", json={})
        self.assertEqual(created.status_code, 201, created.text)
        revision = created.json()["revision"]
        connected = await self.a.post(
            key_path + "/connect",
            json={"method": "dedicated", "revision": revision, "operationId": str(uuid4())},
        )
        self.assertEqual(connected.status_code, 202, connected.text)
        await self.wait_online(dedicated)
        for target in (remembered, manual, dedicated, other):
            await self.runtime.stop(target)
        self.wires.clear()
        self.credentials.clear()
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE users SET password_hash=? WHERE id=?",
                (hash_password("synthetic-login-password"), self.ida.user_id),
            )
        async with AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
        ) as login:
            body = {"username": self.ida.username, "password": "synthetic-login-password"}
            self.assertEqual((await login.post("/api/v2/auth/login", json=body)).status_code, 200)
            await self.wait_online(remembered)
            await self.wait_online(dedicated)
            self.assertEqual(set(self.runtime.active), {remembered, dedicated})
            self.assertCountEqual(self.credentials, [PasswordAuth, KeyAuth])
            # A second login must not replace already-online transports.
            entries = dict(self.runtime.active)
            login.cookies.clear()  # Independent browser profile
            self.assertEqual((await login.post("/api/v2/auth/login", json=body)).status_code, 200)
            self.assertEqual(self.runtime.active, entries)
            # Disconnect and read-only refresh do not reconnect or create turns.
            root = f"/api/v2/targets/{remembered}"
            self.assertEqual((await login.post(root + "/disconnect", json={})).status_code, 200)
            self.assertEqual((await login.get("/api/v2/auth/session")).status_code, 200)
            self.assertEqual((await login.get("/api/v2/targets")).status_code, 200)
            self.assertNotIn(remembered, self.runtime.active)
            # A different authenticated device must honor the shared disconnect.
            login.cookies.clear()  # Independent browser profile
            self.assertEqual((await login.post("/api/v2/auth/login", json=body)).status_code, 200)
            self.assertNotIn(remembered, self.runtime.active)
            saved = (await login.get(root + "/credentials")).json()["savedPassword"]
            self.assertEqual(
                (
                    await login.delete(root + "/saved-password", params={"revision": saved["revision"]})
                ).status_code,
                200,
            )
            login.cookies.clear()  # Independent browser profile
            self.assertEqual((await login.post("/api/v2/auth/login", json=body)).status_code, 200)
            self.assertEqual(set(self.runtime.active), {dedicated})
            self.assertEqual(len(self.wires), 2)
            self.assertFalse(
                any(
                    method.startswith("turn/") or method == "thread/resume"
                    for _, wire in self.wires
                    for method, _ in wire.calls
                )
            )

    async def test_remembered_workbench_restores_and_subscribes_only_loaded_owner_threads(self):
        from test_sessions import T

        initialize_vault_key(self.runtime.registry, self.root)

        async def enroll(web, name, remember):
            body = self.body(user=name)
            body["credential"]["remember"] = remember
            result = await web.post("/api/v2/enroll-ssh", json=body)
            self.assertEqual(result.status_code, 201, result.text)
            return result.json()["targetId"]

        live = await enroll(self.a, "live", True)
        historical = await enroll(self.a, "historical", True)
        manual = await enroll(self.a, "unsaved", False)
        other = await enroll(self.b, "other", True)
        for target in (live, historical, manual, other):
            await self.runtime.stop(target)
        factory = self.runtime.transport_factory

        def transport(binding, credential, **kwargs):
            wire = factory(binding, credential, **kwargs)
            if binding.username == "historical":
                wire.unloaded.add(T)
            return wire

        self.runtime.transport_factory = transport
        self.wires.clear()
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE web_sessions SET issued_at=? WHERE device_id=?", (time() - 1800, self.ida.device_id)
            )
        token = self.a.cookies.get(COOKIE)
        owner = self.app.state.auth.identity(token)
        self.assertIsNotNone(owner)
        with self.repo.db() as db, self.assertRaises(PermissionError):
            self.runtime.registry.require_active(db, self.ida)

        async def open_workspace(device=None):
            incoming, outgoing = asyncio.Queue(), asyncio.Queue()
            scope = {
                "type": "websocket",
                "path": PREFIX + "/events",
                "root_path": "",
                "scheme": "wss",
                "query_string": b"",
                "http_version": "1.1",
                "headers": [
                    (b"host", b"localhost:6202"),
                    (b"origin", self.origin.encode()),
                    (b"cookie", f"{COOKIE}={token}".encode()),
                ],
                "subprotocols": ["codex-rc-v2", "device." + (device or owner.device_id)],
                "client": ("127.0.0.1", 1234),
                "server": ("localhost", 6202),
            }
            task = asyncio.create_task(self.app(scope, incoming.get, outgoing.put))
            await incoming.put({"type": "websocket.connect"})
            first = await asyncio.wait_for(outgoing.get(), 2)
            return task, incoming, first

        task, incoming, first = await open_workspace("foreign-device")
        self.assertEqual(first["type"], "websocket.close")
        await task
        self.assertFalse(self.runtime.active)

        task, incoming, first = await open_workspace()
        try:
            self.assertEqual(first["type"], "websocket.accept")
            await self.wait_online(live)
            await self.wait_online(historical)
            async with asyncio.timeout(5):
                while not (
                    self.runtime.active[live].manager.states.get(T)
                    and self.runtime.active[live].manager.states[T].attached
                    and any(
                        m == "thread/loaded/list"
                        for b, w in self.wires
                        if b.username == "historical"
                        for m, _ in w.calls
                    )
                ):
                    await asyncio.sleep(0.02)
            self.assertEqual(set(self.runtime.active), {live, historical})
            self.assertEqual(len(self.wires), 2)
            self.assertTrue(
                any(m == "thread/resume" for b, w in self.wires if b.username == "live" for m, _ in w.calls)
            )
            self.assertFalse(
                any(
                    m == "thread/resume"
                    for b, w in self.wires
                    if b.username == "historical"
                    for m, _ in w.calls
                )
            )
            self.assertFalse(any(m.startswith("turn/") for _, w in self.wires for m, _ in w.calls))
        finally:
            await incoming.put({"type": "websocket.disconnect", "code": 1000})
            await asyncio.wait_for(task, 3)

        # Reloading the workspace restores a transport lost after server restart,
        # but never silently undoes a manual disconnect in the existing login.
        await self.runtime.stop(live)
        self.assertEqual((await self.a.post(f"/api/v2/targets/{historical}/disconnect")).status_code, 200)
        task, incoming, first = await open_workspace()
        try:
            self.assertEqual(first["type"], "websocket.accept")
            await self.wait_online(live)
            self.assertEqual(set(self.runtime.active), {live})
            self.assertEqual(len(self.wires), 3)
        finally:
            await incoming.put({"type": "websocket.disconnect", "code": 1000})
            await asyncio.wait_for(task, 3)

    async def test_password_change_gate_and_failed_restore_do_not_block_other_targets(self):
        initialize_vault_key(self.runtime.registry, self.root)
        targets = {}
        for name in ("failing", "healthy"):
            body = self.body(user=name)
            body["credential"]["remember"] = True
            result = await self.a.post("/api/v2/enroll-ssh", json=body)
            self.assertEqual(result.status_code, 201, result.text)
            targets[name] = result.json()["targetId"]
            await self.runtime.stop(targets[name])
        self.wires.clear()
        factory = self.runtime.transport_factory

        def selective_failure(binding, credential, **kwargs):
            wire = factory(binding, credential, **kwargs)
            wire.fail_catalog = binding.username == "failing"
            return wire

        self.runtime.transport_factory = selective_failure
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE users SET password_hash=?,must_change_password=1 WHERE id=?",
                (hash_password("synthetic-initial-password"), self.ida.user_id),
            )
        async with AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
        ) as login:
            response = await login.post(
                "/api/v2/auth/login",
                json={"username": self.ida.username, "password": "synthetic-initial-password"},
            )
            self.assertEqual(response.status_code, 200)
            self.assertFalse(self.wires)
            self.assertTrue((await login.get("/api/v2/auth/session")).json()["mustChangePassword"])
            response = await login.post(
                "/api/v2/auth/password",
                json={
                    "currentPassword": "synthetic-initial-password",
                    "newPassword": "synthetic-replacement-password",
                    "remember": True,
                },
            )
            self.assertEqual(response.status_code, 200, response.text)
            await self.wait_online(targets["healthy"])
            async with asyncio.timeout(3):
                while targets["failing"] in self.runtime.active:
                    await asyncio.sleep(0.01)
            self.assertEqual(
                (await login.get(f"/api/v2/targets/{targets['failing']}/status")).json()["state"],
                "failed",
            )
            self.assertEqual(set(self.runtime.active), {targets["healthy"]})
            await login.get("/api/v2/auth/session")
            await login.get("/api/v2/targets")
            self.assertEqual(len(self.wires), 2)

    async def test_verified_loss_recovery_respects_manual_disconnect_and_failed_handshake(self):
        initialize_vault_key(self.runtime.registry, self.root)

        async def enroll(name, remember):
            body = self.body(user=name)
            body["credential"]["remember"] = remember
            response = await self.a.post("/api/v2/enroll-ssh", json=body)
            self.assertEqual(response.status_code, 201, response.text)
            return response.json()["targetId"], self.wires[-1][1]

        async def until(predicate):
            async with asyncio.timeout(4):
                while not predicate():
                    await asyncio.sleep(0.01)

        cancelled, cancelled_wire = await enroll("cancelled", True)
        unsaved, unsaved_wire = await enroll("unsaved", False)
        failed, failed_wire = await enroll("failed", True)
        changed, changed_wire = await enroll("changed", True)
        healthy_count = len(self.wires)
        with patch("codex_rc.central.runtime.RECOVERY_OFFSETS", (0.3, 0.5)):
            await cancelled_wire.q.put(None)
            await until(lambda: cancelled in self.runtime.recovering)
            path = f"/api/v2/targets/{cancelled}"
            status = (await self.a.get(path + "/status")).json()
            self.assertEqual((status["state"], status["errorCode"]), ("connecting", "codex_connection_lost"))
            self.assertIsNotNone(status["lastVerifiedAt"])
            self.assertEqual((await self.a.get(path)).json()["connectionState"], status["state"])
            self.assertEqual(status["connectionEpoch"], self.runtime.recovering[cancelled].epoch)
            stale = await self.a.post(path + "/disconnect", json={"connectionEpoch": "obsolete"})
            self.assertEqual(stale.status_code, 409)
            self.assertIn(cancelled, self.runtime.recovering)
            disconnected = (
                await self.a.post(path + "/disconnect", json={"connectionEpoch": status["connectionEpoch"]})
            ).json()
            self.assertEqual((disconnected["state"], disconnected["errorCode"]), ("offline", None))
            self.assertNotEqual(disconnected["operationId"], status["operationId"])
            self.assertEqual(disconnected["lastVerifiedAt"], status["lastVerifiedAt"])
            self.assertEqual((await self.a.get(path)).json()["connectionState"], "offline")
            await unsaved_wire.q.put(None)
            await until(lambda: unsaved not in self.runtime.active)
            self.assertNotIn(unsaved, self.runtime.recovering)
            await changed_wire.q.put(json.dumps({"method": "account/updated", "params": {}}))
            await until(lambda: changed not in self.runtime.active)
            self.assertNotIn(changed, self.runtime.recovering)
            self.assertEqual(
                (await self.a.get(f"/api/v2/targets/{changed}/status")).json()["errorCode"],
                "codex_account_changed",
            )
            self.fail_catalog = True
            await failed_wire.q.put(None)
            await until(lambda: len(self.wires) == healthy_count + 1)
            await until(lambda: failed not in self.runtime.active and failed not in self.runtime.recovering)
            await asyncio.sleep(0.4)
            self.assertEqual(len(self.wires), healthy_count + 1)
            # Refreshing this still-valid login must not retry a failed new
            # verification, wake a history, or undo its explicit disconnect.
            self.runtime.restore_after_login(self.ida, self.root)
            await asyncio.sleep(0.1)
            self.assertEqual(len(self.wires), healthy_count + 1)
            self.assertFalse(self.runtime.active)

    async def test_manual_connection_replaces_queued_recovery(self):
        initialize_vault_key(self.runtime.registry, self.root)
        body = self.body()
        body["credential"]["remember"] = True
        enrolled = await self.a.post("/api/v2/enroll-ssh", json=body)
        self.assertEqual(enrolled.status_code, 201, enrolled.text)
        target = enrolled.json()["targetId"]
        path = f"/api/v2/targets/{target}"
        previous_epoch = self.runtime.active[target].manager.epoch
        previous = (await self.a.get(path + "/status")).json()
        with patch("codex_rc.central.runtime.RECOVERY_OFFSETS", (10,)):
            await self.wires[-1][1].q.put(None)
            async with asyncio.timeout(3):
                while target not in self.runtime.recovering:
                    await asyncio.sleep(0.01)
            pending = self.runtime.recovering[target].task
            operation = str(uuid4())
            result = await self.a.post(
                path + "/connect",
                json={"method": "password", "password": "fixture", "operationId": operation},
            )
            self.assertEqual(result.status_code, 202, result.text)
            self.assertNotIn(target, self.runtime.recovering)
            await asyncio.gather(pending, return_exceptions=True)
            self.assertTrue(pending.cancelled())
            await self.wait_online(target)
        self.assertNotEqual(self.runtime.active[target].manager.epoch, previous_epoch)
        current = (await self.a.get(path + "/status")).json()
        self.assertEqual((current["state"], current["operationId"]), ("online", operation))
        self.assertGreater(current["lastVerifiedAt"], previous["lastVerifiedAt"])
        self.assertEqual(len(self.wires), 2)

    async def test_recent_confirmation_does_not_undo_manual_disconnect(self):
        initialize_vault_key(self.runtime.registry, self.root)
        body = self.body()
        body["credential"]["remember"] = True
        enrolled = await self.a.post("/api/v2/enroll-ssh", json=body)
        self.assertEqual(enrolled.status_code, 201, enrolled.text)
        target = enrolled.json()["targetId"]
        disconnected = await self.a.post(f"/api/v2/targets/{target}/disconnect")
        self.assertEqual(disconnected.json()["state"], "offline")
        with patch("codex_rc.central.auth.verify_password", return_value=True):
            confirmation = await self.a.post("/api/v2/auth/confirm", json={"password": "fixture"})
        self.assertEqual(confirmation.status_code, 200)
        owner = self.app.state.auth.identity(self.a.cookies.get(COOKIE))
        self.assertGreater(owner.issued_at, self.ida.issued_at)
        self.runtime.restore_after_login(owner, self.root)
        self.assertNotIn(target, self.runtime.active)
        self.assertEqual(len(self.wires), 1)

        # Expiring the replay window and failing an explicit reconnect must
        # preserve the intent when a new process opens the database.
        with self.repo.db(write=True) as db:
            db.execute("UPDATE connection_attempts SET created_at=created_at-90000")
        self.fail_catalog = True
        root = f"/api/v2/targets/{target}"
        response = await self.a.post(
            root + "/connect",
            json={"method": "password", "password": "fixture", "operationId": str(uuid4())},
        )
        self.assertEqual(response.status_code, 202, response.text)
        await asyncio.wait_for(asyncio.shield(self.runtime.active[target].task), 5)
        reopened = TargetRegistry(CentralRepository(self.repo.path))
        with reopened.repo.db() as db:
            for mode in ("automatic", "recovery"):
                with self.assertRaises(PermissionError):
                    reopened.require_saved_restore(db, owner, target, mode=mode)
            reopened.require_saved_restore(db, owner, target, mode="explicit")

    async def test_verified_loss_does_not_restore_forgotten_or_revoked_credentials(self):
        initialize_vault_key(self.runtime.registry, self.root)

        async def enroll(name):
            body = self.body(user=name)
            body["credential"]["remember"] = True
            response = await self.a.post("/api/v2/enroll-ssh", json=body)
            self.assertEqual(response.status_code, 201, response.text)
            return response.json()["targetId"], self.wires[-1][1]

        forgotten, forgotten_wire = await enroll("forgotten")
        revoked, revoked_wire = await enroll("revoked")
        with patch("codex_rc.central.runtime.RECOVERY_OFFSETS", (0.5, 0.7)):
            await forgotten_wire.q.put(None)
            async with asyncio.timeout(3):
                while forgotten not in self.runtime.recovering:
                    await asyncio.sleep(0.01)
            root = f"/api/v2/targets/{forgotten}"
            saved = (await self.a.get(root + "/credentials")).json()["savedPassword"]
            self.assertEqual(
                (
                    await self.a.delete(root + "/saved-password", params={"revision": saved["revision"]})
                ).status_code,
                200,
            )
            async with asyncio.timeout(3):
                while forgotten in self.runtime.recovering:
                    await asyncio.sleep(0.01)
            self.assertNotIn(forgotten, self.runtime.active)
            self.assertEqual(len(self.wires), 2)
            self.assertTrue(self.runtime.active[revoked].online)
            await revoked_wire.q.put(None)
            async with asyncio.timeout(3):
                while revoked not in self.runtime.recovering:
                    await asyncio.sleep(0.01)
            self.repo.revoke(self.ida.user_id, self.ida.device_id)
            async with asyncio.timeout(3):
                while self.runtime.recovering or self.runtime.active:
                    await asyncio.sleep(0.01)
            self.assertEqual(len(self.wires), 2)

    async def test_verified_loss_recovers_when_socket_returns_on_fifth_attempt(self):
        initialize_vault_key(self.runtime.registry, self.root)
        body = self.body()
        body["credential"]["remember"] = True
        enrolled = await self.a.post("/api/v2/enroll-ssh", json=body)
        self.assertEqual(enrolled.status_code, 201, enrolled.text)
        target = enrolled.json()["targetId"]
        original = self.runtime.active[target]
        original_wire = self.wires[0][1]
        factory = self.runtime.transport_factory

        async def socket_unavailable():
            raise TransportFailure("ssh_socket_unavailable", retryable=True)

        def restarting_daemon(binding, credential, *, authorize_start):
            self.assertIsNone(authorize_start)
            wire = factory(binding, credential)
            if len(self.wires) <= 4:
                wire.connect = socket_unavailable
            elif len(self.wires) == 5:

                async def disconnect_during_initialize(_):
                    await wire.q.put(None)

                wire.send = disconnect_during_initialize
            return wire

        self.runtime.transport_factory = restarting_daemon
        with patch("codex_rc.central.runtime.RECOVERY_OFFSETS", (0.02, 0.08, 0.14, 0.22, 0.30)):
            await original_wire.q.put(None)
            async with asyncio.timeout(4):
                while len(self.wires) < 6:
                    await asyncio.sleep(0.01)
            await self.wait_online(target)
        current = self.runtime.active[target]
        self.assertNotEqual(current.manager.epoch, original.manager.epoch)
        self.assertEqual(len(self.wires), 6)
        self.assertFalse(self.runtime.recovering)
        self.assertEqual([method for method, _ in self.wires[-1][1].calls], ["initialize", "thread/list"])
        self.assertEqual(self.credentials, [PasswordAuth] * 6)
        with self.repo.db() as db:
            attempts = db.execute(
                "SELECT error_code FROM connection_attempts WHERE target_id=? ORDER BY created_at", (target,)
            ).fetchall()
        self.assertEqual(
            [row["error_code"] for row in attempts],
            ["codex_connection_lost", *(["ssh_socket_unavailable"] * 3), "codex_initialize_failed", None],
        )

    async def test_verified_recovery_flaps_do_not_reset_budget_or_block_manual_connect(self):
        initialize_vault_key(self.runtime.registry, self.root)
        body = self.body()
        body["credential"]["remember"] = True
        enrolled = await self.a.post("/api/v2/enroll-ssh", json=body)
        self.assertEqual(enrolled.status_code, 201, enrolled.text)
        target = enrolled.json()["targetId"]
        path = f"/api/v2/targets/{target}"
        with patch("codex_rc.central.runtime.RECOVERY_OFFSETS", (0.02, 0.08, 0.14, 0.22, 0.30)):
            for count in range(2, 7):
                await self.wires[-1][1].q.put(None)
                async with asyncio.timeout(4):
                    while len(self.wires) < count:
                        await asyncio.sleep(0.01)
                await self.wait_online(target)
            await self.wires[-1][1].q.put(None)
            async with asyncio.timeout(4):
                while target in self.runtime.active:
                    await asyncio.sleep(0.01)
            self.assertFalse(self.runtime.recovering)
            self.runtime.restore_after_login(self.ida, self.root)
            self.assertNotIn(target, self.runtime.active)

        failed = (await self.a.get(path + "/status")).json()
        self.assertEqual((failed["state"], failed["errorCode"]), ("failed", "codex_recovery_exhausted"))
        self.assertEqual(len(self.wires), 6)
        result = await self.a.post(path + "/reconnect", json={"operationId": str(uuid4())})
        self.assertEqual(result.status_code, 202, result.text)
        await self.wait_online(target)
        self.assertEqual(len(self.wires), 7)

    async def test_remember_password_encrypted_reconnect_forget_and_owner_scope(self):
        key = initialize_vault_key(self.runtime.registry, self.root)
        self.assertTrue((await self.a.get("/api/v2/enrollment-policy")).json()["canRememberPassword"])
        body = self.body()
        body["credential"]["remember"] = True
        result = await self.a.post("/api/v2/enroll-ssh", json=body)
        self.assertEqual(result.status_code, 201, result.text)
        target = result.json()["targetId"]
        root = f"/api/v2/targets/{target}"
        state = await self.a.get(root + "/credentials")
        saved = state.json()["savedPassword"]
        self.assertNotIn("synthetic-password", state.text)
        self.assertIsNotNone(saved["revision"])
        with self.repo.db() as db:
            row = db.execute("SELECT * FROM target_passwords").fetchone()
            self.assertNotIn(b"synthetic-password", row["ciphertext"])
        self.assertNotIn(b"synthetic-password", self.repo.path.read_bytes())
        # New repository/vault instances represent a service restart, without
        # retaining the original supplied credential in process memory.
        reopened = CredentialVault(TargetRegistry(CentralRepository(self.repo.path)), key)
        self.assertEqual(
            reopened.load_password(self.ida, target, saved["revision"]).secret, "synthetic-password"
        )
        self.assertEqual((await self.b.get(root + "/credentials")).status_code, 404)
        self.assertEqual(
            (
                await self.b.delete(root + "/saved-password", params={"revision": saved["revision"]})
            ).status_code,
            404,
        )
        self.assertEqual((await self.a.post(root + "/disconnect", json={})).status_code, 200)
        result = await self.a.post(
            root + "/connect",
            json={
                "method": "saved_password",
                "revision": saved["revision"],
                "operationId": str(uuid4()),
            },
        )
        self.assertEqual(result.status_code, 202, result.text)
        await self.wait_online(target)
        self.assertIs(self.credentials[-1], PasswordAuth)
        with self.repo.db() as db:
            self.runtime.registry.require_saved_restore(db, self.ida, target)
        with self.assertRaises(VaultUnavailable):
            CredentialVault(self.runtime.registry, b"z" * 32)
        self.assertEqual(
            (
                await self.a.delete(root + "/saved-password", params={"revision": saved["revision"]})
            ).status_code,
            200,
        )
        self.assertIsNone((await self.a.get(root + "/credentials")).json()["savedPassword"])
        self.assertEqual((await self.a.get(root + "/status")).json()["state"], "online")
        await self.a.post(root + "/disconnect", json={})
        before = len(self.wires)
        result = await self.a.post(
            root + "/connect",
            json={
                "method": "saved_password",
                "revision": saved["revision"],
                "operationId": str(uuid4()),
            },
        )
        self.assertEqual(result.status_code, 409)
        self.assertEqual(len(self.wires), before)
        self.assertEqual(len(key), 32)

    async def test_remember_requires_vault_and_failed_verification_never_stores(self):
        body = self.body()
        body["credential"]["remember"] = True
        result = await self.a.post("/api/v2/enroll-ssh", json=body)
        self.assertEqual(result.status_code, 503)
        self.assertEqual(self.wires, [])
        initialize_vault_key(self.runtime.registry, self.root)
        self.fail_catalog = True
        result = await self.a.post("/api/v2/enroll-ssh", json=body)
        self.assertEqual(result.status_code, 409)
        with self.repo.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM target_passwords").fetchone()[0], 0)

    async def test_existing_target_password_saved_only_after_verified_and_revoked(self):
        initialize_vault_key(self.runtime.registry, self.root)
        response = await self.a.post("/api/v2/enroll-ssh", json=self.body())
        target = response.json()["targetId"]
        root = f"/api/v2/targets/{target}"
        await self.a.post(root + "/disconnect", json={})
        self.fail_catalog = True
        result = await self.a.post(
            root + "/connect",
            json={
                "method": "password",
                "password": "synthetic-failed",
                "remember": True,
                "operationId": str(uuid4()),
            },
        )
        self.assertEqual(result.status_code, 202)
        async with asyncio.timeout(3):
            while target in self.runtime.active:
                await asyncio.sleep(0.01)
        self.assertIsNone((await self.a.get(root + "/credentials")).json()["savedPassword"])
        self.fail_catalog = False
        result = await self.a.post(
            root + "/connect",
            json={
                "method": "password",
                "password": "synthetic-success",
                "remember": True,
                "operationId": str(uuid4()),
            },
        )
        self.assertEqual(result.status_code, 202, result.text)
        await self.wait_online(target)
        saved = (await self.a.get(root + "/credentials")).json()["savedPassword"]
        self.assertIsNotNone(saved)
        self.assertEqual((await self.a.delete(root)).status_code, 200)
        with self.repo.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM target_passwords").fetchone()[0], 0)

    async def test_enrollment_empty_page_with_cursor_is_inconclusive(self):
        from test_sessions import T

        wire = FakeWire("fixture")
        wire.deleted.add(T)
        self.runtime.transport_factory = lambda *_, **__: wire
        response = await self.a.post("/api/v2/enroll-ssh", json=self.body())
        self.assertEqual(response.status_code, 201, response.text)
        self.assertIsNone(response.json()["catalogEmpty"])

    async def test_enrollment_empty_catalog_uses_existing_probe(self):
        class EmptyWire(FakeWire):
            async def send(self, raw):
                msg = json.loads(raw)
                if msg.get("method") == "thread/list":
                    self.calls.append((msg["method"], msg["params"]))
                    await self.q.put(json.dumps({"id": msg["id"], "result": {"data": []}}))
                    return
                await super().send(raw)

        wire = EmptyWire("fixture")
        self.runtime.transport_factory = lambda *_, **__: wire
        response = await self.a.post("/api/v2/enroll-ssh", json=self.body())
        self.assertEqual(response.status_code, 201, response.text)
        self.assertIs(response.json()["catalogEmpty"], True)
        self.assertEqual([method for method, _ in wire.calls], ["initialize", "thread/list"])
        self.assertEqual(wire.calls[-1][1]["limit"], 1)

    async def test_initial_account_notification_rechecks_same_connection(self):
        class AnnouncingWire(FakeWire):
            async def send(self, raw):
                msg = json.loads(raw)
                if msg.get("method") == "thread/list" and not any(
                    method == "thread/list" for method, _ in self.calls
                ):
                    await self.q.put(json.dumps({"method": "account/updated", "params": {}}))
                await super().send(raw)

        wire = AnnouncingWire("fixture")
        self.runtime.transport_factory = lambda *_, **__: wire
        response = await self.a.post("/api/v2/enroll-ssh", json=self.body())
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["state"], "online")
        self.assertIs(response.json()["catalogEmpty"], False)
        self.assertEqual([method for method, _ in wire.calls], ["initialize", "thread/list", "thread/list"])
        target = response.json()["targetId"]
        item = (await self.a.get("/api/v2/targets")).json()["items"][0]
        self.assertEqual(item["id"], target)
        self.assertEqual(item["connectionState"], "online")
        self.assertIsNotNone(item["lastVerifiedAt"])
        self.assertEqual((await self.b.get("/api/v2/targets")).json()["items"], [])

    async def test_continuous_account_changes_fail_closed(self):
        class ChangingWire(FakeWire):
            async def send(self, raw):
                if json.loads(raw).get("method") == "thread/list":
                    await self.q.put(json.dumps({"method": "account/updated", "params": {}}))
                await super().send(raw)

        wire = ChangingWire("fixture")
        self.runtime.transport_factory = lambda *_, **__: wire
        result = await self.a.post("/api/v2/enroll-ssh", json=self.body())
        self.assertEqual(result.status_code, 409)
        self.assertIn("账号状态持续变化", result.text)
        self.assertEqual([method for method, _ in wire.calls].count("thread/list"), 3)
        self.assertEqual(self.repo.targets(self.ida), [])

    async def test_recent_confirmation_invalidates_inflight_enrollment_snapshot(self):
        from unittest.mock import patch

        wire = FakeWire("alpha")
        wire.pause_catalog = asyncio.Event()
        self.runtime.transport_factory = lambda *_, **__: wire
        enroll = asyncio.create_task(self.a.post("/api/v2/enroll-ssh", json=self.body()))
        try:
            async with asyncio.timeout(3):
                while not any(method == "thread/list" for method, _ in wire.calls):
                    await asyncio.sleep(0.01)
            with patch("codex_rc.central.auth.verify_password", return_value=True):
                confirmation = await self.a.post("/api/v2/auth/confirm", json={"password": "fixture"})
            self.assertEqual(confirmation.status_code, 200)
        finally:
            wire.pause_catalog.set()
        self.assertEqual((await enroll).status_code, 403)
        self.assertEqual(self.repo.targets(self.ida), [])
        self.assertFalse(self.runtime.active)

    async def test_valid_older_session_enrolls_and_can_manage_credentials(self):
        initialize_vault_key(self.runtime.registry, self.root)
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE web_sessions SET issued_at=? WHERE user_id=?", (time() - 1000, self.ida.user_id)
            )
        body = self.body()
        body["credential"]["remember"] = True
        response = await self.a.post("/api/v2/enroll-ssh", json=body)
        self.assertEqual(response.status_code, 201, response.text)
        target = response.json()["targetId"]
        self.assertEqual(len(self.wires), 1)
        with self.repo.db() as db:
            revision = db.execute(
                "SELECT revision FROM target_passwords WHERE target_id=?", (target,)
            ).fetchone()[0]
        response = await self.a.delete(f"/api/v2/targets/{target}/saved-password?revision={revision}")
        self.assertEqual(response.status_code, 200, response.text)
        with self.repo.db() as db:
            self.assertIsNone(
                db.execute("SELECT 1 FROM target_passwords WHERE target_id=?", (target,)).fetchone()
            )
        self.assertEqual(len(self.wires), 1)

    async def test_reserved_socket_is_checked_before_enrollment_and_on_connect(self):
        def entry(name, user):
            return {
                "id": name,
                "host": "host",
                "linux_user": name,
                "user_id": user.user_id,
                "workspace_id": user.workspace_id,
                "paths": [f"/home/{name}/.codex/app-server-control/app-server-control.sock"],
            }

        config = {
            "hosts": [{"id": "host", "endpoints": ["192.0.2.10", "[192.0.2.11]:2222"]}],
            "sockets": [
                {**entry("alpha", self.ida), "local_socket": "/fixture/local.sock"},
                entry("beta", self.idb),
            ],
        }
        activate_inventory(self.repo, SocketInventory(config, self.pins))
        alias = self.body("192.0.2.11", 2222)
        self.assertEqual((await self.b.post("/api/v2/enroll-ssh", json=alias)).status_code, 409)
        self.assertEqual(self.wires, [])
        accepted = await self.a.post("/api/v2/enroll-ssh", json=alias)
        self.assertEqual(accepted.status_code, 201, accepted.text)
        target = accepted.json()["targetId"]
        result = await self.b.post("/api/v2/enroll-ssh", json=self.body(user="beta"))
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(len(self.wires), 2)
        refused = await self.b.post(
            f"/api/v2/targets/{target}/connect",
            json={"method": "password", "password": "fixture", "operationId": str(uuid4())},
        )
        self.assertEqual(refused.status_code, 404)
        self.assertEqual(len(self.wires), 2)

    async def test_two_owners_enroll_same_ssh_concurrently(self):
        initialize_vault_key(self.runtime.registry, self.root)
        for windows in (False, True):
            endpoint = "/api/v2/enroll-windows-ssh" if windows else "/api/v2/enroll-ssh"

            def body():
                data = self.body()
                data["credential"]["remember"] = True
                if windows:
                    data["address"] = "192.0.2.40"
                    data["windowsUser"] = data.pop("linuxUser")
                return data

            first, second = await asyncio.gather(
                self.a.post(endpoint, json=body()), self.b.post(endpoint, json=body())
            )
            self.assertEqual(first.status_code, 201, first.text)
            self.assertEqual(second.status_code, 201, second.text)
            a, b = first.json()["targetId"], second.json()["targetId"]
            self.assertNotEqual(a, b)
            self.assertIsNot(self.runtime.active[a].rpc, self.runtime.active[b].rpc)
            self.assertNotEqual(self.runtime.active[a].manager.epoch, self.runtime.active[b].manager.epoch)
            self.assertEqual((await self.a.get(f"/api/v2/targets/{b}/credentials")).status_code, 404)
            with self.repo.db() as db:
                rows = db.execute(
                    "SELECT ciphertext FROM target_passwords WHERE target_id IN (?,?)", (a, b)
                ).fetchall()
                self.assertEqual(len({row[0] for row in rows}), 2)
            self.assertEqual((await self.b.get(f"/api/v2/targets/{a}/status")).status_code, 404)
            self.assertEqual((await self.a.post(f"/api/v2/targets/{b}/disconnect")).status_code, 404)
            self.assertEqual((await self.a.post(f"/api/v2/targets/{a}/disconnect")).status_code, 200)
            self.assertTrue(self.runtime.active[b].online)
            self.assertEqual((await self.b.post(endpoint, json=body())).status_code, 409)
        self.assertEqual(len(self.wires), 4)

    async def enroll_shared_threads(self, client):
        from codex_rc.sessions import ThreadState
        from test_sessions import OTHER, T, metadata

        enrolled = await client.post("/api/v2/enroll-ssh", json=self.body())
        self.assertEqual(enrolled.status_code, 201, enrolled.text)
        target = enrolled.json()["targetId"]
        manager = self.runtime.active[target].manager
        for ident in (T, OTHER):
            manager.states[ident] = ThreadState(ident, metadata(ident), attached=True)
            manager.verified.add(ident)
        return target, manager

    async def test_same_ssh_owners_keep_independent_pins_during_shared_activity(self):
        from test_sessions import APPROVAL, OTHER, T

        async def enroll_and_pin(client, pin):
            target, manager = await self.enroll_shared_threads(client)
            path = f"/api/v2/targets/{target}/preferences"
            initial = (await client.get(path)).json()
            self.assertEqual(initial["data"]["pins"], [])
            saved = await client.patch(
                path,
                json={
                    "connectionEpoch": initial["epoch"],
                    "scope": initial["scope"],
                    "revision": initial["revision"],
                    "data": {"pins": [pin]},
                },
            )
            self.assertEqual(saved.status_code, 200, saved.text)
            return client, path, manager, pin

        owners = await asyncio.gather(enroll_and_pin(self.a, T), enroll_and_pin(self.b, OTHER))
        self.assertEqual(self.wires[0][1].account_id, self.wires[1][1].account_id)
        for _, _, manager, _ in owners:
            params = {"threadId": OTHER, "turnId": "turn"}
            for n in range(2):
                item = {"id": f"reply-{n}", "type": "agentMessage", "text": f"Reply {n}"}
                manager.event(
                    {"method": "item/completed", "params": {**params, "item": item}}, manager.last_seq + 1
                )
            manager.event(
                {"id": 42, "method": APPROVAL, "params": {**params, "itemId": "command"}},
                manager.last_seq + 1,
            )
            row = manager.states[OTHER].summary()
            self.assertTrue(row["lastAgentVersion"])
            self.assertTrue(row["needsAttention"])
        for client, path, _, pin in owners:
            self.assertEqual((await client.get(path)).json()["data"]["pins"], [pin])

    async def test_same_ssh_mutes_follow_each_owner_across_devices_and_keep_approvals(self):
        from codex_rc.central.notifications import MESSAGES
        from test_sessions import APPROVAL, OTHER, T

        (a, first), (b, second) = await asyncio.gather(
            self.enroll_shared_threads(self.a), self.enroll_shared_threads(self.b)
        )
        self.assertEqual(self.wires[0][1].account_id, self.wires[1][1].account_id)
        tablet, _ = self.client({"id": self.ida.user_id}, token="fixture-tablet")
        devices = [(self.a, "alice-phone"), (tablet, "alice-tablet"), (self.b, "bob-phone")]
        for client, key in devices:
            result = await client.put("/api/v2/notifications", json={"barkKey": key})
            self.assertEqual(result.status_code, 200, result.text)

        path = "/api/v2/appearance"
        for client, target, thread in [(tablet, a, T), (self.b, b, OTHER)]:
            settings = dict(
                theme="system",
                chatWidth=90,
                statusFields=[],
                renderAllMessages=False,
                autoInteractionPopup=True,
                terminalPasteEnter=True,
                confirmSystemPaste=True,
                mutedSessions=[{"target": target, "threadId": thread}],
            )
            saved = await client.put(path, json={"revision": 0, "settings": settings})
            self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(
            (await self.a.get(path)).json()["settings"]["mutedSessions"], [{"target": a, "threadId": T}]
        )

        for manager in (first, second):
            approval = {"threadId": T, "command": "printf fixture", "availableDecisions": ["decline"]}
            manager.event({"id": 42, "method": APPROVAL, "params": approval}, manager.last_seq + 1)
            done = {"threadId": OTHER, "turn": {"id": "turn", "status": "completed", "items": []}}
            manager.event({"method": "turn/completed", "params": done}, manager.last_seq + 1)
        service = self.app.state.notifications
        with patch("codex_rc.central.notifications.post", return_value=200) as post:
            while not service.queue.empty():
                await service.deliver(*service.queue.get_nowait())
        sent = [json.loads(call.args[2]) for call in post.call_args_list]
        self.assertCountEqual(
            [(body["device_key"], body["body"]) for body in sent],
            [
                ("alice-phone", MESSAGES["complete"]),
                ("alice-tablet", MESSAGES["complete"]),
                ("bob-phone", MESSAGES["approval"]),
            ],
        )
        display = {"X-RC-Notification-Check": "display"}
        for body in sent:
            link = "/api/v2/notifications/open/" + body["url"].split("#notice=")[1]
            for client, key in devices:
                status = 200 if key == body["device_key"] else 404
                self.assertEqual((await client.get(link, headers=display)).status_code, status)
                self.assertEqual((await client.get(link)).status_code, status)
        interactions = f"/api/v2/targets/{a}/threads/{T}/interactions"
        for client in (self.a, tablet):
            pending = (await client.get(interactions)).json()["pending"]
            self.assertEqual(len(pending), 1)
        self.assertEqual((await self.b.get(interactions)).status_code, 404)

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
        self.assertEqual((await self.a.post("/api/v2/enroll-ssh", json=self.body())).status_code, 409)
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

    async def test_shared_capacity_releases_slot_for_another_owner(self):
        self.runtime.enrolling.update(dict.fromkeys(range(128), (self.ida.user_id, None)))
        try:
            blocked = await self.b.post("/api/v2/enroll-ssh", json=self.body())
            self.assertEqual(blocked.status_code, 429, blocked.text)
            self.assertIn("128 个 SSH 连接名额", blocked.text)
            self.runtime.enrolling.pop(0)
            accepted = await self.b.post("/api/v2/enroll-ssh", json=self.body())
            self.assertTrue(accepted.is_success, accepted.text)
            self.assertTrue(self.runtime._at_capacity())
        finally:
            self.runtime.enrolling.clear()

    async def test_failed_verification_no_registration_and_limit(self):
        self.fail_catalog = True
        for _ in range(4):
            response = await self.a.post("/api/v2/enroll-ssh", json=self.body())
            self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.repo.targets(self.ida), [])
        self.assertEqual(self.runtime.active, {})
        self.assertEqual(self.runtime.enrolling, {})
        response = await self.a.post("/api/v2/enroll-ssh", json=self.body())
        self.assertEqual(response.status_code, 429)
        self.assertRegex(response.text, r"当前账号的新增连接验证次数达到上限，请 [0-9]+ 秒后重试")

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

        self.runtime.transport_factory = lambda *_, **__: Rejected()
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
