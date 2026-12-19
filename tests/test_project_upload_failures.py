"""Exercise stream failures without touching any real SSH destination."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

import asyncssh

from codex_rc.central.project_files import transfer
from codex_rc.domain import Conflict


class UploadTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch("codex_rc.central.project_files.same_directory", return_value=True))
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
