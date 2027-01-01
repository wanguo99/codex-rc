"""Exercise stream failures without touching any real SSH destination."""

from dataclasses import replace
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

import asyncssh
from test_commercial_writes_receipts import WriteFixture

from codex_rc.domain import Conflict, ThreadState
from codex_rc.server.project_files import project_directory_version, transfer
from codex_rc.server.thread_store import ThreadScope
from codex_rc.server.web_identity import WebIdentity
from codex_rc.sessions import ReadScope


class UploadRouteTests(WriteFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.enterContext(patch("codex_rc.server.project_files.same_directory", return_value=True))
        self.sftp = AsyncMock()
        self.sftp.lstat.side_effect = asyncssh.SFTPNoSuchFile("missing")
        self.remote = MagicMock()
        self.remote.write = AsyncMock()
        self.sftp.open.return_value = self.remote
        self.wire.open_project_sftp = AsyncMock(return_value=self.sftp)
        await self.attach()
        self.version = (await self.a.get(self.thread + "/control")).json()["projectDirectoryVersion"]
        self.assertTrue(self.version)

    async def upload(self):
        async def chunks():
            yield b"first"
            yield b"second"

        self.clock = self.enterContext(patch("codex_rc.server.project_files.monotonic", return_value=0))
        response = await self.a.post(
            self.thread + "/project-files",
            params={"connectionEpoch": self.epoch},
            content=chunks(),
            headers={
                "Content-Type": "application/octet-stream",
                "Content-Length": "11",
                "X-RC-Project-Directory-Version": self.version,
                "X-RC-File-Name": "fixture.bin",
            },
        )
        self.remote.write.assert_awaited_once_with(b"first")
        self.sftp.rename.assert_not_awaited()
        self.sftp.remove.assert_awaited_once_with(self.sftp.open.await_args.args[0])
        self.assertFalse(self.calls("turn/start"))
        self.assertEqual(response.json()["code"], f"HTTP_{response.status_code}")
        return response.status_code, response.json()["detail"]

    async def test_device_revocation_after_first_chunk_stops_before_the_next_write(self):
        def revoke(chunk):
            self.repo.revoke(self.identity.user_id, self.identity.device_id)
            self.clock.return_value = 3
            return len(chunk)

        self.remote.write.side_effect = revoke
        self.assertEqual(await self.upload(), (403, "授权已变化，请重新登录。"))

    async def test_target_revocation_after_first_chunk_stops_before_the_next_write(self):
        def revoke(chunk):
            with self.repo.db(write=True) as db:
                db.execute("DELETE FROM target_grants WHERE target_id=?", (self.target,))
            self.clock.return_value = 3
            return len(chunk)

        self.remote.write.side_effect = revoke
        self.assertEqual(await self.upload(), (403, "授权已变化，请重新登录。"))

    async def test_sftp_denial_does_not_report_a_login_failure(self):
        self.remote.write.side_effect = asyncssh.SFTPPermissionDenied("synthetic refusal")
        self.assertEqual(await self.upload(), (403, "SSH 用户无权写入此工程目录。"))

    async def test_file_permission_error_is_not_device_revocation(self):
        self.remote.write.side_effect = PermissionError()
        self.assertEqual(await self.upload(), (503, "工程文件上传未确认，请核对目标目录后重试。"))

    async def test_short_write_is_not_device_revocation(self):
        self.remote.write.return_value = 4
        self.assertEqual(await self.upload(), (503, "工程文件上传未确认，请核对目标目录后重试。"))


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
