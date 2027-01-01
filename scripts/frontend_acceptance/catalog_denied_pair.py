"""Revoke only temporary, newly enrolled synthetic SSH fixtures, never any native thread."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile
from urllib.parse import quote

from plan_target import PlanTarget, READS
from runtime_pair import probe
from runtime_pair_targets import Target, server
from rust_fixture import ACTIVE, ENROLL, SAVED, login, question, success

LABELS = ("alpha", "beta", "gamma", "delta")


class Controller(PlanTarget):
    sequence = ("revoke",)

    async def advance(self, step):
        assert step == "revoke" and len(set(self.registered)) == len(LABELS)
        for ident in self.registered[:-1]:
            removal = success(await self.client.delete("targets/" + quote(ident, safe="")))
            assert removal["accepted"]
        visible = success(await self.client.get("targets"))["items"]
        self.survivor = [t["id"] for t in visible] == self.registered[-1:]


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        alpha = Controller(home / LABELS[0])
        hosts = [alpha] + [Target(home / label, label) for label in LABELS[1:]]
        for h in hosts:
            h.running = h.account == "gamma"
            h.pending = question() if h.running else None
            await stack.enter_async_context(h.listen())
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        alpha.client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        alpha.registered = []
        for h in hosts:
            state = success(await alpha.client.post(ENROLL, json={**h.enrollment(), "label": h.account}))
            assert state["state"] == "online" and state["connectionEpoch"]
            alpha.registered.append(state["targetId"])
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "catalog_denied_pair.mjs",
            narrow=narrow,
        )
        assert alpha.observed == ["revoke"] and alpha.survivor
        for h in hosts:
            assert h.auth and set(h.paths) == {h.expected_path}
            assert h.loaded == {ACTIVE} and h.saved == {ACTIVE, SAVED}
            assert all(p["threadId"] == ACTIVE for p in h.calls("thread/resume"))
            assert all(p["currentAccountOnly"] and not p["archived"] for p in h.calls("thread/list"))
            assert all(c == "/usr/bin/id -u" for c in h.commands)
            assert not h.responses and not h.unexpected
            assert {f.get("method") for f in h.frames} <= READS


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe4-denied-") as folder:
        asyncio.run(run(Path(folder), binary, args.narrow))
