"""Disposable Linux directory selection, SFTP creation and native session checks."""

import argparse
import asyncio
from pathlib import Path
import tempfile

from runtime_pair import probe
from runtime_pair_targets import Target, server
from rust_fixture import ACTIVE, ENROLL, SAVED, login, success


class DirectoryTarget(Target):
    """Use the fixture's private SFTP root and a synthetic native account."""

    def __init__(self, home):
        super().__init__(home, "alpha")
        self.created = {}

    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.created:
            row.update(cwd=self.created[thread], name="Created in session-dir")
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/start":
            assert params == {"cwd": "/workspace/session-dir"}
            assert not self.created
            assert (self.file_root / "workspace/session-dir").is_dir()
            result = await super().rpc(ws, method, params)
            thread = result["thread"]["id"]
            self.created[thread] = params["cwd"]
            return {"thread": self.meta(thread)}
        return await super().rpc(ws, method, params)

    def verify(self):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert len(self.created) == 1
        assert self.loaded == {ACTIVE, *self.created}
        assert self.saved == {ACTIVE, SAVED, *self.created}
        assert all(p["threadId"] in self.loaded for p in self.calls("thread/resume"))
        calls = [
            frame["method"]
            for frame in self.frames
            if frame.get("method") in ("fs/getMetadata", "thread/start")
        ]
        assert calls == ["fs/getMetadata", "thread/start"], calls
        assert [call["path"] for call in self.calls("fs/getMetadata")] == ["/workspace/session-dir"]
        assert not any(frame.get("method", "").startswith("turn/") for frame in self.frames)
        assert {p.name for p in (self.file_root / "workspace").iterdir()} == {"session-dir", "example"}


async def run(home, binary, narrow):
    async with DirectoryTarget(home / "alpha").listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        async with server(home, pin, binary) as (port, root, password):
            async with login(f"https://127.0.0.1:{port}", root, password) as client:
                record = success(await client.post(ENROLL, json={**host.enrollment(), "label": host.account}))
                assert record["state"] == "online" and record["connectionEpoch"]
                await probe(
                    "rust" if binary else "python",
                    port,
                    root / "tls.crt",
                    password,
                    "directory_pair.mjs",
                    narrow=narrow,
                )
                host.verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe4-directory-") as directory:
        asyncio.run(run(Path(directory), binary, args.narrow))
