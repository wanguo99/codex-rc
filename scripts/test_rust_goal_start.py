"""P4-05. Explicit startup may send a single separately receipted message."""

import json
from test_collaboration import settings
from codex_rc.server.goal_start import START_MESSAGE
from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import main
from test_rust_intent import conflict, hidden
from test_rust_task_progress import Progress

SET = "thread/goal/set"
QUEUE = "thread/queue/list"
START = "turn/start"


class Launch(Progress):
    case = "sent"

    async def rpc(self, ws, method, p):
        tid = self.threads[0]
        if method == QUEUE:
            check(p == dict(threadId=tid, limit=1), "queue scope")
            if self.case == "cursor":
                return dict(data=[], nextCursor="next")
            return dict(data=[dict(id="waiting")] if self.case == "queued" else [])
        if method == "thread/turns/list" and self.goal and "initialTurnsPage" not in p:
            check(p == dict(threadId=tid, limit=1, itemsView="notLoaded", sortDirection="desc"), "tail scope")
            return dict(data=[dict(id="silent", status="completed")] if self.case == "tail" else [])
        if method == START and self.case == "unknown":
            return {}
        result = await super().rpc(ws, method, p)
        if method == SET and self.case == "same":
            await self.emit(
                "thread/settings/updated",
                threadId=tid,
                threadSettings=settings("default", model="fixture", effort="low"),
            )
        if method == SET and self.case == "observed":
            for event, status in [("started", "inProgress"), ("completed", "completed")]:
                turn = dict(id="native", status=status, items=[])
                await ws.send(json.dumps(dict(method="turn/" + event, params=dict(threadId=tid, turn=turn))))
            await ws.send(
                json.dumps(
                    dict(method="thread/status/changed", params=dict(threadId=tid, status=dict(type="idle")))
                )
            )
        return result


async def verify(t, peer, other):
    h, c = t.host, t.client
    case = h.case
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")
    path = t.thread(0) + "/goal"
    b = t.body(change="create", creationMode="start", objective="fixture")
    h.ambiguous = case == "lost"
    r = success(await c.patch(path, json=b))
    expected = dict(same="skipped", queued="skipped", cursor="skipped", tail="skipped", lost=None).get(
        case, case
    )
    observed = r.pop("goalStart", None)
    check(observed == expected, ("launch", case, observed, r["state"], len(h.calls(QUEUE))))
    check((r["action"], r["state"]) == ("goal", "unknown" if case == "lost" else "confirmed"), "primary")
    check(success(await peer.patch(path, json=b)) == r, "duplicate launch")
    check(success(await c.get(t.record(b))) == r, "durable goal")
    hidden(await other.get(t.record(b)))
    conflict(await peer.patch(path, json=dict(b, creationMode="paused")))
    check(
        h.calls(SET) == [dict(threadId=h.threads[0], origin="user", objective="fixture", status="active")],
        "goal write",
    )
    check(len(h.calls(QUEUE)) == int(case in ("sent", "unknown", "queued", "cursor")), "queue count")
    check(not h.calls("turn/steer") and not h.calls("turn/interrupt"), "unexpected control")
    if case not in ("sent", "unknown"):
        check(not h.calls(START), "unexpected fallback")
        return
    (msg,) = h.calls(START)
    mid = msg["clientUserMessageId"]
    check(mid != b["operationId"] and msg["threadId"] == h.threads[0], "separate id")
    check(msg["input"] == [dict(type="text", text=START_MESSAGE)], "startup input")
    record = t.record(dict(operationId=mid))
    m = success(await peer.get(record))
    check(
        (m["action"], m["state"]) == ("message", "confirmed" if case == "sent" else "unknown"),
        "message receipt",
    )
    check(START_MESSAGE not in str(m), "private intent")
    hidden(await other.get(record))


if __name__ == "__main__":
    for Launch.case in ("same", "sent", "observed", "queued", "cursor", "tail", "lost", "unknown"):
        print("case", Launch.case, flush=True)
        main(Launch, verify)
