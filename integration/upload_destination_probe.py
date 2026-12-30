"""Single synthetic user and thread, two directories inside that user's temporary SFTP root."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import socket
import tempfile
from unittest.mock import patch

FILES = {"first.bin": b"synthetic-first", "second.bin": b"synthetic-second"}
CASES = ("stable", "visible", "late")


def storage(root, case):
    """Return counts and byte equality only, including unexpected staging artifacts."""
    assert case in CASES
    before = root / "workspace"
    after = before / "example"
    assert set(root.iterdir()) == {before}
    assert all(not d.is_symlink() and d.is_dir() for d in (before, after))
    expected = FILES if case == "stable" else {"first.bin": FILES["first.bin"]}
    counts = {}
    for key, folder in (("original", before), ("changed", after)):
        files = set(folder.iterdir()) - {after}
        counts[key] = len(files)
        counts[key + "Exact"] = sum(
            p.name in expected and not p.is_symlink() and p.is_file() and p.read_bytes() == expected[p.name]
            for p in files
        )
    return counts


async def scenario(home, group, case, narrow):
    from interaction_pair import InteractionTarget, READS
    from runtime_pair import probe
    from runtime_pair_targets import Target, server
    from rust_fixture import ACTIVE, ENROLL, login, success

    class Destination(Target):
        barrier = InteractionTarget.barrier

        def __init__(self):
            super().__init__(home / "alpha", "alpha")
            self.saved = {ACTIVE}
            self.running = False
            self.steps = []
            self.errors = []
            self.reads = [0, 0]
            self.pending_reads = 0

        @asynccontextmanager
        async def listen(self):
            pipe = self.root / "steps.sock"
            async with super().listen(), await asyncio.start_unix_server(self.barrier, path=pipe, limit=32):
                pipe.chmod(0o600)
                with patch.dict(os.environ, {"RC_TEST_INTERACTION_PIPE": str(pipe)}):
                    yield self

        async def check_control(self):
            # This is the same synthetic owner that created the disposable target.
            # Do not send responses from the observer to the page.
            path = f"targets/{self.target}/threads/{ACTIVE}/control"
            async with asyncio.timeout(4):
                while True:
                    reply = await self.client.get(path)
                    assert reply.status_code == 200
                    data = reply.json()
                    thread = data["thread"]
                    assert data["targetId"] == self.target and data["epoch"] == self.epoch
                    assert thread["id"] == ACTIVE and thread["canSend"] and thread.get("activeTurnId") is None
                    if thread["cwd"] == self.cwd:
                        self.reads[int("move" in self.steps)] += 1
                        return
                    self.pending_reads += 1
                    assert self.cwd == "/workspace/example" and thread["cwd"] == "/workspace"
                    await asyncio.sleep(0.1)

        async def stage(self, action):
            sequence = ("original", "finish") if case == "stable" else ("original", "move", "finish")
            assert sequence[len(self.steps)] == action
            self.steps.append(action)
            if action != "finish":
                assert not any(storage(self.file_root, case).values())
            if action == "move":
                assert self.loaded == self.saved == {ACTIVE} and self.cwd == "/workspace"
                self.cwd = "/workspace/example"
                if case == "visible":
                    # Tie a visible title to the new metadata of this same thread.
                    self.title = "moved"
                await self.emit("thread/started", thread=self.meta(ACTIVE))
            await self.check_control()

        def verify(self):
            assert self.steps[-1:] == ["finish"] and not self.errors
            assert self.auth and all(name == self.login for name, _ in self.auth)
            assert set(self.paths) == {self.expected_path}
            assert not self.unexpected and not self.responses and not self.pending
            assert self.loaded == self.saved == {ACTIVE} and not self.running
            assert all(cmd == "/usr/bin/id -u" for cmd in self.commands)
            assert all(frame.get("method") in READS for frame in self.frames)
            assert all(frame.get("params", {}).get("threadId", ACTIVE) == ACTIVE for frame in self.frames)

        def report(self, complete):
            return dict(
                case=case,
                group=group,
                verified=complete,
                steps=len(self.steps),
                errors=len(self.errors),
                previousReads=self.reads[0],
                currentReads=self.reads[1],
                pendingReads=self.pending_reads,
                resumes=len(self.calls("thread/resume")),
                threadStarts=len(self.calls("thread/start")),
                starts=len(self.calls("turn/start")),
                steers=len(self.calls("turn/steer")),
                interrupts=len(self.calls("turn/interrupt")),
                answers=len(self.responses),
                **storage(self.file_root, case),
            )

    binary = Path("candidate").resolve(strict=True) if group in "CD" else None
    assert bool(binary) == Path("candidate").exists()
    complete = False
    async with Destination().listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        try:
            async with server(home, pin, binary) as (port, root, password):
                async with login(f"https://127.0.0.1:{port}", root, password) as client:
                    request = {**host.enrollment(), "label": host.account}
                    target = success(await client.post(ENROLL, json=request))
                    assert target["state"] == "online" and target["connectionEpoch"]
                    host.client = client
                    host.target, host.epoch = target["targetId"], target["connectionEpoch"]
                    with patch.dict(os.environ, {"RC_DESTINATION": case, "RC_GROUP": group}):
                        await probe(
                            "rust" if binary else "python",
                            port,
                            root / "tls.crt",
                            password,
                            "upload_destination_pair.mjs",
                            narrow=narrow,
                        )
                    host.verify()
                    complete = True
        finally:
            print("DESTINATION " + json.dumps(host.report(complete), sort_keys=True), flush=True)


if __name__ == "__main__":
    assert __debug__ and os.geteuid() and os.environ["HOME"] == os.environ["TMPDIR"] == "/r"
    assert {device for _, device in socket.if_nameindex()} == {"lo"}
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("group", choices=tuple("ABCD"))
    parser.add_argument("case", choices=CASES)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="destination-") as temp:
        asyncio.run(scenario(Path(temp), args.group, args.case, args.narrow))
