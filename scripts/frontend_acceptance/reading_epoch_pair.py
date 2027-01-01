"""Reconnect a single synthetic SSH account while reloading an interrupted bookmark."""

import argparse
import asyncio
from pathlib import Path
import tempfile
from urllib.parse import quote

from plan_target import PlanTarget
from runtime_pair import probe
from runtime_pair_targets import server
from rust_fixture import ENROLL, eventually, login, success


class EpochTarget(PlanTarget):
    sequence = ("same", "changed")

    def __init__(self, home, narrow):
        super().__init__(home)
        self.running = False
        self.narrow = narrow
        self.text = "\n\n".join(f"Reading fixture paragraph {i}" for i in range(120))
        self.epochs = []

    async def enroll(self, client):
        self.api_client = client
        record = success(await client.post(ENROLL, json={**self.enrollment(), "label": "alpha"}))
        assert record["state"] == "online"
        self.epochs.append(record["connectionEpoch"])
        self.path_api = "targets/" + quote(record["targetId"], safe="")
        self.revision = success(await client.get("targets"))["items"][0]["configRevision"]

    async def advance(self, step):
        # Called only by the fixed local sequence and only after the previous
        # document has left. Reauthenticate the same temporary binding.
        path = self.path_api
        offline = success(
            await self.api_client.post(path + "/disconnect", json={"connectionEpoch": self.epochs[-1]})
        )
        assert offline["manuallyDisconnected"]
        if step == "changed":
            if self.narrow:
                self.account = "other-synthetic-account"
            else:
                rename = success(
                    await self.api_client.patch(
                        path, json={"label": "renamed", "expectedRevision": self.revision}
                    )
                )
                assert rename["configRevision"] == self.revision + 1
        state = success(await self.api_client.post(path + "/connect", json=self.enrollment()["credential"]))

        async def ready():
            value = success(await self.api_client.get(path + "/status"))
            return value if value["state"] == "online" else None

        if state["state"] != "online":
            state = await eventually(ready, 5)
        assert state["connectionEpoch"] not in self.epochs
        self.epochs.append(state["connectionEpoch"])

    def verify(self):
        self.verify_reads()
        assert len(self.epochs) == 3 and len(self.auth) == 3
        assert all(c == "/usr/bin/id -u" for c in self.commands)


async def run(home, binary, narrow):
    async with EpochTarget(home / "alpha", narrow).listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        async with server(home, pin, binary) as (port, root, password):
            async with login(f"https://127.0.0.1:{port}", root, password) as client:
                await host.enroll(client)
                await probe(
                    "rust" if binary else "python",
                    port,
                    root / "tls.crt",
                    password,
                    "reading_epoch_pair.mjs",
                    narrow=narrow,
                )
                host.verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe5-epoch-") as folder:
        asyncio.run(run(Path(folder), binary, args.narrow))
