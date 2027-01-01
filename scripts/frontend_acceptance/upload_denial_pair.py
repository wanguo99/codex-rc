"""Exercise 403/503/429 responses of the unmodified Python upload endpoint.

Only the pinned, disposable SSH test peer changes its SFTP responses. The
Rust variant checks for its explicit refusal and zero SFTP OPEN calls.
"""

import asyncio
from contextlib import asynccontextmanager
import os
import re
from unittest.mock import patch

import asyncssh
import rust_fixture

from delivery_pair import Delivery
from single_target import run_single


class RejectedUploads(Delivery):
    def __init__(self, root):
        super().__init__(root)
        self.held = asyncio.Event()
        self.release = asyncio.Event()
        self.opens = 0
        self.steps = []

    async def step(self, reader, writer):
        try:
            action = await asyncio.wait_for(reader.readline(), 5)
            if action == b"waiting\n" and not self.steps:
                await asyncio.wait_for(self.held.wait(), 4)
            elif action == b"finish\n" and self.steps == [b"waiting\n"]:
                self.release.set()
            else:
                raise AssertionError
            self.steps.append(action)
            writer.write(b"ok")
        except Exception:
            self.failed = True
            writer.write(b"failed")
        finally:
            writer.close()
            await writer.wait_closed()

    @asynccontextmanager
    async def listen(self):
        peer = self

        class Files(asyncssh.SFTPServer):
            async def open(self, path, pflags, attrs):
                peer.opens += 1
                if (
                    not re.fullmatch(rb"/workspace/\.codex-rc-upload-[a-f0-9]{32}\.part", path)
                    or not pflags & asyncssh.FXF_EXCL
                    or not pflags & asyncssh.FXF_WRITE
                ):
                    peer.failed = True
                    raise asyncssh.SFTPPermissionDenied("Unexpected file")
                if peer.opens == 1:
                    raise asyncssh.SFTPPermissionDenied("Synthetic directory permission")
                if peer.opens == 2:
                    raise asyncssh.SFTPFailure("Synthetic transfer failure")
                if peer.opens != 3:
                    peer.failed = True
                    raise asyncssh.SFTPFailure("Unexpected retry")
                peer.held.set()
                await asyncio.wait_for(peer.release.wait(), 9)
                return super().open(path, pflags, attrs)

        # Replace only this fixture's constructor. The application and the SSH
        # client keep their original classes and permission checks.
        class PeerSSH:
            SFTPServer = Files

            def __getattr__(self, key):
                return getattr(asyncssh, key)

        pipe = self.root / "steps.sock"
        with patch.object(rust_fixture, "asyncssh", PeerSSH()):
            async with super().listen(), await asyncio.start_unix_server(self.step, path=pipe, limit=32):
                pipe.chmod(0o600)
                with patch.dict(os.environ, {"RC_TEST_INTERACTION_PIPE": str(pipe)}):
                    yield self

    def verify(self, mode):
        self.verify_delivery([], running=False)
        python = mode == "python"
        assert self.opens == (3 if python else 0)
        assert self.steps == ([b"waiting\n", b"finish\n"] if python else [])
        workspace = self.file_root / "workspace"
        assert set(self.file_root.iterdir()) == {workspace}
        assert not any((workspace / "example").iterdir())
        assert {p.name for p in workspace.iterdir()} == ({"example", "held.bin"} if python else {"example"})
        if python:
            held = workspace / "held.bin"
            assert held.is_file() and not held.is_symlink() and held.read_bytes() == b"hold"


if __name__ == "__main__":
    run_single(RejectedUploads, "upload_denial_pair.mjs", __doc__)
