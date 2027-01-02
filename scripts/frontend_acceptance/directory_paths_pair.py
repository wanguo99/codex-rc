"""Real signed navigation and retry after a private SFTP subtree changes."""

import asyncio
from contextlib import asynccontextmanager, suppress
import os
from unittest.mock import patch

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class PathTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.folder = self.file_root / "workspace/example/paged"
        self.folder.mkdir()
        self.children = [".hidden", "a-unavailable", "b-other"] + [f"z{i:03d}" for i in range(81)]
        for name in self.children:
            (self.folder / name).mkdir()
        self.steps = 0

    @asynccontextmanager
    async def listen(self):
        async with super().listen() as host:
            # Each browser trigger permits one reversible change. No path,
            # request data or credentials cross this byte-only control file.
            marker = self.root / "move-stage"
            marker.touch(mode=0o600)
            with patch.dict(os.environ, {"FE4_PATH_STAGE": str(marker)}):
                task = asyncio.create_task(self.moves(marker))
                try:
                    yield host
                finally:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task

    async def moves(self, marker):
        child = self.folder / "a-unavailable"
        aside = self.root / "temporary-absence"
        # A disappeared path is a transient 502 on Rust. Use a harmless
        # non-directory occupying the old name to exercise a final refusal
        # on both backends without altering any HTTP response.
        file = self.root / "placeholder"
        file.touch(mode=0o600)
        for n in range(14):
            while marker.stat().st_size <= 2 * n:
                await asyncio.sleep(0.01)
            assert marker.read_bytes()[-1] == n + 1
            if n % 2:
                child.rename(file)
                aside.rename(child)
            else:
                child.rename(aside)
                file.rename(child)
            self.steps += 1
            with marker.open("ab") as f:
                f.write(b".")

    def verify(self, _mode):
        assert self.steps == 14 and sorted(p.name for p in self.folder.iterdir()) == self.children
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p["currentAccountOnly"] for p in self.calls("thread/list"))
        assert not {j.get("method") for j in self.frames} - {
            "initialize",
            "initialized",
            "account/read",
            "account/rateLimits/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            "thread/turns/list",
            "thread/items/list",
            "thread/unsubscribe",
            "model/list",
        }


if __name__ == "__main__":
    run_single(PathTarget, "directory_paths_pair.mjs", __doc__)
