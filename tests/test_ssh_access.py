"""SSH-only Codex RC: local records are inert and same-account access requires SSH."""

import asyncio
from dataclasses import replace
from hashlib import sha256
import os
from os import geteuid
import pwd
import socket
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from time import time
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from browser_client import AsyncBrowserClient
import asyncssh

from codex_rc.config_file import read_config_file
from codex_rc.server.config import ServerConfig, SelfSSHConfig
from codex_rc.server.repository import StateRepository, SCHEMA_VERSION
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.trusted_hosts import DirectSSHHosts
from codex_rc.server.web import create_app
from browser_client import COOKIE
from codex_rc.domain import Conflict
from catalog_fixture import FakeWire

ORIGIN = "https://localhost:7002"


class SSHOnlyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # The physical AF_UNIX name includes the UID and a 64-byte digest.
        # Keep it below Linux's 108-byte limit even with a nested worker TMPDIR.
        scratch = TemporaryDirectory(dir="/tmp", prefix="rc-")
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        database = root / "central.sqlite3"
        self.repo = StateRepository(database)
        self.owner = self.repo.bootstrap_admin("fixture-owner", "hash")
        self.viewer = self.repo.create_user("fixture-remote-user", "hash")
        host_key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        known_hosts = root / "known_hosts"
        known_hosts.write_text(f"192.0.2.2 {host_key}")
        known_hosts.chmod(0o600)
        # A socket node for policy validation only; no direct connection accepts it.
        self.socket = root / "fixture.sock"
        native = socket.socket(socket.AF_UNIX)
        native.bind(str(self.socket))
        self.socket.chmod(0o600)
        self.addCleanup(native.close)
        self.app = create_app(
            ServerConfig(
                database,
                b"l" * 32,
                frozenset({ORIGIN}),
                root,
                root,
                root,
                ssh_hosts={("127.0.0.1", 22): host_key},
                ssh_direct_only=True,
                ssh_user_known_hosts=known_hosts,
                ssh_first_use_networks=("10.253.0.0/24",),
                ssh_auto_first_use_networks=("10.254.0.20/32",),
            )
        )
        self.runtime = self.app.state.connections
        self.addAsyncCleanup(self.runtime.close)
        self.a, _ = self.client(self.owner)
        self.b, _ = self.client(self.viewer)
        with self.repo.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)

    def client(self, user):
        token = str(uuid4())
        auth = self.app.state.auth
        device = self.repo.issue(user["id"], "hash", auth.digest(token), time() + 600)
        client = AsyncBrowserClient(
            base_url=ORIGIN,
            headers={"Origin": ORIGIN, "X-RC-Device": device},
            cookies={COOKIE: token},
            transport=httpx.ASGITransport(app=self.app),
        )
        self.addAsyncCleanup(client.aclose)
        return client, device

    async def test_retired_local_record_is_preserved_but_never_listed_or_connected(self):
        identity = self.app.state.auth.identity(self.a.cookies.get(COOKIE))
        retired = str(uuid4())
        with self.repo.db(write=True) as db:
            db.execute(
                "INSERT INTO targets(id,workspace_id,label,kind,status,created_at) VALUES (?,?,?,'local','unconfigured',?)",
                (retired, identity.workspace_id, "Retired fixture", time()),
            )
            db.execute(
                "INSERT INTO target_grants VALUES (?,?,?,'owner')",
                (identity.workspace_id, retired, identity.user_id),
            )
            db.execute(
                "INSERT INTO local_bindings VALUES (?,?,?,?)",
                (retired, identity.workspace_id, identity.user_id, "fixture-old-socket"),
            )
        self.assertEqual((await self.a.get("/api/v2/targets")).json()["items"], [])
        self.assertEqual((await self.a.get(f"/api/v2/targets/{retired}")).status_code, 404)
        self.assertEqual((await self.a.get(f"/api/v2/targets/{retired}/threads")).status_code, 404)
        self.assertEqual(
            (
                await self.a.post(
                    f"/api/v2/targets/{retired}/connect",
                    json={"method": "password", "password": "fixture", "operationId": str(uuid4())},
                )
            ).status_code,
            404,
        )
        for suffix, method in (
            ("connect", "POST"),
            ("disconnect", "POST"),
            ("legacy-operations", "GET"),
            ("legacy-operations/" + str(uuid4()) + "/review", "POST"),
        ):
            self.assertEqual(
                (await self.a.request(method, "/api/v2/local-target/" + suffix)).status_code, 404
            )
        self.assertNotIn("canUseLocal", (await self.a.get("/api/v2/auth/session")).json())
        self.assertNotIn("localAvailable", (await self.a.get("/api/v2/enrollment-policy")).json())
        self.assertFalse(self.runtime.active)
        with self.repo.db() as db:
            self.assertEqual(
                db.execute("SELECT kind FROM targets WHERE id=?", (retired,)).fetchone()[0], "local"
            )

    async def test_shared_session_manager_has_no_default_direct_transport(self):
        from codex_rc.sessions import Conflict, SessionManager

        manager = SessionManager()
        self.assertFalse(hasattr(manager, "run"))
        self.assertFalse(hasattr(manager, "transport_factory"))
        with self.assertRaises(Conflict):
            await manager.scan()
        self.assertIsNone(manager.rpc)

    async def test_retired_environment_settings_fail_closed(self):
        with patch.dict(os.environ, {"CODEX_RC_LOCAL_ENABLED": "0"}, clear=True):
            with self.assertRaisesRegex(ValueError, "Direct Local targets are retired"):
                ServerConfig.from_env()

    async def test_first_use_confirmation_binds_the_device_and_persists_the_exact_key(self):
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE web_sessions SET issued_at=? WHERE user_id=?", (time() - 1000, self.viewer["id"])
            )
        key = asyncssh.generate_private_key("ssh-ed25519")
        endpoint = {"address": "10.253.0.20", "port": 22, "linuxUser": "fixture-remote"}
        check = "/api/v2/ssh-host-check"
        enroll = "/api/v2/enroll-ssh"
        body = dict(
            endpoint,
            label="Fixture first use",
            credential={"method": "password", "password": "fixture", "operationId": str(uuid4())},
        )
        self.assertTrue((await self.b.get("/api/v2/enrollment-policy")).json()["firstUseAvailable"])
        self.assertEqual((await self.b.post(enroll, json=body)).status_code, 403)
        with patch(
            "codex_rc.server.first_use_ssh.asyncssh.get_server_host_key",
            new=AsyncMock(return_value=key),
        ) as discover:
            for address in ("192.0.2.254", "127.0.0.2"):
                self.assertEqual(
                    (await self.b.post(check, json={**endpoint, "address": address})).status_code, 403
                )
            discover.assert_not_awaited()
            probe = await self.b.post(check, json=endpoint)
            self.assertEqual(probe.status_code, 200, probe.text)
            self.assertEqual(probe.json()["fingerprint"], key.get_fingerprint())
            body["confirmationId"] = probe.json()["confirmationId"]
            self.assertEqual((await self.a.post(enroll, json=body)).status_code, 409)
            self.assertEqual(
                (await self.b.post(enroll, json={**body, "linuxUser": "fixture-another"})).status_code, 409
            )

            def transport(binding, credential, *, authorize_start):
                authorize_start()
                self.assertEqual(binding.host_public_key, key.export_public_key().decode().strip())
                return FakeWire("first-use")

            self.runtime.transport_factory = transport
            response = await self.b.post(enroll, json=body)
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(response.json()["binding"]["hostFingerprint"], key.get_fingerprint())
            self.assertEqual((await self.b.post(check, json=endpoint)).json()["confirmationId"], None)
            discover.assert_awaited_once()
        self.assertEqual((await self.b.post(enroll, json=body)).status_code, 409)
        first_use = self.runtime.registry.direct_hosts.first_use
        self.assertIn(key.export_public_key().decode().strip(), first_use.path.read_text())

    async def test_unknown_platform_requires_a_confirmed_pin_and_one_platform(self):
        key = asyncssh.generate_private_key("ssh-ed25519")
        endpoint = dict(address="10.254.0.20", port=22, linuxUser="Fixture")
        with patch(
            "codex_rc.server.first_use_ssh.asyncssh.get_server_host_key", new=AsyncMock(return_value=key)
        ) as read:
            for change in (dict(address="10.254.0.21"), dict(port=2222)):
                self.assertEqual(
                    (await self.b.post("/api/v2/ssh-host-check", json=endpoint | change)).status_code, 403
                )
            read.assert_not_awaited()
            response = await self.b.post("/api/v2/ssh-host-check", json=endpoint)
            self.assertEqual(response.json()["sshPlatform"], "unknown")
            self.assertFalse(self.runtime.registry.direct_hosts.first_use.windows_pins)
            self.assertFalse(self.runtime.registry.direct_hosts.first_use.pins)
            self.assertEqual(
                (
                    await self.b.post("/api/v2/ssh-host-check", json=endpoint | dict(password="fixture"))
                ).status_code,
                422,
            )
            read.assert_awaited_once()

    async def test_windows_first_use_checks_platform_before_credentials(self):
        key = asyncssh.generate_private_key("ssh-ed25519")
        endpoint = dict(address="10.254.0.20", port=22, linuxUser="Fixture")
        check = "/api/v2/ssh-host-check"
        body = dict(
            endpoint,
            label="Auto fixture",
            credential=dict(method="password", password="fixture", operationId=str(uuid4())),
        )

        read_key = asyncssh.get_server_host_key
        server = await asyncssh.create_server(
            asyncssh.SSHServer,
            "127.0.0.1",
            0,
            server_host_keys=[key],
            server_version="OpenSSH_for_Windows_9.5",
        )
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)

        async def discover(*args, **kwargs):
            return await read_key("127.0.0.1", server.get_port(), **kwargs)

        def transport(binding, credential, *, authorize_start):
            authorize_start()
            self.assertTrue(binding.windows)
            self.assertEqual(binding.username, "fixture")
            return FakeWire("windows-first-use")

        self.runtime.transport_factory = transport
        with patch(
            "codex_rc.server.first_use_ssh.asyncssh.get_server_host_key", side_effect=discover
        ) as probe:
            response = await self.b.post(check, json=endpoint)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["sshPlatform"], "windows")
            body["confirmationId"] = response.json()["confirmationId"]
            self.assertEqual((await self.b.post("/api/v2/enroll-ssh", json=body)).status_code, 409)
            body["windowsUser"] = body.pop("linuxUser")
            url = "/api/v2/enroll-windows-ssh"
            self.assertEqual((await self.a.post(url, json=body)).status_code, 409)
            result = await self.b.post(url, json=body)
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["binding"]["sshPlatform"], "windows")
            self.assertEqual((await self.b.post(url, json=body)).status_code, 409)
            known = (await self.b.post(check, json=endpoint)).json()
            self.assertEqual(known["sshPlatform"], "windows")
            self.assertIsNone(known["confirmationId"])
            probe.assert_awaited_once()
        hosts = self.runtime.registry.direct_hosts.first_use
        self.assertIsNone(hosts.get((endpoint["address"], 22)))
        restored = type(hosts)(hosts.path, (), ("10.254.0.20/32",))
        self.assertEqual(
            restored.windows_key((endpoint["address"], 22)), key.export_public_key().decode().strip()
        )

    async def test_service_ssh_without_trusted_local_configuration_is_rejected(self):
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

    async def test_both_roles_enroll_through_the_same_alias_with_independent_targets(self):
        endpoint = ("127.0.0.1", 22)
        username = pwd.getpwuid(geteuid()).pw_name
        alias = self.socket.with_name("approved.sock")
        alias.symlink_to(self.socket)
        body = dict(address=endpoint[0], port=endpoint[1], linuxUser=username, label="SSH fixture")
        seen = []

        def transport(binding, credential, *, authorize_start):
            authorize_start()
            seen.append((binding.socket_path, binding.service_uid))
            return FakeWire("Self SSH enrollment")

        async def enroll(client):
            credential = dict(method="password", password="fixture", operationId=str(uuid4()))
            return await client.post("/api/v2/enroll-ssh", json=dict(body, credential=credential))

        self.runtime.transport_factory = transport
        with patch.object(self.runtime.registry, "self_ssh", SelfSSHConfig(endpoint, alias)):
            targets = []
            for client, other in ((self.a, self.b), (self.b, self.a)):
                result = await enroll(client)
                self.assertEqual(result.status_code, 201, result.text)
                binding = result.json()["binding"]
                self.assertEqual(binding["socketPath"], str(alias))
                targets.append(binding["targetId"])
                self.assertEqual((await other.get(f"/api/v2/targets/{targets[-1]}")).status_code, 404)
            self.assertNotEqual(*targets)
            self.assertEqual(seen, [(str(self.socket), geteuid())] * 2)

    async def test_remote_same_login_keeps_its_own_default_socket(self):
        username = pwd.getpwuid(geteuid()).pw_name
        registry = self.runtime.registry
        grant = SelfSSHConfig(("127.0.0.1", 22), self.socket)
        key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()
        remote = ("192.0.2.9", 22)

        def transport(binding, credential, *, authorize_start):
            authorize_start()
            self.assertIsNone(binding.service_uid)
            self.assertEqual(
                binding.socket_path, f"/home/{username}/.codex/app-server-control/app-server-control.sock"
            )
            return FakeWire("Remote SSH enrollment")

        self.runtime.transport_factory = transport
        with (
            patch.object(registry, "self_ssh", grant),
            patch.dict(registry.direct_hosts.pins, {remote: key}),
        ):
            result = await self.b.post(
                "/api/v2/enroll-ssh",
                json=dict(
                    address=remote[0],
                    port=remote[1],
                    linuxUser=username,
                    label="Remote fixture",
                    credential=dict(method="password", password="fixture", operationId=str(uuid4())),
                ),
            )
            self.assertEqual(result.status_code, 201, result.text)

    async def test_manual_service_account_distinguishes_local_and_remote_same_name(self):
        direct = self.runtime.registry.direct_hosts
        identity = self.app.state.auth.identity(self.a.cookies.get(COOKIE))
        account = pwd.getpwuid(geteuid())
        endpoint = ("127.0.0.1", 22)
        binding = ApprovedSSHBinding(*endpoint, account.pw_name, str(self.socket), direct.get(endpoint))
        authorized = TargetRegistry(
            self.repo, direct_hosts=direct, self_ssh=SelfSSHConfig(endpoint, self.socket)
        )
        target = authorized.enroll_verified(identity, "Verified", binding, str(uuid4()))
        manual = TargetRegistry(self.repo)
        with self.assertRaises(Conflict):
            manual.resolve(identity, target)
        with self.assertRaisesRegex(ValueError, "ssh_direct_only"):
            manual.approve(identity.user_id, "Local", binding)
        with (
            patch.object(pwd, "getpwnam", return_value=account),
            self.assertRaisesRegex(ValueError, "ssh_direct_only"),
        ):
            manual.approve(identity.user_id, "UID alias", replace(binding, username="fixture-alias"))
        remote = replace(binding, address="192.0.2.9")
        lan = TargetRegistry(self.repo, local_guard=DirectSSHHosts({}, local_addresses=[remote.address]))
        with self.assertRaisesRegex(ValueError, "ssh_direct_only"):
            lan.approve(identity.user_id, "LAN", remote)
        with patch(
            "codex_rc.server.registry.load_system_loopback_key", return_value=binding.host_public_key
        ) as local_key:
            with self.assertRaisesRegex(ValueError, "ssh_direct_only"):
                manual.approve(identity.user_id, "Key alias", remote)
            remote = replace(
                remote,
                host_public_key=asyncssh.generate_private_key("ssh-ed25519")
                .export_public_key()
                .decode()
                .strip(),
            )
            approval = manual.approve(identity.user_id, "Remote", remote)
            remote_id = manual.claim(identity, approval)
            local_key.return_value = None
            self.assertEqual(manual.resolve(identity, remote_id), remote)
            self.assertEqual(manual.approve(identity.user_id, "Remote", remote), approval)
        self.assertEqual(authorized.resolve(identity, target).service_uid, geteuid())

    async def test_service_ssh_requires_pinned_endpoint_and_verified_socket(self):
        direct_hosts = self.runtime.registry.direct_hosts
        identity = self.app.state.auth.identity(self.b.cookies.get(COOKIE))
        other = self.app.state.auth.identity(self.a.cookies.get(COOKIE))
        socket = self.socket
        alias = socket.with_name("fixture-link.sock")
        alias.symlink_to(socket)
        endpoint = ("127.0.0.1", 22)
        binding = ApprovedSSHBinding(
            *endpoint, pwd.getpwuid(geteuid()).pw_name, str(alias), direct_hosts.get(endpoint)
        )
        grant = SelfSSHConfig(endpoint, alias)
        registry = TargetRegistry(self.repo, direct_hosts=direct_hosts, self_ssh=grant)
        self.assertIsNone(registry.check_enrollment(other, binding))
        with self.assertRaises(PermissionError):
            registry.check_enrollment(replace(identity, workspace_id=other.workspace_id), binding)
        with self.assertRaises(Conflict):
            registry.check_enrollment(identity, replace(binding, socket_path=str(socket)))
        with self.assertRaises(Conflict):
            registry.check_enrollment(identity, replace(binding, address="192.0.2.2"))
        self.assertIsNone(registry.check_enrollment(identity, binding))
        # Populate a verified synthetic binding; canonicalization changes only
        # the transport, not the persisted original binding or ownership.
        target = registry.enroll_verified(identity, "Fixture self SSH", binding, str(uuid4()))
        resolved = registry.resolve(identity, target)
        self.assertEqual(resolved.service_uid, geteuid())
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
            TargetRegistry(self.repo, self_ssh=grant)

    async def test_service_ssh_configuration_rejects_retired_owner_and_partial_overrides(self):
        with self.assertRaisesRegex(ValueError, "loopback"):
            SelfSSHConfig(("192.0.2.2", 22), self.socket)
        override = {"CODEX_RC_SELF_SSH_ENDPOINT": "127.0.0.1", "CODEX_RC_SELF_SSH_SOCKET": str(self.socket)}
        for key, value in override.items():
            with (
                patch.dict(os.environ, {key: value}, clear=True),
                self.assertRaisesRegex(ValueError, "together"),
            ):
                SelfSSHConfig.from_env()
        with patch.dict(os.environ, override, clear=True):
            grant = SelfSSHConfig.from_env()
            self.assertEqual(grant.endpoint, ("127.0.0.1", 22))
            self.assertEqual(grant.socket, self.socket)
            with patch.dict(os.environ, {"CODEX_RC_SELF_SSH_OWNER_USER_ID": self.viewer["id"]}):
                with self.assertRaisesRegex(ValueError, "Remove CODEX_RC_SELF_SSH_OWNER_USER_ID"):
                    SelfSSHConfig.from_env()
        profile = self.socket.with_name("legacy.toml")
        profile.write_text(f'self_ssh_owner_user_id="{self.viewer["id"]}"\n')
        with self.assertRaisesRegex(ValueError, "Remove self_ssh_owner_user_id"):
            read_config_file(profile)

    async def test_linux_direct_service_default_requires_system_pin_and_uses_passwd_home(self):
        root = self.socket.parent
        for name, data in (("tls.crt", b"cert"), ("tls.key", b"key"), ("session-key", b"k" * 32)):
            (root / name).write_bytes(data)
            (root / name).chmod(0o600)
        endpoint = ("127.0.0.1", 22)
        pin = self.runtime.registry.direct_hosts.get(endpoint)
        identity = self.app.state.auth.identity(self.b.cookies.get(COOKIE))
        username = pwd.getpwuid(geteuid()).pw_name
        home = root / "service"
        alias = home / ".codex/app-server-control/app-server-control.sock"
        alias.parent.mkdir(parents=True, mode=0o700)
        alias.symlink_to(self.socket)
        account = SimpleNamespace(pw_name=username, pw_uid=geteuid(), pw_dir=str(home))
        env = dict(CODEX_RC_CENTRAL_DIR=str(root), CODEX_RC_SSH_DIRECT_ONLY="1", HOME=str(root))
        with (
            patch.dict(os.environ, env, clear=True),
            patch("codex_rc.server.config.load_system_loopback_key", return_value=None) as host_key,
            patch.object(pwd, "getpwuid", return_value=account),
        ):
            self.assertIsNone(ServerConfig.from_env().self_ssh)
            host_key.return_value = pin
            config = ServerConfig.from_env()
            self.assertEqual(config.ssh_hosts[endpoint], pin)
            self.assertEqual(config.self_ssh.socket, alias)
            registry = TargetRegistry(
                self.repo, direct_hosts=self.runtime.registry.direct_hosts, self_ssh=config.self_ssh
            )
            binding = ApprovedSSHBinding(
                *endpoint, username, registry.enrollment_socket(endpoint, username), pin
            )
            self.assertEqual(binding.socket_path, str(alias))
            self.assertIsNone(registry.check_enrollment(identity, binding))
            self.assertEqual(registry.transport_binding(binding).socket_path, str(self.socket))
            with patch.dict(os.environ, {"CODEX_RC_SSH_DIRECT_ONLY": "0"}):
                self.assertIsNone(ServerConfig.from_env().self_ssh)
            with patch.dict(
                os.environ,
                {"CODEX_RC_SELF_SSH_ENDPOINT": "127.0.0.1", "CODEX_RC_SELF_SSH_SOCKET": str(self.socket)},
            ):
                self.assertEqual(ServerConfig.from_env().self_ssh.socket, self.socket)

    async def test_native_self_ssh_socket_can_appear_after_rc_start(self):
        direct_hosts = self.runtime.registry.direct_hosts
        identity = self.app.state.auth.identity(self.b.cookies.get(COOKIE))
        other = self.app.state.auth.identity(self.a.cookies.get(COOKIE))
        root = self.socket.parent
        alias = root / "app-server-control" / "app-server-control.sock"
        endpoint = ("127.0.0.1", 22)
        binding = ApprovedSSHBinding(
            *endpoint, pwd.getpwuid(geteuid()).pw_name, str(alias), direct_hosts.get(endpoint)
        )
        with patch("codex_rc.server.config._CODEX_DAEMON_ROOT", root):
            grant = SelfSSHConfig(endpoint, alias)
        registry = TargetRegistry(self.repo, direct_hosts=direct_hosts, self_ssh=grant)
        with self.assertRaisesRegex(Conflict, "Socket 尚未就绪"):
            registry.check_enrollment(identity, binding)

        alias.parent.mkdir(mode=0o700)
        alias.symlink_to(self.socket)
        with self.assertRaisesRegex(Conflict, "Socket 尚未就绪"):
            registry.check_enrollment(identity, binding)
        alias.unlink()

        digest = sha256(os.fsencode(alias)).hexdigest()
        physical = root / f"codex-daemon-{geteuid()}" / digest
        physical.parent.mkdir(mode=0o700)
        with socket.socket(socket.AF_UNIX) as native:
            native.bind(str(physical))
            native.listen()
            physical.chmod(0o600)
            alias.symlink_to(physical)
            self.assertIsNone(registry.check_enrollment(other, binding))
            self.assertIsNone(registry.check_enrollment(identity, binding))
            target = registry.enroll_verified(identity, "Late native fixture", binding, str(uuid4()))
            self.assertEqual(registry.resolve(identity, target).socket_path, str(physical))
            with self.repo.db() as db:
                self.assertEqual(registry.owned_ssh(db, identity, target)["socket_path"], str(alias))
            physical.parent.chmod(0o755)
            with self.assertRaisesRegex(Conflict, "Socket 尚未就绪"):
                registry.resolve(identity, target)
            physical.parent.chmod(0o700)
            alias.unlink()
            alias.symlink_to(self.socket)
            with self.assertRaisesRegex(Conflict, "Socket 尚未就绪"):
                registry.resolve(identity, target)
            with self.assertRaisesRegex(Conflict, "Socket 尚未就绪"):
                registry.transport_binding(binding)

    async def test_explicit_self_ssh_connect_uses_existing_authorization_and_canonical_socket(self):
        direct = self.runtime.registry.direct_hosts
        socket = self.socket
        alias = socket.with_name("fixture-ssh.sock")
        alias.symlink_to(socket)
        owner = self.app.state.auth.identity(self.b.cookies.get(COOKIE))
        root = socket.parent
        config = ServerConfig(
            self.repo.path,
            b"l" * 32,
            frozenset({ORIGIN}),
            root,
            root,
            root,
            ssh_hosts=direct.pins,
            ssh_direct_only=True,
            self_ssh=SelfSSHConfig(("127.0.0.1", 22), alias),
        )
        app = create_app(config)
        runtime = app.state.connections
        self.addAsyncCleanup(runtime.close)
        binding = ApprovedSSHBinding(
            "127.0.0.1", 22, pwd.getpwuid(geteuid()).pw_name, str(alias), direct.get(("127.0.0.1", 22))
        )
        target = runtime.registry.enroll_verified(owner, "Fixture self SSH", binding, str(uuid4()))
        wires = []

        def transport(resolved, credential, **kwargs):
            self.assertEqual(resolved.socket_path, str(socket))
            wire = FakeWire("Self SSH fixture")
            wires.append(wire)
            return wire

        runtime.transport_factory = transport
        async with (
            AsyncBrowserClient(
                base_url=ORIGIN,
                headers={"Origin": ORIGIN},
                cookies={COOKIE: self.a.cookies.get(COOKIE)},
                transport=httpx.ASGITransport(app=app),
            ) as other,
            AsyncBrowserClient(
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
            targets = (await web.get("/api/v2/targets")).json()["items"]
            self.assertFalse(next(row for row in targets if row["id"] == target)["terminalRestricted"])
            self.assertEqual((await other.get(path + "/threads")).status_code, 404)
            self.assertNotIn("localAvailable", (await web.get("/api/v2/enrollment-policy")).json())
            self.assertEqual(len(wires), 1)
            self.assertFalse(any(method.startswith("turn/") for method, _ in wires[0].calls))
