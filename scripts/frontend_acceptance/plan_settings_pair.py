"""H071/H072 operate on a single in-memory config flag on a synthetic account.

Run with PYTHONPATH=backend:scripts:tests for the existing config fixtures.
"""

from codex_rc.plan_tool import CONFIG_READ_PARAMS
from task_fixture_pair import TaskTarget, run_cases
from test_plan_tool import config_read, config_write


class Config(TaskTarget):
    require_config = False
    version = 0
    enabled = False
    main = None

    def __init__(self, root):
        super().__init__(root)
        self.readers = []
        self.writers = []

    @staticmethod
    def tag(index):
        return "sha256:" + ("abcdef0123456789"[index] * 64)

    def snapshot(self):
        return config_read(self.enabled, self.tag(self.version), self.home)

    async def rpc(self, ws, method, params):
        if method == "initialize" and params.get("capabilities", {}).get("requiredHumanApproval"):
            self.main = ws
        if method == "config/read":
            self.readers.append(ws)
            return self.snapshot()
        if method == "config/value/write":
            self.writers.append(ws)
            self.enabled = params["value"]
            self.version += 1
            return config_write(self.tag(self.version), self.home)
        return await super().rpc(ws, method, params)

    def verify_config(self, backend, expected=(), extra=()):
        operations = [
            (
                "config/value/write",
                {
                    "keyPath": "tools.update_plan.enabled",
                    "value": enabled,
                    "mergeStrategy": "replace",
                    "expectedVersion": self.tag(revision),
                },
            )
            for revision, enabled in expected
        ]
        self.verify_scope(
            backend, operations + list(extra), {"config/read"}, require_config=self.require_config
        )
        if backend == "rust" and not self.require_config:
            assert not self.readers and not self.writers and not self.calls("config/read")
            return
        assert self.main is not None and self.readers and all(ws is not self.main for ws in self.readers)
        assert all(ws is self.main for ws in self.writers)
        assert self.calls("config/read") == [CONFIG_READ_PARAMS] * len(self.readers)


class SettingChanges(Config):
    def __init__(self, root, case):
        super().__init__(root)

    async def rpc(self, ws, method, params):
        if method == "config/read":
            count = len(self.calls(method))
            if count == 3:
                # Native file version advanced after the user had opened the dialog.
                self.version = 1
            if count == 13:
                # A peer disabled the flag after the third confirmed write.
                self.enabled = False
                self.version += 1
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_config(backend, [(1, True), (2, False), (3, True), (5, True)])
        if backend == "python" or self.require_config:
            assert self.version == 6 and self.enabled is True and len(self.readers) in (16, 18)
            assert len(self.writers) == 4


if __name__ == "__main__":
    run_cases(SettingChanges, "plan_settings_pair.mjs", __doc__, ("workspace", "connection"))
