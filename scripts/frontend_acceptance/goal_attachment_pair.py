"""Pair long goals against the in-memory filesystem from tests/test_goal_files.py.

Use PYTHONPATH=backend:scripts:tests. No application data or user files are opened.
"""

from uuid import uuid4

from codex_rc.goal_files import parse_reference, write_goal_file
from rust_fixture import ACTIVE
from task_fixture_pair import GoalTarget, run_cases, update
from test_goal_files import GoalFileRpc

LONG = "😀" * 4000 + "末"
MAXIMUM = "第一步\n" + "正文" * 14996 + "验收完成"
INLINE = "字" * 4000
REPLACE = "合成重拟" * 1100
FINAL = "合成短目标"
FS = {"fs/getMetadata", "fs/createUniqueDirectory", "fs/readDirectory", "fs/writeFile", "fs/readFile"}


class Attached(GoalTarget):
    def __init__(self, root, case):
        super().__init__(root)
        self.case = case
        self.files = GoalFileRpc(self.home)
        self.actions = []

    async def rpc(self, ws, method, params):
        if method in FS:
            self.actions.append((method, params))
            return self.files.respond(method, params)
        if self.case == "unbound" and method == "thread/goal/get" and not self.files.files:
            # A valid synthetic file without a matching RC receipt. Its
            # presence alone grants no read permission.
            unbound = await write_goal_file(self.files, str(uuid4()), LONG, before_send=lambda: None)
            self.goal = {"threadId": ACTIVE, "objective": unbound, "status": "active", "updatedAt": 100}
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        if backend == "rust" and not self.require_goals:
            self.verify_scope(backend)
            assert not self.files.files and not self.actions
            return
        if self.case == "unbound":
            self.verify_scope(backend, [update(status="paused"), update()])
            assert (
                self.goal is None and not self.actions and list(self.files.files.values()) == [LONG.encode()]
            )
            return
        assert len(self.calls("thread/goal/set")) == 6
        first, second, _, _, third, _ = self.calls("thread/goal/set")
        attached = [first["objective"], second["objective"], third["objective"]]
        keys = [parse_reference(self.files, reference) for reference in attached]
        assert all(keys) and len(set(keys)) == 3
        self.verify_scope(
            backend,
            [
                update(status="paused", objective=attached[0]),
                update(objective=attached[1]),
                update(objective=INLINE),
                update(status="active"),
                update(objective=attached[2]),
                update(objective=FINAL),
            ],
            FS,
        )
        paths = list(self.files.files)
        assert [self.files.path(p).parent.name for p in paths] == keys
        assert list(self.files.files.values()) == [v.encode() for v in (LONG, MAXIMUM, REPLACE)]
        assert [p["path"] for p in self.calls("fs/writeFile")] == paths
        assert len(self.calls("fs/createUniqueDirectory")) == 3
        assert len(self.calls("thread/queue/list")) >= 4
        for p in paths:
            assert self.calls("fs/readFile").count({"path": p}) >= 3
        assert self.goal["objective"] == FINAL and self.goal["status"] == "active"


if __name__ == "__main__":
    run_cases(Attached, "goal_attachment_pair.mjs", __doc__, ("file", "unbound"))
