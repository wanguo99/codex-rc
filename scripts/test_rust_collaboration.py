"""P4-04. Require a matching native settings notice on the original attachment."""

from test_collaboration import settings
from rust_diff import check
from rust_fixture import eventually, success
from test_rust_capabilities import main
from test_rust_task_progress import Progress
from test_rust_intent import hidden

SET = "thread/settings/update"
GET = "thread/goal/get"


class Modes(Progress):
    silent = False

    async def rpc(self, ws, method, p):
        if method == SET:
            value = settings(p["collaborationMode"]["mode"], model="fixture", effort="low")
            check(
                p == dict(threadId=self.threads[0], collaborationMode=value["collaborationMode"]),
                "unexpected settings",
            )
            if not self.silent:
                await self.emit("thread/settings/updated", threadId=self.threads[0], threadSettings=value)
            return {}
        return await super().rpc(ws, method, p)


async def exercise(t, peer, other):
    h, c = t.host, t.client
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")
    root = t.thread(0)
    url = root + "/settings"

    async def mode(name):
        async def read(a):
            return success(await a.get(root + "/collaboration", params=dict(epoch=t.epoch)))

        a = await read(c)
        check(a == await read(peer) and a["mode"] == name and a["revision"], "mode scope")
        return a["revision"]

    def body(name, revision):
        return t.body(collaborationMode=name, expectedModeRevision=revision)

    async def submit(b, state):
        receipt = success(await c.patch(url, json=b))
        check(receipt["state"] == state, ("settings", receipt["state"], state))
        check(success(await peer.patch(url, json=b)) == receipt, "replay")

    first = await mode("default")
    b = body("plan", first)
    hidden(await other.patch(url, json=b))
    for invalid in (
        dict(model="x"),
        dict(expectedModeRevision="bad"),
        dict(expectedProposalRevision="0" * 64),
        dict(permissions="one"),
    ):
        check((await c.patch(url, json=dict(b, **invalid))).status_code == 422, "mixed mode")
    h.goal = dict(threadId=h.threads[0], objective="active", status="active", updatedAt=5, createdAt=1)
    await submit(body("plan", first), "rejected")
    h.goal = None
    check(not h.calls(SET), "active goal")
    await submit(b, "confirmed")
    plan = await mode("plan")
    await submit(body("default", first), "rejected")
    await submit(body("default", plan), "confirmed")
    fresh = await mode("default")
    check(fresh != first and len(h.calls(SET)) == 2, "stale revision")

    async def notice(name):
        await h.emit(
            "thread/settings/updated",
            threadId=h.threads[0],
            threadSettings=settings(name, model="fixture", effort="low"),
        )

    h.silent = True
    after = body("plan", fresh)
    async with h.hold(SET, [c.patch(url, json=after)]) as jobs:
        ws, ack = h.held.pop()
        await ws.send(ack)
        pending = success(await peer.get(t.record(after)))
        check(pending["state"] == "submitting", "ack alone confirmed mode")
        await notice("plan")
    receipt = success(jobs[0].result())
    check(receipt["state"] == "confirmed", "notice after reply")
    check(success(await peer.patch(url, json=after)) == receipt, "late replay")
    plan = await mode("plan")
    raced = body("default", plan)
    async with h.hold(SET, [c.patch(url, json=raced)]) as jobs:
        await notice("plan")
        await notice("default")
    receipt = success(jobs[0].result())
    check(receipt["state"] == "unknown", "intervening notice")
    check(success(await peer.patch(url, json=raced)) == receipt, "race replay")
    fresh = await mode("default")
    check(fresh != plan and len(h.calls(SET)) == 4, "latest mode projection")
    check(success(await peer.post(t.record(raced) + "/review"))["reviewed"], "review")
    h.silent = False
    late = body("plan", fresh)
    async with h.hold(GET, [peer.patch(url, json=late)]) as jobs:
        h.pause = None
        success(await peer.post("auth/logout"))
    check(
        jobs[0].result().status_code == 403 and success(await c.get(t.record(late)))["state"] == "rejected",
        "revocation",
    )
    check(len(h.calls(SET)) == 4, "late write")
    h.silent = True
    missing = body("plan", fresh)
    r = success(await c.patch(url, json=missing))
    check(r["state"] == "unknown" and success(await c.patch(url, json=missing)) == r, "missing event")
    latest = success(await c.get(root + "/collaboration", params=dict(epoch=t.epoch)))
    check(not latest["revision"] and not latest["supported"], "missing event retained revision")
    check(len(h.calls(SET)) == 5 and not h.calls("turn/start"), "implicit task")
    check(success(await c.post(t.record(missing) + "/review"))["reviewed"], "review missing")
    await notice("plan")

    async def read():
        return success(await c.get(root + "/collaboration", params=dict(epoch=t.epoch)))

    async def ready():
        v = await read()
        return v["revision"] if v["mode"] == "plan" else None

    interrupted = body("default", await eventually(ready))
    async with h.hold(SET, [c.patch(url, json=interrupted)]) as jobs:
        await h.emit("thread/goal/cleared", threadId=h.threads[0])
    result = success(jobs[0].result())
    current = await read()
    check(
        result["state"] == "unknown"
        and current["mode"] == "plan"
        and not current["revision"]
        and not current["supported"],
        "interrupted switch",
    )
    check(success(await c.patch(url, json=interrupted)) == result and len(h.calls(SET)) == 6, "no retry")


if __name__ == "__main__":
    main(Modes, exercise)
