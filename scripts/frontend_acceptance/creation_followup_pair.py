"""Independent naming and model requests following an authorized synthetic blank creation."""

import json

from websockets.exceptions import ConnectionClosed

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class FollowupTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.created = []
        self.names = {}
        self.settings = {}
        self.running = False
        self.denied = []

    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.created:
            row["name"] = self.names.get(thread, "Blank " + str(1 + self.created.index(thread)))
            if thread in self.settings:
                row["model"] = self.settings[thread]
        return row

    async def handle(self, ws):
        # Native errors must be individual JSON-RPC replies, never HTTP mocks.
        self.clients.add(ws)
        try:
            async for raw in ws:
                msg = json.loads(raw)
                self.frames.append(msg)
                if "id" not in msg:
                    continue
                method = msg.get("method")
                params = msg.get("params", {})
                answer = {"id": msg["id"]}
                # Deny the third thread's account-specific lookup *before*
                # dispatch. A name/set error after dispatch would be unknown.
                refuse_lookup = (
                    method == "thread/list"
                    and len(self.created) == 3
                    and params.get("includedThreadIds") == self.created[-1:]
                    and not params.get("useStateDbOnly")
                )
                if refuse_lookup:
                    self.denied.append(self.created[-1])
                if refuse_lookup or (
                    method == "thread/settings/update" and params.get("model") == "unavailable-choice"
                ):
                    answer["error"] = {"code": -32602, "message": "Unavailable synthetic choice"}
                else:
                    answer["result"] = await self.rpc(ws, method, params)
                await ws.send(json.dumps(answer))
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)

    async def rpc(self, ws, method, params):
        if method == "model/list":
            return {
                "data": [
                    {
                        "model": "current-choice",
                        "displayName": "Current synthetic choice",
                        "supportedReasoningEfforts": [
                            {"reasoningEffort": "medium", "description": "Standard"}
                        ],
                    },
                    {"model": "unavailable-choice", "displayName": "Removed synthetic choice"},
                ]
            }
        if method == "thread/start":
            result = await super().rpc(ws, method, params)
            tid = result["thread"]["id"]
            self.created.append(tid)
            return {"thread": self.meta(tid)}
        if method == "thread/name/set":
            self.names[params["threadId"]] = params["name"]
            return {}
        if method == "thread/settings/update":
            self.settings[params["threadId"]] = params["model"]
            return {}
        if method == "thread/items/list" and params.get("threadId") != ACTIVE:
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        current = mode == "python" or require_current
        assert self.auth and set(self.paths) == {self.expected_path}
        assert len(set(self.created)) == len(self.created) == (4 if current else 1)
        assert self.loaded == {ACTIVE, *self.created} and self.saved == {ACTIVE, SAVED, *self.created}
        assert all(q["threadId"] in self.loaded for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        assert self.calls("thread/start") == [{"cwd": "/workspace"}] * len(self.created)
        assert self.calls("fs/getMetadata") == [{"path": "/workspace"}] * len(self.created)
        assert not self.unexpected and not {j.get("method") for j in self.frames} - {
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
            "fs/getMetadata",
            "thread/start",
            "thread/name/set",
            "thread/settings/update",
        }
        if current:
            first, second, third, last = self.created
            assert self.calls("thread/name/set") == [
                {"threadId": first, "name": "Accepted title"},
                {"threadId": last, "name": "Delayed title"},
            ]
            assert set(self.denied) == {third}
            assert self.names == {first: "Accepted title", last: "Delayed title"}
            assert self.calls("thread/settings/update") == [
                {"threadId": first, "model": "current-choice", "effort": "medium"},
                {"threadId": second, "model": "unavailable-choice"},
            ]
            assert self.settings == {first: "current-choice"}
        else:
            assert not self.calls("thread/name/set") and not self.calls("thread/settings/update")


if __name__ == "__main__":
    run_single(FollowupTarget, "creation_followup_pair.mjs", __doc__)
