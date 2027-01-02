"""P4-03. Two-device, single-key writes and named permissions against a synthetic SSH peer."""

import json
from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import Catalog, HOME, layer, main, PRIVATE
from test_rust_intent import conflict, hidden

W = "config/value/write"
FILE = HOME + "/config.toml"
SET = "thread/settings/update"


class Tool(Catalog):
    config = [layer("user", False, file=FILE)]
    overflow = False
    running = False

    def meta(self, thread):
        row = super().meta(thread)
        if self.running and thread in self.loaded:
            row["status"] = dict(type="active", activeFlags=[])
        return row

    async def rpc(self, ws, method, p):
        if method == "permissionProfile/list" and self.overflow:
            return dict(data=[], nextCursor=str(int(p.get("cursor", 0)) + 1))
        if method == "thread/turns/list" and self.running:
            return dict(data=[dict(id="active", status="inProgress", itemsView="notLoaded", items=[])])
        if method == "thread/items/list" and self.running:
            return dict(data=[])
        if method != W:
            return await super().rpc(ws, method, p)
        n = len(self.calls(W))
        check(ws is not self.reader, "configuration write used history channel")
        check(
            p
            == dict(
                keyPath="tools.update_plan.enabled",
                value=n != 2,
                mergeStrategy="replace",
                expectedVersion=self.config[0]["version"],
            ),
            "unscoped write",
        )
        if n >= 3:
            return {}
        version = "sha256:" + str(n) * 64
        self.config = [dict(layer("user", p["value"], file=FILE), version=version)]
        return dict(status="ok", filePath=FILE, version=version)


async def permissions(t, peer, outsider):
    c, h = t.client, t.host
    h.running = True
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")
    path = t.thread(0) + "/settings"
    profiles = t.thread(0) + "/permission-profiles"
    before = len(h.calls("permissionProfile/list"))
    h.overflow = True
    check((await peer.get(profiles)).status_code == 409, "profile page cap")
    check(len(h.calls("permissionProfile/list")) == before + 5, "unexpected profile budget")
    h.overflow = False
    async with h.hold("permissionProfile/list", [c.get(profiles)]) as requests:
        ws, raw = h.held.pop()
        await ws.send(json.dumps(dict(id=json.loads(raw)["id"], error=dict(code=-32601, message=PRIVATE))))
    check(
        requests[0].result().status_code == 409 and PRIVATE not in requests[0].result().text,
        "missing profile support",
    )
    body = t.body(permissions="one")
    hidden(await outsider.patch(path, json=body))
    for option in ("two", "absent"):
        check(
            success(await c.patch(path, json=t.body(permissions=option)))["state"] == "rejected",
            "forbidden profile",
        )
    check(not h.calls(SET), "unapproved profile")
    receipt = success(await c.patch(path, json=body))
    check(receipt["action"] == "permissions" and receipt["state"] == "confirmed", "profile write")
    check(success(await peer.patch(path, json=body)) == receipt, "profile retry")
    conflict(await c.patch(path, json=dict(body, permissions="two")))
    check(h.calls(SET) == [dict(threadId=h.threads[0], permissions="one")], "profile parameters")
    late = t.body(permissions="one")
    async with h.hold("permissionProfile/list", [peer.patch(path, json=late)]) as jobs:
        h.pause = None
        success(await peer.post("auth/logout"))
    check(jobs[0].result().status_code == 403, "device revoked")
    check(
        success(await c.get(t.record(late)))["state"] == "rejected" and len(h.calls(SET)) == 1, "late grant"
    )


async def exercise(t, peer, outsider):
    h, c, url = t.host, t.client, t.base + "/plan-tool"

    async def read():
        return success(await c.get(url, params=dict(epoch=t.epoch)))

    def body(d, on):
        return t.body(expectedRevision=d["revision"], confirmed=True, enabled=on)

    async def submit(client, b, state):
        r = success(await client.patch(url, json=b))
        check(
            r["state"] == state and r["action"] == "plan_tool" and not r["threadId"],
            ("receipt", r["state"], state),
        )
        check(success(await client.patch(url, json=b)) == r, "plan tool replay")
        check(success(await c.get(t.record(b))) == r, "receipt lookup")
        check(HOME not in str(r) and PRIVATE not in str(r), "private receipt")

    first = await read()
    request = body(first, True)
    hidden(await outsider.patch(url, json=request))
    count = len(h.calls("config/read"))
    for invalid in (
        dict(enabled=1),
        dict(confirmed=1),
        dict(confirmed=False),
        dict(expectedRevision="x" * 64),
        dict(cwd="/"),
    ):
        check((await c.patch(url, json=dict(request, **invalid))).status_code == 422, "fake confirmation")
    check((await c.patch(url + "?param=1", json=request)).status_code == 422, "query")
    check(len(h.calls("config/read")) == count and not h.calls(W), "invalid read")
    await submit(peer, body(first, True), "rejected")
    await submit(c, body(first, False), "confirmed")
    check(not h.calls(W), "unnecessary mutation")
    await submit(c, request, "confirmed")
    conflict(await peer.patch(url, json=dict(request, enabled=False)))
    await submit(c, body(first, False), "rejected")
    after = await read()
    check(after["enabled"] and after["revision"] != first["revision"], "new revision")
    await submit(c, body(after, False), "confirmed")
    await permissions(t, peer, outsider)
    last = await read()
    check(not last["enabled"], "off")
    stale = body(last, True)

    async def blocked_release():
        b = t.body(expectedRevision="0" * 64, confirmed=True)
        r = await c.post(t.thread(0) + "/plan-release", json=b)
        check(r.status_code == 409 and not h.calls("thread/unsubscribe"), "settings did not fence release")

    async with h.hold(W, [c.patch(url, json=stale)]) as jobs:
        await blocked_release()
        ws, raw = h.held.pop()
        err = dict(code=-32600, message=PRIVATE, data={"config_write_error_code": "configVersionConflict"})
        await ws.send(json.dumps(dict(id=json.loads(raw)["id"], error=err)))
    check(success(jobs[0].result())["state"] == "rejected", "version conflict")
    await submit(c, stale, "rejected")
    check(not (await read())["pendingOperationId"], "conflict left a claim")
    unknown = body(last, True)
    await submit(c, unknown, "unknown")
    check((await read())["pendingOperationId"] == unknown["operationId"], "pending")
    check((await c.patch(url, json=body(last, True))).status_code == 409, "new operation blocked")
    await blocked_release()
    check(len(h.calls(W)) == 4, "write count")
    check(
        not any(h.calls(m) for m in ("turn/start", "turn/interrupt", "turn/steer", "thread/unsubscribe")),
        "turn side effects",
    )


if __name__ == "__main__":
    main(Tool, exercise)
