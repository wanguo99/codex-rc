"""Current-account common directories, initial models and cancellation using one isolated SSH target."""

from uuid import uuid4

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class CommonTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.continuation, self.last = str(uuid4()), str(uuid4())
        self.folder_ids = [str(uuid4()) for _ in range(5)]
        self.pages = []

    async def rpc(self, ws, method, params):
        if method == "model/list":
            return {
                "data": [
                    {"model": "", "displayName": "No selection"},
                    {"model": "valid-choice", "displayName": "Fixture choice"},
                    {"model": "concealed", "hidden": True},
                ]
            }
        if (
            method == "thread/list"
            and params.get("limit") == 100
            and "includedThreadIds" not in params
            and params.get("useStateDbOnly")
        ):
            token = params.get("cursor")
            self.pages.append(token)
            # The first page is not in path order and contains a duplicate.
            # The next one repeats an earlier path. The third returns a
            # previously observed native cursor, not the current cursor.
            paths, next_token = {
                None: (["/workspace/example", "/workspace", "/workspace/example"], self.continuation),
                self.continuation: (["/workspace", "/workspace/next"], self.last),
                self.last: (["/workspace/final"], self.continuation),
            }[token]
            return {
                "data": [dict(self.meta(self.folder_ids[n]), cwd=path) for n, path in enumerate(paths)],
                "nextCursor": next_token,
            }
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        current = mode == "python" or require_current
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(
            p["currentAccountOnly"] and not p["archived"] and p["limit"] <= 100
            for p in self.calls("thread/list")
        )
        assert self.pages.count(self.continuation) == 2 and self.pages.count(self.last) == 1
        assert self.pages.count(None) >= 6
        assert self.calls("model/list") == ([{"includeHidden": False, "limit": 100}] if current else [])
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
    run_single(CommonTarget, "common_paths_pair.mjs", __doc__)
