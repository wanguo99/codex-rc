"""P4-03. Bind a complete proposal to an idle, verified default-mode goal."""

from rust_diff import check
from rust_fixture import eventually, success
from test_rust_capabilities import main
from test_rust_task_progress import Progress
from test_rust_plan_history import digest
from test_rust_intent import hidden


async def exercise(t, peer, outsider):
    c, h, tid = t.client, t.host, t.host.threads[0]
    root = t.thread(0)
    url = root + "/goal"
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")

    async def view(device, section="plan"):
        return success(await device.get(root + "/details", params=dict(section=section)))

    async def publish(turn, text):
        item = dict(type="plan", id="item-" + turn, text=text)
        await h.emit("turn/started", threadId=tid, turn=dict(id=turn, status="inProgress", items=[]))
        await h.emit("item/completed", threadId=tid, turnId=turn, item=item)
        await h.emit("turn/completed", threadId=tid, turn=dict(id=turn, status="completed", items=[item]))
        await h.emit("thread/status/changed", threadId=tid, status=dict(type="idle"))

        async def ready():
            v = await view(c)
            return v if (v["proposal"] or {}).get("turnId") == turn and v["thread"]["canSend"] else None

        return await eventually(ready)

    def adopt(v):
        return t.body(
            change="create",
            objective="confirmed objective",
            creationMode="paused",
            expectedModeRevision=v["thread"]["modeRevision"],
            expectedProposalRevision=v["proposal"]["revision"],
        )

    first = await publish("a", "first proposal")
    old = adopt(first)
    hidden(await outsider.patch(url, json=old))
    chosen = await publish("b", "approved proposal")
    check(
        success(await c.patch(url, json=old))["state"] == "rejected" and not h.calls("thread/goal/set"),
        "stale proposal",
    )
    b = adopt(chosen)
    receipt = success(await c.patch(url, json=b))
    check(
        receipt["state"] == "confirmed" and success(await peer.patch(url, json=b)) == receipt,
        ("adopt", receipt["state"]),
    )
    approved = chosen["proposal"]
    for section in ["goal", "plan"]:
        d = await view(peer, section)
        check(d["adoptedProposal"] == approved, "adopted snapshot")
    later = await publish("c", "new proposal")
    check(
        later["adoptedProposal"] == approved and later["proposal"]["text"] == "new proposal",
        "frozen proposal",
    )
    # Hash in native projection order. The response model serializes fields in a different order.
    snapshot = {k: later["proposal"][k] for k in ("turnId", "itemId", "text", "truncated", "revision")}
    check(
        later["thread"]["planRevision"] == digest(None, snapshot, approved["revision"]),
        "combined revision",
    )
    h.goal = dict(h.goal, tokensUsed=25, status="active")
    check((await view(peer, "goal"))["adoptedProposal"] == approved, "usage update")
    h.goal = dict(h.goal, objective="external edit")
    check((await view(c, "goal"))["adoptedProposal"] is None, "replaced goal")
    check((await view(peer))["adoptedProposal"] is None, "retired snapshot")
    check(len(h.calls("thread/goal/set")) == 1 and not h.calls("turn/start"), "implicit turn")
    before = dict(h.goal)
    control = success(await c.get(root + "/control"))
    request = t.body(
        text="请按原顺序核对完整计划，更新进度。", expectedTurnId=None, inputVersion=control["inputVersion"]
    )
    receipt = success(await t.message(0, request))
    check(
        receipt["state"] == "confirmed"
        and success(await peer.post(root + "/messages", json=request)) == receipt,
        "idle request",
    )
    (call,) = h.calls("turn/start")
    check(
        call["threadId"] == tid and call["input"][0]["text"] == request["text"] and h.goal == before,
        "goal overwritten",
    )


if __name__ == "__main__":
    main(Progress, exercise)
