"""Real first drag of existing pins, or first filtered reorder with an old hidden slot."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile
from uuid import uuid4

from runtime_pair import probe
from runtime_pair_targets import LABELS, Scenario, Target, server
from rust_fixture import ACTIVE, SAVED, login, success
from task_fixture_pair import READS

LAST = str(uuid4())


class SlotTarget(Target):
    def __init__(self, home, label, narrow):
        super().__init__(home, label)
        self.running = label == "alpha"
        if self.running and not narrow:
            self.saved.add(LAST)
            self.loaded.add(LAST)

    def meta(self, thread):
        item = super().meta(thread)
        if thread == LAST:
            item.update(name="alpha last", status={"type": "active", "activeFlags": []})
        return item

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params["archived"]:
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(p["threadId"] in {ACTIVE, LAST} for p in self.calls("thread/resume"))
        assert all(
            p["currentAccountOnly"] and (not p["archived"] or p["useStateDbOnly"])
            for p in self.calls("thread/list")
        )
        assert not self.responses and not self.unexpected
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert {f.get("method") for f in self.frames} <= READS | {"thread/unsubscribe"}


async def seed(client, scenario, narrow):
    states = {}
    for label in LABELS:
        path = "targets/" + scenario.targets[label]["target"] + "/preferences"
        view = success(await client.get(path))
        assert view["writable"] and view["revision"] == 0
        if narrow or label == "alpha":
            data = dict(view["data"])
            if narrow:
                data["pins"] = [ACTIVE]
            else:
                data["manualOrder"] = [ACTIVE, SAVED, LAST]
            body = dict(connectionEpoch=view["epoch"], revision=0, scope=view["scope"], data=data)
            updated = success(await client.patch(path, json=body))
            assert updated["data"] == data and updated["revision"] == 1 and not updated.get("manualRanks")
            view = updated
        states[label] = (path, view)
    return states


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(SlotTarget(home / label, label, narrow).listen())
            for label in LABELS
        ]
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        scenario = Scenario(client, hosts)
        await scenario.enroll()
        before = await seed(client, scenario, narrow)
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "catalog_slots_pair.mjs",
            narrow=narrow,
        )
        for host in hosts:
            host.verify()
            path, view = before[host.account]
            result = success(await client.get(path))
            if binary or (not narrow and host.account == "beta"):
                assert result == view
            else:
                assert result["revision"] == 2
                if narrow:
                    assert result["data"]["pins"] == [ACTIVE] and set(result["manualRanks"]) == {ACTIVE}
                else:
                    assert result["data"]["manualOrder"] == [LAST, SAVED, ACTIVE]
                    assert result["manualRanks"] == {LAST: 0, ACTIVE: 1}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe4-slots-") as folder:
        asyncio.run(run(Path(folder), binary, args.narrow))
