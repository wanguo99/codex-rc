"""P4-05. Idle-only replacement on a verified synthetic target."""

import json
from test_goal_files import GoalFileRpc
from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import HOME, main
from test_rust_goal_files import Files, SET, TEXT, WRITE
from test_rust_history_pages import TURNS, turn
from test_rust_intent import conflict, hidden

QUEUE = "thread/queue/list"


class Idle(Files):
    queue = {"data": []}
    tail = []
    plan = False
    changed = False
    mismatch = False

    async def rpc(self, ws, method, p):
        tid = self.threads[0]
        if method == QUEUE:
            check(p == dict(threadId=tid, limit=1), "queue scope")
            return self.queue
        if method == TURNS:
            return dict(data=self.tail)
        result = await super().rpc(ws, method, p)
        if method == "thread/resume":
            result.pop("collaborationMode", None)
        if method == "thread/read" and self.plan:
            result["thread"]["collaborationMode"] = dict(mode="plan")
        if method == "thread/goal/get" and self.changed:
            self.changed = False
            await ws.send(json.dumps(dict(method="thread/queue/changed", params=dict(threadId=tid))))
        if method == SET:
            goal = dict(self.goal, objective="other") if self.mismatch else self.goal
            await ws.send(
                json.dumps(dict(method="thread/goal/updated", params=dict(threadId=tid, goal=goal)))
            )
        return result


async def verify(t, peer, other):
    h, c, tid = t.host, t.client, t.host.threads[0]
    h.fs = GoalFileRpc(HOME)
    h.goal = dict(
        threadId=tid,
        createdAt=1,
        updatedAt=2,
        objective="initial",
        status="active",
        tokensUsed=0,
        timeUsedSeconds=0,
    )
    root = t.thread(0)
    url = root + "/goal"
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")

    async def read():
        return success(await peer.get(root + "/details?section=goal"))["goal"]["goal"]

    def edit(g, text="replace"):
        extra = dict(useAttachment=True) if len(text) > 4000 else {}
        return t.body(
            change="edit",
            objective=text,
            replaceIfIdle=True,
            expectedRevision=g["revision"],
            expectedUpdatedAt=g["updatedAt"],
            **extra,
        )

    async def submit(b, expected):
        r = success(await c.patch(url, json=b))
        check(r["state"] == expected and r["action"] == "goal", (expected, r["state"]))
        check(not r.get("goalStart") and HOME not in str(r), "unsafe receipt")
        check(success(await peer.patch(url, json=b)) == r, "replay")
        check(success(await c.get(t.record(b))) == r, "journal")

    g = await read()
    b = edit(g)
    hidden(await other.patch(url, json=b))
    for bad in [dict(replaceIfIdle=x) for x in (False, None, 1, "true")] + [
        dict(expectedRevision=None),
        dict(expectedUpdatedAt=None),
    ]:
        check((await c.patch(url, json=b | bad)).status_code == 422, "invalid intent")
    for h.queue in (dict(data=[dict(id="q")]), dict(data=[], nextCursor="more"), {}):
        await submit(edit(g), "rejected")
    h.queue = dict(data=[])
    h.tail = [dict(turn("busy"), status="inProgress")]
    await submit(edit(g), "rejected")
    h.tail = []
    h.plan = True
    await submit(edit(g), "rejected")
    h.plan = False
    h.changed = True
    await submit(edit(g), "rejected")
    check(not h.calls(SET), "changed idle boundary")
    await submit(b, "confirmed")
    check(h.calls(SET) == [dict(threadId=tid, origin="user", objective="replace")], "single edit")
    conflict(await c.patch(url, json={k: v for k, v in b.items() if k != "replaceIfIdle"}))
    g = await read()
    async with h.hold(WRITE, [c.patch(url, json=edit(g, TEXT))]) as jobs:
        h.tail = [turn("intervening")]
    check(success(jobs[0].result())["state"] == "rejected", "tail changed during upload")
    check(len(h.calls(SET)) == 1, "stale attachment applied")
    h.tail = []
    before = len(h.calls(QUEUE))
    await submit(edit(g, TEXT), "confirmed")
    check(len(h.calls(QUEUE)) == before + 2, "queue recheck")
    g = await read()
    check(g["objective"] == TEXT and g["attachment"] == "file", "verified attachment")
    h.mismatch = True
    await submit(edit(g, "last"), "unknown")
    check(len(h.calls(SET)) == 3 and len(h.calls(WRITE)) == 2, "write replay")
    check(
        not any(
            h.calls(m) for m in ("turn/start", "turn/steer", "thread/settings/update", "thread/goal/clear")
        ),
        "implicit mutation",
    )


if __name__ == "__main__":
    main(Idle, verify)
