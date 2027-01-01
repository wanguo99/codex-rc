"""W16-178/179. Real Python service and a single disposable SSH/SFTP target.

changed/stable publish the directory with an older H086 still in flight.
silent/same/batch have no native announcement. native changes only the
native directory. late/late-same delay the final pre-upload H086 itself.
"""

import argparse
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from interaction_pair import InteractionTarget
from rust_fixture import ACTIVE, eventually
import runtime_pair_targets
from single_target import run
from status_controls_pair import READS

PUBLISHED = ("changed", "stable")
SCANNED = ("silent", "late", "late-batch", "transit")
CASES = (*PUBLISHED, *SCANNED, "same", "batch", "native", "late-same", "transit-same")


class DirectoryTarget(InteractionTarget):
    def __init__(self, home, case):
        super().__init__(home)
        self.case = case
        self.running = False
        self.pending = None
        self.checks = []
        self.files = {}
        self.manager = None
        self.ready = None
        self.actions = ["inspect"]
        if case in PUBLISHED:
            self.actions[:0] = ["older", "publish"]
        elif case in SCANNED:
            self.actions[:0] = ["silent", "scanned"]
        else:
            self.actions.insert(0, "silent")

    def cached(self):
        [entry] = self.app.state.connections.active.values()
        if self.manager is None:
            self.manager = entry.manager
            self.epoch = entry.manager.epoch
        assert entry.manager is self.manager and self.epoch == self.manager.epoch
        return self.manager.require(ACTIVE).metadata.get("cwd")

    async def stage(self, action):
        assert action == self.actions[len(self.steps)]
        self.steps.append(action)
        if action == "inspect":
            self.inspect()
            return
        if action in ("older", "publish"):
            self.title = action
            if action == "publish":
                if self.case == "changed":
                    self.cwd = "/workspace/example"
                await self.emit("thread/started", thread=self.meta(ACTIVE))
            await self.emit("thread/name/updated", threadName=self.meta(ACTIVE)["name"])
            return
        # Observe the service cache. Do not change it or request a refresh.
        if action == "silent":
            assert self.cached() == self.cwd == "/workspace"
            if self.case in (*SCANNED, "native"):
                self.cwd = "/workspace/example"
        if self.case in SCANNED:
            # Each existing private pipe call has a 5 s deadline. Split the
            # wait for the periodic scan over two calls, without retrying writes.
            async def ready():
                return self.cached() == self.cwd

            try:
                await eventually(ready, 4)
            except TimeoutError:
                if action == "scanned":
                    raise
        self.ready = self.cached() == self.cwd

    def inspect(self):
        root = self.file_root / "workspace"
        other = root / "example"
        assert set(self.file_root.iterdir()) == {root}
        assert root.is_dir() and other.is_dir() and not root.is_symlink() and not other.is_symlink()
        bodies = {"fixture.txt": b"A" * (2**20 + 1)}
        if self.case in ("batch", "late-batch"):
            bodies["other.txt"] = b"B" * (2**20 + 2)
        files = set(root.rglob("*")) - {other}
        self.files = {
            "original": sum(f.parent == root for f in files),
            "replacement": sum(f.parent == other for f in files),
            "extra": sum(f.name not in bodies or f.parent not in (root, other) for f in files),
            "turns": sum(f.get("method", "").startswith("turn/") for f in self.frames),
        }
        assert not self.files["extra"]
        for path in files:
            assert path.is_file() and not path.is_symlink() and path.read_bytes() == bodies[path.name]
        self.files["complete"] = len(files)

    def verify(self, mode):
        assert mode == "python" and self.steps == self.actions
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert self.loaded == self.saved == {ACTIVE} and not self.responses
        assert not self.unexpected and not self.errors
        assert {f.get("method") for f in self.frames} <= READS
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        actual = self.files.copy()
        self.inspect()
        assert self.files == actual
        if self.case not in PUBLISHED:
            assert self.ready == (self.case != "native")
        expected = {
            "stable": 1,
            "same": 1,
            "late-same": 1,
            "transit-same": 1,
            "batch": 2,
            "late-batch": 1,
        }.get(self.case, 0)
        assert self.files == dict(original=expected, replacement=0, extra=0, turns=0, complete=expected)
        self.checks.append(
            {
                "id": "FE13.upload.native",
                "scope": "临时 SFTP 原目录原件数及内容已核实，变化目录为空，无原生轮次写入",
                "check": "scripts/frontend_acceptance/fe13_upload_catalog_pair.py:"
                + str(sys._getframe().f_lineno),
            }
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, required=True)
    parser.add_argument("--action", choices=("overflow", "confirmed", "picker", "list"), default="overflow")
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    if args.action == "confirmed" and args.case not in PUBLISHED:
        parser.error("confirmed requires changed or stable")
    if args.action == "list" and (not args.narrow or args.case not in ("late", "late-same", "silent")):
        parser.error("list requires a narrow viewport and a single file with a hidden catalogue")
    if args.case == "late-batch" and args.action != "picker":
        parser.error("late-batch requires a direct file selection")
    with TemporaryDirectory(prefix="u16-") as root:
        home = Path(root)
        host = DirectoryTarget(home / "alpha", args.case)
        original = runtime_pair_targets.create_app

        def capture(config):
            host.app = original(config)
            return host.app

        env = {"RC_UPLOAD_DIRECTORY": args.case, "RC_UPLOAD_ACTION": args.action}
        output = StringIO()
        passed = False
        try:
            with (
                patch.object(runtime_pair_targets, "create_app", capture),
                patch.dict(os.environ, env),
                redirect_stdout(output),
            ):
                asyncio.run(run(home, None, args.narrow, lambda _: host, "fe13_upload_catalog_pair.mjs"))
            passed = True
        finally:
            if output.getvalue():
                result = json.loads(output.getvalue())
                if not passed:
                    result.setdefault("failed", "native")
                result.update(
                    case=args.case,
                    action=args.action,
                    files=host.files,
                    ready=host.ready,
                    serviceChecks=host.checks,
                )
                print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
