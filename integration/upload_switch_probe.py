"""Isolated A upload. Keep the real service response pending until the user switches threads."""

import asyncio
from contextlib import asynccontextmanager
import json
import os
from unittest.mock import patch
from uuid import uuid4

FIRST = "original.bin"
CONTENT = b"synthetic-first-file"
STAGES = ("stored", "release", "finish")


def check_files(root):
    """Check both synthetic destinations, including any uncommitted staging file."""
    original = root / "workspace"
    second = original / "example"
    saved = original / FIRST
    assert not any(p.is_symlink() for p in (original, second, saved))
    assert set(root.iterdir()) == {original}
    assert set(original.iterdir()) == {second, saved}
    assert not any(second.iterdir())
    assert saved.is_file() and saved.read_bytes() == CONTENT
    return saved.stat().st_size


class ReceiptGate:
    """Hold only the first H101 response at the fixture's ASGI boundary, without rewriting it."""

    def __init__(self, thread):
        self.thread = thread
        self.posts = 0
        self.status = 0
        self.ready = asyncio.Event()
        self.release = asyncio.Event()
        self.finished = asyncio.Event()
        self.outcome = "pending"

    def wrap(self, app):
        async def gated(scope, receive, send):
            if (
                scope["type"] != "http"
                or scope["method"] != "POST"
                or not scope["path"].endswith("/project-files")
            ):
                return await app(scope, receive, send)
            self.posts += 1
            assert self.posts == 1 and scope["path"].endswith(f"/threads/{self.thread}/project-files")
            messages = []

            async def capture(message):
                messages.append(message)

            await app(scope, receive, capture)
            start, *parts = messages
            assert start["type"] == "http.response.start" and parts
            assert all(p["type"] == "http.response.body" for p in parts)
            assert not parts[-1].get("more_body")
            self.status = start["status"]
            body = b"".join(p.get("body", b"") for p in parts)
            assert self.status == 201 and json.loads(body) == {"name": FIRST, "size": len(CONTENT)}
            self.ready.set()
            await asyncio.wait_for(self.release.wait(), 25)
            try:
                for message in messages:
                    await send(message)
                # Depending on the transport, returning may also mean an ignored
                # write to a closed client. It never proves the browser saw 201.
                self.outcome = "send-returned"
            except OSError:
                self.outcome = "send-error"
            finally:
                self.finished.set()

        return gated


def main():
    # These imports are only available inside the disposable pinned source tree.
    from interaction_pair import InteractionTarget, READS
    import runtime_pair_targets
    from rust_fixture import ACTIVE, SAVED
    from single_target import run_single

    class UploadSwitch(runtime_pair_targets.Target):
        barrier = InteractionTarget.barrier

        def __init__(self, root):
            super().__init__(root, "alpha")
            self.running = False
            self.other = str(uuid4())
            self.loaded.add(self.other)
            self.saved.add(self.other)
            self.gate = ReceiptGate(ACTIVE)
            self.steps = []
            self.errors = []

        def meta(self, thread):
            row = super().meta(thread)
            if thread == self.other:
                row.update(name="alpha second", cwd="/workspace/example")
            return row

        @asynccontextmanager
        async def listen(self):
            serve = runtime_pair_targets.serve

            def controlled(app, *args):
                return serve(self.gate.wrap(app), *args)

            pipe = self.root / "steps.sock"
            async with super().listen(), await asyncio.start_unix_server(self.barrier, path=pipe, limit=32):
                pipe.chmod(0o600)
                with (
                    patch.dict(os.environ, {"RC_TEST_INTERACTION_PIPE": str(pipe)}),
                    patch.object(runtime_pair_targets, "serve", controlled),
                ):
                    yield self

        async def stage(self, action):
            assert STAGES[len(self.steps)] == action
            if action == "stored":
                await asyncio.wait_for(self.gate.ready.wait(), 4)
                assert not self.gate.release.is_set()
            elif action == "release":
                assert self.gate.ready.is_set() and not self.gate.finished.is_set()
                self.gate.release.set()
                await asyncio.wait_for(self.gate.finished.wait(), 4)
            else:
                assert self.gate.finished.is_set()
            check_files(self.file_root)
            assert self.gate.posts == 1 and self.gate.status == 201
            self.steps.append(action)

        def verify(self, mode):
            assert mode == "python" and tuple(self.steps) == STAGES and not self.errors
            assert self.auth and set(self.paths) == {self.expected_path}
            assert not self.unexpected and not self.responses and not self.pending
            assert self.loaded == {ACTIVE, self.other} and self.saved == {*self.loaded, SAVED}
            assert all(cmd == "/usr/bin/id -u" for cmd in self.commands)
            assert all(frame.get("method") in READS for frame in self.frames)
            resumed = self.calls("thread/resume")
            assert all(row["threadId"] in self.loaded for row in resumed)
            assert self.gate.posts == 1 and self.gate.outcome in {"send-returned", "send-error"}
            evidence = dict(
                status=self.gate.status,
                release=self.gate.outcome,
                posts=self.gate.posts,
                originalBytes=check_files(self.file_root),
                secondFiles=len(list((self.file_root / "workspace/example").iterdir())),
                resumes=len(resumed),
                threadStarts=len(self.calls("thread/start")),
                starts=len(self.calls("turn/start")),
                steers=len(self.calls("turn/steer")),
                interrupts=len(self.calls("turn/interrupt")),
                answers=len(self.responses),
            )
            print("UPLOAD " + json.dumps(evidence, sort_keys=True), flush=True)

    run_single(UploadSwitch, "upload_switch_pair.mjs", __doc__)


if __name__ == "__main__":
    assert __debug__ and os.geteuid() and os.environ["HOME"] == "/r"
    main()
