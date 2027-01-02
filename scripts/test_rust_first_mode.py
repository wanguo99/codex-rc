"""P4-05. A new thread with verified settings can select Plan once."""

from test_collaboration import settings
from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import main, Catalog
from test_rust_intent import conflict

SET = "thread/settings/update"


class New(Catalog):
    async def rpc(self, ws, method, p):
        if method == "thread/goal/get":
            return dict(goal=None)
        if method == SET:
            value = settings("plan", model="fixture", effort="low")
            check(
                p == dict(threadId=self.new, collaborationMode=value["collaborationMode"]), "extra settings"
            )
            await self.emit("thread/settings/updated", threadId=self.new, threadSettings=value)
            return {}
        result = await super().rpc(ws, method, p)
        if method == "thread/start":
            result.update(model="fixture", reasoningEffort="low")
            self.new = result["thread"]["id"]
        return result


async def verify(t, peer, other):
    h, c = t.host, t.client
    receipt = success(await t.create(t.body(cwd=h.cwd)))
    tid = receipt["threadId"]
    root = t.base + "/threads/" + tid
    url = root + "/settings"

    async def read(a):
        return success(await a.get(root + "/collaboration", params=dict(epoch=t.epoch)))

    initial = await read(c)
    check(initial["mode"] is None and initial["revision"] and initial["supported"], "first revision")
    b = t.body(collaborationMode="plan", expectedModeRevision=initial["revision"])
    r = success(await c.patch(url, json=b))
    check(r["state"] == "confirmed" and success(await peer.patch(url, json=b)) == r, "first switch")
    conflict(await peer.patch(url, json=dict(b, collaborationMode="default")))
    changed = await read(peer)
    check(
        changed == await read(c) and changed["mode"] == "plan" and changed["revision"] != initial["revision"],
        "first sync",
    )
    check(len(h.calls(SET)) == 1 and not h.calls("turn/start"), "implicit turn")


if __name__ == "__main__":
    main(New, verify)
