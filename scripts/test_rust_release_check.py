"""P4-05. Preflight reads only, scoped to the verified client and thread."""

from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import HOME, PRIVATE, layer, main
from test_rust_intent import hidden
from test_rust_task_progress import Progress

QUEUE = "thread/queue/list"
FILE = HOME + "/config.toml"
UNSUB = "thread/unsubscribe"


class Review(Progress):
    saved_path = HOME + "/private"
    flags = []
    status = "idle"
    queued = False
    config = [layer("user", True, file=FILE)]

    async def rpc(self, ws, method, p):
        if method == QUEUE:
            check(ws is self.reader and p == dict(threadId=self.threads[0], limit=1), "queue scope")
            return dict(data=[dict(id="a")] if self.queued else [])
        result = await super().rpc(ws, method, p)
        if method == "thread/read":
            result["thread"].update(
                path=self.saved_path, status=dict(type=self.status, activeFlags=self.flags)
            )
        return result


async def verify(t, peer, other):
    c, h = t.client, t.host
    tid = h.threads[0]
    url = t.thread(0) + "/plan-release"
    params = dict(epoch=t.epoch)

    async def view(state="ready", client=c):
        r = await client.get(url, params=params)
        d = success(r)
        check(
            d["state"] == state and d["threadId"] == tid and d["targetId"] == t.id and d["epoch"] == t.epoch,
            ("preflight", state, d["state"]),
        )
        check("x-rc-stub" not in r.headers and HOME not in r.text and PRIVATE not in r.text, "private state")
        check(not d.get("pendingOperationId") and bool(d["revision"]) == (state == "ready"), "revision scope")
        return d

    hidden(await other.get(url, params=params))
    for q in [{}, params | dict(force=1)]:
        check((await c.get(url, params=q)).status_code == 422, "query")
    check((await c.get(url, params=dict(epoch="old"))).status_code == 409, "epoch")
    check(not h.calls(QUEUE), "foreign queue check")
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")
    d = await view()
    check(
        d["enabled"] and d == await view() and (await view(client=peer))["revision"] != d["revision"],
        "device binding",
    )
    h.saved_path = None
    await view("unsaved")
    h.saved_path = HOME + "/different"
    h.status = "active"
    await view("busy")
    h.flags = ["waitingOnApproval"]
    await view("pending")
    h.flags = []
    h.status = "idle"
    h.goal = dict(threadId=tid, status="active", objective="goal", updatedAt=5, createdAt=1)
    await view("goal")
    h.goal["status"] = "paused"
    h.queued = True
    await view("pending")
    h.queued = False
    h.config = [layer("user", None, file=FILE)]
    await view("unavailable")
    h.config = [layer("user", False, file=FILE)]
    changed = await view()
    check(not changed["enabled"] and changed["revision"] != d["revision"], "changed scope")
    async with h.hold(QUEUE, [c.get(url, params=params)]) as jobs:
        h.pause = None
        await h.emit("thread/goal/cleared", threadId=tid)
    check(jobs[0].result().status_code == 409, "stale inspection")
    check(
        not any(h.calls(m) for m in (UNSUB, "thread/goal/set", "config/value/write", "turn/start")),
        "unexpected write",
    )


if __name__ == "__main__":
    main(Review, verify)
