"""P4-09. Polling cannot wake a held thread. Fresh activity can."""

from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import main
from test_rust_plan_release import Release, UNSUB


class Follow(Release):
    work = False
    child = False
    scenario = "early"

    def meta(self, thread):
        m = super().meta(thread)
        if self.work and thread == self.threads[0] and thread in self.loaded:
            m["status"] = dict(type="active", activeFlags=[])
        if self.child and thread == self.threads[0] and self.scenario == "child":
            m["canAcceptDirectInput"] = False
        if self.child and thread == self.threads[2]:
            m.update(
                parentThreadId=self.threads[0],
                source=dict(subAgent=dict(thread_spawn=dict(parent_thread_id=self.threads[0], depth=1))),
                status=dict(type="active", activeFlags=["waitingOnApproval"]),
                canAcceptDirectInput=False,
            )
        return m

    async def rpc(self, ws, method, p):
        if self.child and method == "thread/resume" and p["threadId"] == self.threads[2]:
            check(p == dict(threadId=self.threads[2], excludeTurns=True), "child replay")
            return dict(thread=self.meta(self.threads[2]))
        if self.work and p.get("threadId") == self.threads[0]:
            if method == "thread/turns/list":
                return dict(data=[dict(id="external", status="inProgress", itemsView="notLoaded", items=[])])
            if method == "thread/items/list":
                return dict(data=[])
        d = await super().rpc(ws, method, p)
        if method == "thread/read":
            d["thread"] = dict(self.meta(p["threadId"]), path=self.saved_path)
        return d


async def verify(t, peer, other):
    c, h, tid = t.client, t.host, t.host.threads[0]
    root = t.thread(0)
    path = root + "/plan-release"

    async def scan():
        d = success(await c.post(t.base + "/scan", timeout=28))
        check(d["epoch"] == t.epoch and not d["unreadable"], "scan health")
        return {r["id"]: r for r in success(await peer.get(t.base + "/active-threads"))["threads"]}

    def count():
        return sum(p["threadId"] == tid for p in h.calls("thread/resume"))

    for i in (0, 1):
        check(success(await t.resume(i, t.body()))["state"] == "confirmed", "attach")
    version = success(await c.get(root + "/control"))["inputVersion"]
    v = success(await c.get(path, params=dict(epoch=t.epoch)))
    b = t.body(confirmed=True, expectedRevision=v["revision"])
    receipt = success(await c.post(path, json=b))
    check(receipt["state"] == "confirmed", "unsubscribe")
    for _ in range(2):
        rows = await scan()
        r = rows[tid]
        check(
            r["planReleasePending"] and not r["attached"] and not r["canSend"] and "75 秒" in r["attachNote"],
            "waiting",
        )
        check(rows[h.threads[1]]["attached"] and count() == 1, "other chat")
    check(success(await c.get(t.base + "/pending"))["complete"], "quiet waiting")
    msg = t.body(text="fixture", expectedTurnId=None, inputVersion=version)
    check(success(await t.message(0, msg))["state"] == "rejected", "message blocked")
    check(success(await t.resume(0, t.body()))["state"] == "rejected", "resume blocked")
    if h.scenario == "manual":
        h.saved.remove(tid)
        for _ in range(2):
            check(tid not in await scan() and count() == 1, "catalog gap")
        h.saved.add(tid)
        check((await scan())[tid]["planReleasePending"] and count() == 1, "lost suppression")
        h.loaded.remove(tid)
        for _ in range(2):
            check(tid not in await scan() and count() == 1, "never wake history")
        view = success(await peer.get(root + "/control"))
        check(
            not view["thread"]["attached"]
            and view["thread"]["status"] == "notLoaded"
            and not view["thread"]["planReleasePending"],
            "manual entry",
        )
        body = t.body()
        result = success(await peer.post(root + "/resume", json=body))
        check(result["state"] == "confirmed" and success(await t.resume(0, body)) == result, "manual once")
    elif h.scenario == "early":
        h.work = True
    else:
        h.child = True
        h.loaded.add(h.threads[2])
    for _ in range(2):
        rows = await scan()
        r = rows[tid]
        check(r["attached"] and not r["planReleasePending"] and count() == 2, "restored once")
        if h.child:
            check(
                h.threads[2] not in rows
                and r["needsAttention"]
                and r["blockingAttention"]
                and r["pendingUncertain"],
                "child hint missing",
            )
            if h.scenario == "child":
                check(
                    h.threads[2] not in rows and not r["canSend"] and r["needsAttention"], "child attention"
                )
            else:
                # With direct input advertised, the reference's display flag
                # describes the transport. Exercise actual write admission.
                ctrl = success(await peer.get(root + "/control"))
                check(ctrl["inputVersion"], "missing input version")
                check(r["canSend"], "native capability hidden")
                sent = t.body(text="held", expectedTurnId=None, inputVersion=ctrl["inputVersion"])
                check(
                    success(await peer.post(root + "/messages", json=sent))["state"] == "rejected",
                    "child input",
                )
            ids = [p["threadId"] for p in h.calls("thread/resume")]
            check(ids[:4] == [tid, h.threads[1], tid, h.threads[2]], "parent before child")
    check(success(await peer.post(path, json=b)) == receipt and len(h.calls(UNSUB)) == 1, "replay")
    check(not h.calls("turn/start") and not h.calls("turn/steer"), "no input")


if __name__ == "__main__":
    for Follow.scenario in ("manual", "early", "child", "hint"):
        print(Follow.scenario, flush=True)
        main(Follow, verify)
