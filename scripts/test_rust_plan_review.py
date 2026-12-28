"""P4-04. Reconcile uncertain plan settings without replaying writes."""

from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import HOME, PRIVATE, layer, main
from test_rust_intent import hidden
from test_rust_plan_tool import Tool, W


class Review(Tool):
    async def rpc(self, ws, method, p):
        result = await super().rpc(ws, method, p)
        if method == "config/read":
            check(ws is self.reader, "configuration read on primary")
        if method != W:
            return result
        if len(self.calls(W)) == 1:
            return dict(result, version="sha256:" + "f" * 64)
        self.config = [layer("project", True), *self.config]
        return dict(result, status="okOverridden")


async def exercise(t, peer, outsider):
    c, h = t.client, t.host
    owner = h.account
    url = t.base + "/plan-tool"
    history = t.base + "/operation-history"

    async def read(client=c):
        d = success(await client.get(url, params=dict(epoch=t.epoch)))
        check(HOME not in str(d) and PRIVATE not in str(d), "configuration leak")
        return d

    def body(d, value):
        return t.body(expectedRevision=d["revision"], confirmed=True, enabled=value)

    first = await read()
    request = body(first, True)
    record = t.record(request)
    review = record + "/review"
    receipt = success(await c.patch(url, json=request))
    check(receipt["state"] == "unknown", "mismatched readback")
    check(success(await peer.patch(url, json=request)) == receipt, "duplicate replay")
    pending = await read()
    check(pending["enabled"] and pending["pendingOperationId"] == request["operationId"], "pending")
    rows = success(await peer.get(history, params=dict(state="unknown")))
    check(rows["items"] == [receipt], "unknown history")
    hidden(await outsider.get(record))
    hidden(await outsider.post(review))
    await t.switch("different-fixture-account")
    hidden(await c.get(record))
    hidden(await peer.post(review))
    hidden(await c.patch(url, json=request))
    check(not success(await c.get(history))["items"], "foreign history")
    check((await read())["pendingOperationId"] is None, "foreign pending")
    stale = success(await c.patch(url, json=body(pending, False)))
    check(stale["state"] == "rejected", "old account revision")
    await t.switch(owner)
    reopened = await read()
    check(reopened["pendingOperationId"] == request["operationId"], "lost pending")
    check(success(await peer.get(record)) == receipt, "lost receipt")
    blocked = await c.patch(url, json=body(reopened, False))
    check(blocked.status_code == 409 and len(h.calls(W)) == 1, "unreviewed write allowed")
    reviewed = success(await peer.post(review))
    check(reviewed["reviewed"] and reviewed["state"] == "unknown", "manual review")
    check(success(await c.post(review)) == reviewed, "repeated review")
    fresh = await read()
    check(fresh["pendingOperationId"] is None and fresh["enabled"] and len(h.calls(W)) == 1, "review")
    close = body(fresh, False)
    saved = success(await c.patch(url, json=close))
    check(saved["state"] == "confirmed", "overridden setting not saved")
    check(success(await peer.patch(url, json=close)) == saved, "saved replay")
    after = await read(peer)
    check(after["enabled"] is False and after["effective"] is True, "effective setting")
    check(after["reason"] == "overridden" and not after["writable"], "override scope")
    check(after["revision"] is None and len(h.calls(W)) == 2, "extra write")
    check(not h.calls("turn/start") and not h.calls("thread/resume"), "implicit task")


if __name__ == "__main__":
    main(Review, exercise)
