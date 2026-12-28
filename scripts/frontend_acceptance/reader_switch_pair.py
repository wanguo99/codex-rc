"""Real workspace switches and history recovery against one read-only synthetic SSH peer."""

import json
from uuid import uuid4

from websockets.exceptions import ConnectionClosed

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

ARCHIVE = str(uuid4())


class SwitchTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False
        self.continuation = str(uuid4())
        self.head = 0
        self.older = 0

    def meta(self, thread):
        info = super().meta(thread)
        if thread == ARCHIVE:
            info["name"] = "alpha archived"
        return info

    def reject(self, method, params):
        # Exclude the timestamp-only probe: it has no cursor argument.
        if method != "thread/turns/list" or params.get("threadId") != SAVED or "cursor" not in params:
            return False
        if params["cursor"] is None:
            self.head += 1
            return self.head <= 2
        self.older += 1
        return self.older == 1

    async def handle(self, ws):
        self.clients.add(ws)
        try:
            async for raw in ws:
                frame = json.loads(raw)
                self.frames.append(frame)
                if "id" not in frame:
                    continue
                method = frame.get("method")
                params = frame.get("params", {})
                reply = {"id": frame["id"]}
                if self.reject(method, params):
                    reply["error"] = {"code": -32603, "message": "Synthetic history read unavailable"}
                else:
                    reply["result"] = await self.rpc(ws, method, params)
                await ws.send(json.dumps(reply))
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params["archived"]:
            wanted = params.get("includedThreadIds", [ARCHIVE])
            return {"data": [self.meta(ARCHIVE)] if ARCHIVE in wanted else []}
        tid = params.get("threadId")
        if tid in {SAVED, ARCHIVE}:
            if method == "thread/turns/list":
                if "cursor" not in params:
                    return {"data": []}
                old = bool(params["cursor"])
                key = "archived" if tid == ARCHIVE else "prior" if old else "selected"
                return {
                    "data": [{"id": key, "status": "completed", "itemsView": "notLoaded", "items": []}],
                    "nextCursor": self.continuation if key == "selected" else None,
                }
            if method == "thread/items/list":
                if not params.get("turnId"):
                    return {"data": []}
                turn = params["turnId"]
                text = "Marker " + turn
                if turn == "selected":
                    text += "\n\n" + "\n\n".join(f"Reading line {n}" for n in range(54))
                item = {"id": "item-" + turn, "type": "agentMessage", "text": text}
                return {"data": [{"turnId": turn, "item": item}]}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert self.head >= 3 and self.older == 2
        assert bool([q for q in self.calls("thread/list") if q.get("archived")]) == (mode == "python")
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert all(p.get("cursor") in {None, self.continuation} for p in self.calls("thread/turns/list"))
        assert not {frame.get("method") for frame in self.frames} - {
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
        }


if __name__ == "__main__":
    run_single(SwitchTarget, "reader_switch_pair.mjs", __doc__)
