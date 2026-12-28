"""Manual review of a single uncertain synthetic account-setting write."""

from plan_settings_pair import Config
from task_fixture_pair import run_cases


class Unknown(Config):
    def __init__(self, root, case):
        super().__init__(root)

    async def rpc(self, ws, method, params):
        if method == "config/read":
            # A peer can clear or change this setting while the user reviews
            # the original receipt. All snapshots live only in this fixture.
            values = {3: None, 4: False, 5: True}
            index = len(self.calls(method))
            if index in values:
                self.enabled = values[index]
                self.version += 1
        result = await super().rpc(ws, method, params)
        if method == "config/value/write":
            # The setting reached the synthetic target but the native reply
            # cannot establish a successful write.
            return {"status": "unverified"}
        return result

    def verify(self, backend):
        self.verify_config(backend, [(0, True)])
        if backend == "python":
            assert len(self.readers) == 7 and len(self.writers) == 1
            assert self.version == 4 and self.enabled is True


if __name__ == "__main__":
    run_cases(Unknown, "plan_unknown_pair.mjs", __doc__, ("workspace", "connection"))
