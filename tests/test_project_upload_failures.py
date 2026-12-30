"""Exercise stream failures without touching any real SSH destination."""

from dataclasses import replace
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

import asyncssh

from codex_rc.domain import Conflict, ThreadState
from codex_rc.server.project_files import project_directory_version, transfer
from codex_rc.server.thread_store import ThreadScope
from codex_rc.server.web_identity import WebIdentity
from codex_rc.sessions import ReadScope


class UploadTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch("codex_rc.server.project_files.same_directory", return_value=True))
        self.remote = MagicMock()
        self.remote.write = AsyncMock(return_value=3)
        self.client = AsyncMock()
        self.client.lstat.side_effect = asyncssh.SFTPNoSuchFile("missing")
        self.client.open.return_value = self.remote
        self.allowed = True

    async def upload(self, *, revoke=False):
        async def stream():
            yield b"abc"

        async def disconnected():
            if revoke:
                self.allowed = False
            return False

        def authorize():
            if not self.allowed:
                raise PermissionError

        request = SimpleNamespace(stream=stream, is_disconnected=disconnected)
        await transfer(self.client, request, "/project", "data.bin", 3, False, authorize, AsyncMock())

    def test_directory_versions_are_bound_to_the_authorized_control(self):
        owner = WebIdentity("user", "fixture", "user", "workspace", "device", 100)
        state = ThreadState("thread", {"cwd": "/project", "status": {"type": "idle"}}, attached=True)
        scope = ReadScope(state, "epoch", 0, True)
        context = ThreadScope("target", "epoch", "workspace", "user", "account", "binding")
        entry = SimpleNamespace(windows=False, rpc=SimpleNamespace(transport=self.client))

        def version(identity=owner, current=scope, binding=context):
            store = SimpleNamespace(scope=lambda _: binding)
            return project_directory_version(
                b"fixture", SimpleNamespace(thread_store=store), identity, entry, current
            )

        original = version()
        self.assertRegex(original, "^[0-9a-f]{64}$")
        for key in ("user_id", "workspace_id", "device_id", "platform_role", "issued_at"):
            self.assertNotEqual(
                original, version(replace(owner, **{key: 101 if key == "issued_at" else "other"}))
            )
        for key in ("target", "epoch", "account", "binding"):
            self.assertNotEqual(original, version(binding=replace(context, **{key: "other"})))
        self.assertNotEqual(original, version(current=replace(scope, removed_at=1)))
        self.assertNotEqual(original, version(current=replace(scope, state=replace(state, id="another"))))
        self.assertIsNone(version(current=replace(scope, live=False)))
        state.attached = False
        self.assertIsNone(version())
        state.attached = True
        state.update_metadata(dict(state.metadata, status={"type": "active"}))
        self.assertEqual(version(), original)
        state.update_metadata(dict(state.metadata, cwd="/.ssh"))
        self.assertIsNone(version())
        entry.windows = True
        state.update_metadata(dict(state.metadata, cwd=r"C:\Projects\示例"))
        self.assertRegex(version(), "^[0-9a-f]{64}$")

    async def test_ambiguous_open_never_unlinks_an_unowned_temporary(self):
        self.client.open.side_effect = asyncssh.SFTPFailure("exclusive open refused")
        with self.assertRaises(asyncssh.SFTPFailure):
            await self.upload()
        self.client.remove.assert_not_awaited()
        self.client.rename.assert_not_awaited()

    async def test_revoked_while_waiting_for_http_disconnect_check(self):
        with self.assertRaises(PermissionError):
            await self.upload(revoke=True)
        self.client.rename.assert_not_awaited()
        self.client.remove.assert_awaited_once_with(self.client.open.await_args.args[0])

    async def test_space_exhaustion_cleans_only_owned_temporary(self):
        self.remote.write.side_effect = OSError("full")
        with self.assertRaises(OSError):
            await self.upload()
        self.client.rename.assert_not_awaited()
        self.client.remove.assert_awaited_once_with(self.client.open.await_args.args[0])

    async def test_concurrent_destination_creation_never_overwrites(self):
        self.client.rename.side_effect = asyncssh.SFTPFileAlreadyExists("exists")
        with self.assertRaises(Conflict):
            await self.upload()
        self.client.remove.assert_awaited_once_with(self.client.open.await_args.args[0])
        self.client.posix_rename.assert_not_awaited()
