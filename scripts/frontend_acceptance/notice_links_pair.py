"""Two synthetic targets sharing one native thread id. No external provider traffic."""

import argparse
import asyncio
from pathlib import Path
import tempfile

from notice_mute_pair import TicketTarget
from runtime_pair import probe
from runtime_pair_targets import Target, server
from rust_fixture import ACTIVE, ENROLL, login, success
from transcript_pair import ReaderTarget


class First(TicketTarget):
    expected = ["issue", "issue"]

    async def step(self, name):
        assert name == self.expected[len(self.steps)]
        service = self.service
        for _ in range(100):
            if not service.visible_tabs:
                break
            await asyncio.sleep(0.02)
        assert not service.visible_tabs and len(service.connections.active) == 2
        target = self.ids[len(self.steps)]
        entry = service.connections.active[target]
        assert service.queue.empty()
        service.enqueue(entry, ACTIVE, "complete", "link-" + str(len(self.steps)))
        await asyncio.wait_for(service.queue.join(), 3)
        assert len(self.posts) == len(self.steps) + 1
        token = self.posts[-1]
        assert service.links[token][3][0] == target
        return token


class Second(ReaderTarget):
    preview = False

    def __init__(self, root):
        Target.__init__(self, root, "beta")


async def run(home, binary, narrow):
    async with First(home / "alpha").listen() as a, Second(home / "beta").listen() as b:
        hosts = (a, b)
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        async with server(home, pin, binary) as (port, root, password):
            async with login(f"https://127.0.0.1:{port}", root, password) as client:
                a.ids = []
                for h in hosts:
                    data = success(await client.post(ENROLL, json={**h.enrollment(), "label": h.account}))
                    assert data["state"] == "online" and data["connectionEpoch"]
                    a.ids.append(data["targetId"])
                assert len(set(a.ids)) == 2
                mode = "rust" if binary else "python"
                await probe(mode, port, root / "tls.crt", password, "notice_links_pair.mjs", narrow=narrow)
                a.verify(mode)
                if not binary and not narrow:
                    b.verify(mode)
                else:
                    assert b.auth and set(b.paths) == {b.expected_path}
                    assert all(p["threadId"] == ACTIVE for p in b.calls("thread/resume"))
                    assert not any(req.get("method", "").startswith("turn/") for req in b.frames)
                assert not a.responses and not b.responses


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="f102-") as root:
        asyncio.run(run(Path(root), binary, args.narrow))
