"""Reconnect a synthetic reader under a paused startup, using the real target APIs."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from runtime_pair import probe
from runtime_pair_targets import server
from rust_fixture import ENROLL, eventually, login, success
from transcript_pair import ReaderTarget


class ControlledReader(ReaderTarget):
    preview = False
    expected = ()

    @asynccontextmanager
    async def listen(self):
        self.failed = False
        self.steps = []
        path = self.root / "e"
        async with super().listen(), await asyncio.start_unix_server(self.control, path=path):
            with patch.dict(os.environ, {"RC_READER_SOCKET": str(path)}):
                yield self

    async def control(self, reader, writer):
        # Only ordered, fixed fixture steps can be requested. All target,
        # account and credential data stay in the isolated Python process.
        try:
            name = (await asyncio.wait_for(reader.readline(), 5)).decode().strip()
            assert self.expected[len(self.steps)] == name
            await self.step(name)
            self.steps.append(name)
            writer.write(b"ok")
            await writer.drain()
        except Exception:
            self.failed = True
        finally:
            writer.close()
            await writer.wait_closed()

    async def enroll(self, client):
        self.api_client = client
        view = success(await client.post(ENROLL, json={**self.enrollment(), "label": "alpha"}))
        assert view["state"] == "online" and view["connectionEpoch"]
        self.api_path = "targets/" + view["targetId"]
        self.epoch = view["connectionEpoch"]
        self.revision = success(await client.get(self.api_path))["configRevision"]

    async def step(self, name):
        gone = success(
            await self.api_client.post(self.api_path + "/disconnect", json={"connectionEpoch": self.epoch})
        )
        assert gone["manuallyDisconnected"]
        if name == "account":
            self.account = "alpha-alternate"
        elif name == "revision":
            changed = success(
                await self.api_client.patch(
                    self.api_path, json={"label": "revised", "expectedRevision": self.revision}
                )
            )
            self.revision += 1
            assert changed["configRevision"] == self.revision
        else:
            assert name == "stable"
        result = success(
            await self.api_client.post(self.api_path + "/connect", json=self.enrollment()["credential"])
        )

        async def online():
            current = success(await self.api_client.get(self.api_path + "/status"))
            return current if current["state"] == "online" else None

        if result["state"] != "online":
            result = await eventually(online, 10)
        epoch = result["connectionEpoch"]
        assert epoch and epoch != self.epoch
        self.epoch = epoch

    def finished(self):
        assert not self.failed and tuple(self.steps) == self.expected
        assert not self.responses
        assert all(c == "/usr/bin/id -u" for c in self.commands)


class Reopened(ControlledReader):
    expected = ("stable", "revision", "account")

    def verify(self, mode):
        super().verify(mode)
        assert len(self.auth) == 4 and self.account == "alpha-alternate"
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))


async def run(home, binary, narrow, factory, script):
    async with factory(home / "alpha").listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        async with server(home, pin, binary) as (port, root, password):
            async with login(f"https://127.0.0.1:{port}", root, password) as client:
                await host.enroll(client)
                mode = "rust" if binary else "python"
                await probe(mode, port, root / "tls.crt", password, script, narrow=narrow)
                host.finished()
                host.verify(mode)


def run_reader(factory, script):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe102-") as directory:
        asyncio.run(run(Path(directory), binary, args.narrow, factory, script))


if __name__ == "__main__":
    run_reader(Reopened, "epoch_locator_pair.mjs")
