"""P4-08. Single native unsubscribe on isolated accounts with a second subscriber."""

import json
from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import HOME, PRIVATE, layer, main
from test_rust_release_check import Review, UNSUB, FILE
from test_rust_intent import hidden, conflict


class Release(Review):
    reply = "unsubscribed"

    async def rpc(self, ws, method, p):
        if method == UNSUB:
            check(ws is not self.reader and p == dict(threadId=self.threads[0]), "primary thread only")
            return dict(status=self.reply)
        return await super().rpc(ws, method, p)


async def verify(t, peer, other):
    c, h = t.client, t.host
    path = t.thread(0) + "/plan-release"
    for i in (0, 1):
        check(success(await t.resume(i, t.body()))["state"] == "confirmed", "resume")

    async def view():
        return success(await c.get(path, params=dict(epoch=t.epoch)))

    v = await view()
    check(v["state"] == "ready" and v["revision"], "preflight")

    def body():
        return t.body(confirmed=True, expectedRevision=v["revision"])

    b = body()
    hidden(await other.post(path, json=b))
    for bad in (dict(confirmed=1), dict(confirmed=False), dict(force=True), dict(threadId=h.threads[1])):
        check((await c.post(path, json=b | bad)).status_code == 422, "strict")
    check((await c.post(path, params=dict(epoch=t.epoch), json=b)).status_code == 422, "query")
    check(success(await peer.post(path, json=body()))["state"] == "rejected", "wrong device")

    if h.reply == "unsubscribed":

        async def rejected():
            check(success(await c.post(path, json=body()))["state"] == "rejected", "stale preflight")

        h.goal = dict(threadId=h.threads[0], status="active", objective="another goal", updatedAt=2)
        await rejected()
        h.goal = None
        h.config = [layer("user", False, file=FILE)]
        await rejected()
        h.config = [layer("user", True, file=FILE)]
        h.flags = ["waitingOnApproval"]
        await rejected()
        h.flags = []
        h.queued = True
        await rejected()
        h.queued = False
        async with h.hold("config/read", [c.post(path, json=body())]) as jobs:
            await h.emit("thread/goal/cleared", threadId=h.threads[0])
        check(success(jobs[0].result())["state"] == "rejected", "intervening goal")
        v = await view()
        b = body()
    check(not h.calls(UNSUB), "early unsubscribe")
    async with h.hold(UNSUB, [c.post(path, json=b)]) as jobs:
        check(success(await c.post(path, json=b))["state"] == "submitting", "inflight")
        check((await c.post(path, json=body())).status_code == 409, "concurrent")
        check(
            (await peer.patch(t.base + "/plan-tool", json=body() | dict(enabled=False))).status_code == 409,
            "mutual exclusion",
        )
        if isinstance(h.reply, int):
            ws, raw = h.held.pop()
            await ws.send(
                json.dumps(dict(id=json.loads(raw)["id"], error=dict(code=h.reply, message=PRIVATE)))
            )
    r = success(jobs[0].result())
    refused = h.reply in (-32601, -32602)
    ok = h.reply in ("unsubscribed", "notSubscribed", "notLoaded")
    state = "confirmed" if ok else "rejected" if refused else "unknown"
    check(
        (r["action"], r["state"], r["threadId"]) == ("plan_release", state, h.threads[0]),
        ("receipt", h.reply, r["state"]),
    )
    check(success(await peer.post(path, json=b)) == r == success(await c.get(t.record(b))), "replay")
    conflict(await c.post(path, json=dict(b, expectedRevision="0" * 64)))
    d = await view()
    check(d["state"] == ("ready" if refused else "waiting"), "monitor")
    check(d["pendingOperationId"] == (b["operationId"] if state == "unknown" else None), "pending")
    check(PRIVATE not in str([d, r]) and HOME not in str([d, r]), "sanitized")
    if state == "unknown":
        check((await c.post(path, json=body())).status_code == 409, "unreviewed")
        check(success(await c.post(t.record(b) + "/review"))["reviewed"], "review")
        after = await view()
        check(after["state"] == "waiting" and not after["pendingOperationId"], "review did not unload")
    if ok:
        check(success(await t.resume(0, t.body()))["state"] == "rejected", "waiting resume")
    control = success(await peer.get(t.thread(0) + "/control"))
    check(
        control["thread"]["attached"] == refused and control["thread"]["planReleasePending"] != refused,
        "control",
    )
    check(success(await peer.get(t.thread(1) + "/control"))["thread"]["attached"], "other thread")
    check(len(h.calls(UNSUB)) == 1 and len(h.calls("thread/resume")) == 2, "exactly once")
    check(
        not any(
            h.calls(x) for x in ("turn/start", "turn/interrupt", "config/value/write", "thread/goal/set")
        ),
        "unexpected writes",
    )


if __name__ == "__main__":
    for Release.reply in ("unsubscribed", -32601, "invalid", "notSubscribed", "notLoaded", -32602, -32000):
        print("case", Release.reply, flush=True)
        main(Release, verify)
