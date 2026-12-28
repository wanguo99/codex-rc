"""P4-01. Scope, lifetime and concurrency of goals, native steps and descendant pages."""

import asyncio
import hashlib
import json

from codex_rc.goal_usage import goal_revision
from rust_diff import check
from rust_fixture import eventually, success
from test_rust_capabilities import Catalog, HOME, PRIVATE, main
from test_rust_history_pages import TURNS, ITEMS, item, page, turn
from test_rust_intent import conflict, hidden


class Progress(Catalog):
    goal = None
    ambiguous = False
    broken = False
    duplicate = False

    async def rpc(self, ws, method, p):
        root = self.threads[0]
        if method == "thread/list" and p.get("ancestorThreadId"):
            check(
                p["ancestorThreadId"] == root
                and p["currentAccountOnly"]
                and not p["archived"]
                and p["limit"] == 100
                and "subAgentThreadSpawn" in p["sourceKinds"],
                "child scope",
            )

            def child(name, parent):
                return dict(
                    self.meta(name),
                    agentNickname=name,
                    agentRole="review",
                    status={"type": "notLoaded"},
                    source={"subAgent": {"thread_spawn": dict(parent_thread_id=parent, depth=1)}},
                )

            rows = [
                child("leaf", "worker"),
                child("cycle", "cycle2"),
                child("cycle2", "cycle"),
                child("lost", "missing"),
                self.meta(root),
                dict(self.meta("fork"), parentThreadId=root),
            ]
            if not self.broken:
                rows.append(child("worker", root))
            if self.duplicate:
                rows.append(rows[0])
            return dict(data=rows, nextCursor="more")
        if method == TURNS and p["threadId"] == "leaf":
            return (
                dict(data=[turn("last")], nextCursor="more")
                if not p.get("cursor")
                else dict(data=[turn("older")])
            )
        if method == ITEMS and p["threadId"] == "leaf":
            return page(p["turnId"], [item("answer", text=p["turnId"])])
        if method == "thread/goal/get":
            check(p == dict(threadId=root), "goal scope")
            return dict(goal=self.goal)
        if method == "thread/goal/clear":
            self.goal = None
            return dict(cleared=True)
        if method == "thread/goal/set":
            g = self.goal or dict(
                threadId=root, createdAt=1, updatedAt=0, status="active", tokensUsed=0, timeUsedSeconds=0
            )
            self.goal = {
                **g,
                **{k: p[k] for k in ("status", "objective") if k in p},
                "updatedAt": g["updatedAt"] + 1,
            }
            return {} if self.ambiguous else dict(goal=self.goal)
        return await super().rpc(ws, method, p)


async def checklist(t, peer, outsider):
    h, tid = t.host, t.host.threads[0]
    path = t.thread(0) + "/details"
    query = dict(section="plan")
    hidden(await outsider.get(path, params=query))
    check((await peer.get(path, params=dict(section="PLAN"))).status_code == 422, "section enum")

    async def emit(steps, turn="a", thread=tid):
        await h.emit("turn/plan/updated", threadId=thread, turnId=turn, plan=steps)

    async def verify(name, current, last=None):
        # Use a later native event as a barrier even for ignored updates.
        await h.emit("thread/name/updated", threadId=tid, threadName=name)

        async def ready():
            d = success(await t.client.get(path, params=query))
            return d if d["thread"]["title"] == name else None

        a = await eventually(ready)
        b = success(await peer.get(path, params=query))
        wire = json.dumps([current, last], separators=(",", ":")).encode()
        rev = hashlib.sha256(wire).hexdigest() if current or last else None
        for d in (a, b):
            check((d["threadId"], d["targetId"], d["epoch"]) == (tid, t.id, t.epoch), "scope")
            check(d["thread"].get("planRevision") == rev and PRIVATE not in str(d), ("plan revision", name))
            check(d["children"] is None and d["goal"] is None, "plan only")
            for key, expected in [("plan", current), ("lastPlan", last)]:
                at = key + "ConfirmedAt"
                check(d[key] == expected and d[at] == a[at], "two device snapshot")
                check(d[at] > 0 if expected else d[at] is None, "confirmation")
        return a

    async def change(key, done=False):
        await h.emit(
            "turn/completed" if done else "turn/started",
            threadId=tid,
            turn=dict(id=key, status="completed" if done else "inProgress", items=[]),
        )

    await change("a")
    rows = [dict(step="核对🙂", status="pending"), dict(step="b", status="inProgress")]
    await emit(rows)
    await verify("first", dict(turnId="a", steps=rows))
    final = [dict(step="完成🙂", status="completed")]
    plan = dict(turnId="a", steps=final)
    await emit([dict(final[0], private=PRIVATE)])
    await verify("next", plan)
    await emit(final)
    at = (await verify("duplicate", plan))["planConfirmedAt"]
    for invalid in [
        rows + [dict(step="bad", status="done")],
        rows * 51,
        [dict(step="x" * 1001, status="pending")],
        None,
    ]:
        await emit(invalid)
    await emit([], turn="older")
    await emit([], thread=h.threads[1])
    check((await verify("invalid", plan))["planConfirmedAt"] == at, "invalid mutation")
    await change("a", True)
    await emit([])
    await verify("late", plan)
    await change("b")
    check((await verify("roll", None, plan))["lastPlanConfirmedAt"] == at, "rollover")
    await emit(rows, "b")
    await verify("both", dict(turnId="b", steps=rows), plan)
    await emit([], "b")
    await verify("clear", None, plan)
    await change("b", True)
    check(not h.calls("thread/goal/get") and not h.calls("config/read"), "implicit fetch")


async def descendants(t, peer, outsider):
    c, h = t.client, t.host
    root = t.thread(0)
    path = root + "/details"
    params = dict(section="children")
    d = success(await c.get(path, params=params))
    children = d["children"]
    check(children["more"] and [r["id"] for r in children["items"]] == ["leaf", "worker"], "lineage")
    check(d["goal"] is None and not h.calls("thread/goal/get"), "children only")
    check(
        children["items"][0]
        == dict(id="leaf", parentId="worker", title="leaf", role="review", status="notLoaded"),
        "public fields",
    )
    full = success(await peer.get(path))
    check(
        full["children"] == children and full["goal"]["goal"] is None and full["goal"]["attachmentSupported"],
        "empty goal",
    )
    h.duplicate = True
    check((await c.get(path, params=params)).status_code == 409, "duplicate children")
    h.duplicate = False
    url = root + "/children/leaf/transcript"
    q = dict(epoch=t.epoch)
    hidden(await outsider.get(url, params=q))
    check((await c.get(url)).status_code == 422, "missing epoch")
    check((await c.get(url, params=dict(epoch="old"))).status_code == 409, "old epoch")
    for name in ("fork", "lost", "cycle", h.threads[0]):
        hidden(await c.get(root + "/children/" + name + "/transcript", params=q))
    before = len(h.calls("thread/resume"))
    first = success(await c.get(url, params=q))
    check(first["threadId"] == "leaf" and first["turns"][0]["items"][0]["text"] == "last", "child page")
    older = dict(q, cursor=first["nextCursor"])
    check(bool(older["cursor"]), "continuation")
    check(
        (await c.get(url.replace("/leaf/", "/worker/"), params=older)).status_code in (409, 422),
        "cross-child cursor",
    )

    def positions():
        return [p.get("cursor") for p in h.calls(TURNS) if p.get("threadId") == "leaf"]

    offset = len(positions())
    hidden(await outsider.get(url, params=older))
    for other_path, query in (
        (t.thread(1) + "/children/leaf/transcript", older),
        (root + "/transcript", dict(cursor=older["cursor"])),
    ):
        result = await c.get(other_path, params=query)
        check(
            result.status_code == 409 and "turns" not in result.json(),
            ("child cursor scope", result.status_code),
        )
    check(len(positions()) == offset, "foreign cursor reached native")
    async with h.hold(TURNS, [c.get(url, params=older)]) as jobs:
        ws, raw = h.held.pop()
        h.pause = None
        await ws.send(json.dumps(dict(id=json.loads(raw)["id"], error=dict(code=-32603, message=PRIVATE))))
    failure = jobs[0].result()
    check(
        failure.status_code == 503
        and failure.json()["code"] == "TARGET_READ_UNAVAILABLE"
        and "子智能体历史消息" in failure.json()["detail"]
        and PRIVATE not in failure.text
        and "turns" not in failure.json(),
        ("child retry", failure.status_code, failure.json().get("detail")),
    )
    check(positions()[offset:] == ["more"], "automatic retry")
    check(
        success(await peer.get(url, params=older))["turns"][0]["items"][0]["text"] == "older", "older child"
    )
    check(positions()[offset:] == ["more", "more"], "retry position")
    async with h.hold(TURNS, [peer.get(url, params=older)]) as jobs:
        ws, raw = h.held.pop()
        h.pause = None
        frame = json.loads(raw)
        frame["result"]["nextCursor"] = "more"
        await ws.send(json.dumps(frame))
    check(jobs[0].result().status_code == 409, "non-advancing child cursor")
    item_reads = len(h.calls(ITEMS))
    async with h.hold(TURNS, [c.get(url, params=older)]) as jobs:
        ws, _ = h.held[0]
        await ws.send(json.dumps(dict(method="thread/closed", params=dict(threadId="leaf"))))
    revoked = jobs[0].result()
    check(
        revoked.status_code == 409
        and "turns" not in revoked.json()
        and "older" not in revoked.text
        and len(h.calls(ITEMS)) == item_reads,
        ("retired child", revoked.status_code),
    )
    h.broken = True
    reads = len(h.calls(TURNS))
    hidden(await c.get(url, params=older))
    check(
        len(h.calls(TURNS)) == reads and len(h.calls("thread/resume")) == before,
        "broken chain or implicit resume",
    )
    h.broken = False
    archive = success(await c.get(t.thread(-1) + "/details", params=dict(archived="yes")))
    check(
        not archive["thread"]["attached"] and archive["children"] is None and archive["goal"] is None,
        "archive",
    )
    for location in (
        HOME + "/attachments/abc01234-1234-4567-babc-0123456789ab/goal-objective.md",
        "/other/goal-objective.md",
    ):
        h.goal = dict(
            threadId=h.threads[0],
            createdAt=1,
            updatedAt=2,
            status="active",
            objective=f"Read the Codex goal objective file at {location} before continuing.",
        )
        view = success(await c.get(path, params=dict(section="goal")))["goal"]["goal"]
        check(
            view["objective"] == "" and view["attachment"] == "unavailable" and location not in str(view),
            "unbound file",
        )
        check(view["revision"] == goal_revision(h.goal), "native goal revision")
    check(not any((r.get("method") or "").startswith("fs/") for r in h.frames), "file opened")
    # A newer goal notification invalidates a slow read, without discarding its other sections.
    async with h.hold("thread/goal/get", [c.get(path)]) as tasks:
        ws, _ = h.held[0]
        await ws.send(json.dumps(dict(method="thread/goal/cleared", params=dict(threadId=h.threads[0]))))
    stale = success(tasks[0].result())
    check(stale["children"] == children and stale["goal"] is None, "goal race")
    h.goal = None


async def changes(t, peer, outsider):
    c, h = t.client, t.host
    ident = h.threads[0]
    path = t.thread(0) + "/goal"
    get, set_goal, clear = ("thread/goal/" + x for x in ("get", "set", "clear"))
    n = len(h.calls(get))
    create = dict(change="create", objective="  目标🙂  ")
    pause = dict(change="pause", expectedUpdatedAt=1)
    first_body = t.body(**create)
    anonymous = c.build_request("PATCH", path, json=first_body)
    del anonymous.headers["cookie"]
    del anonymous.headers["x-rc-device"]
    check((await c.send(anonymous)).status_code == 401, "anonymous valid goal")
    hidden(await outsider.patch(path, json=first_body))
    for invalid in [
        {},
        dict(change="edit", objective="x"),
        dict(change="clear", expectedUpdatedAt=True),
        dict(pause, objective="bad"),
        dict(pause, expectedRevision="A" * 64),
        dict(pause, creationMode="paused"),
        dict(create, expectedUpdatedAt=1),
        dict(create, expectedRevision=None),
        dict(create, creationMode=None),
        dict(create, objective=" "),
        dict(create, objective="bad\0text"),
        dict(create, objective="x" * 4001),
        dict(create, objective="Read the Codex goal objective file at /fixture before continuing."),
        dict(create, useAttachment=False),
        dict(create, replaceIfIdle=True),
        dict(create, expectedModeRevision="a" * 32),
        dict(change="edit", objective="x", expectedUpdatedAt=1, replaceIfIdle=True),
    ]:
        check((await c.patch(path, json=t.body(**invalid))).status_code == 422, "invalid goal")
    check(
        len(h.calls(get)) == n and not h.calls(set_goal) and not h.calls(clear), "validation reached native"
    )
    async with h.hold(set_goal, [c.patch(path, json=first_body)]) as tasks:
        async with asyncio.timeout(5):
            check(
                success(await peer.patch(path, json=first_body))["state"] == "submitting",
                "duplicate dispatch",
            )
            check((await peer.patch(path, json=t.body(**create))).status_code == 409, "concurrent write")
    first = success(tasks[0].result())
    check(first["state"] == "confirmed" and first["action"] == "goal", "create")
    check(
        success(await peer.patch(path, json=dict(first_body, objective="目标🙂"))) == first,
        "normalized replay",
    )
    conflict(await c.patch(path, json=dict(first_body, objective="other")))

    async def submit(fields, state="confirmed"):
        body = t.body(**fields)
        r = success(await c.patch(path, json=body))
        check(
            r["state"] == state and r["operationId"] == body["operationId"] and r["threadId"] == ident,
            ("goal state", fields["change"], r["state"]),
        )
        check(success(await peer.patch(path, json=body)) == r, "goal retry")
        check(success(await peer.get(t.record(body))) == r, "goal receipt")
        return body

    await submit(pause)
    await submit(dict(change="resume", expectedUpdatedAt=2))
    rev = goal_revision(h.goal)
    edit = dict(change="edit", expectedUpdatedAt=3, expectedRevision=rev, objective="next")
    h.goal["tokenBudget"] = 200
    await submit(edit, "rejected")
    h.goal.pop("tokenBudget")
    h.goal.update(tokensUsed=9, timeUsedSeconds=11)
    async with h.hold(get, [c.patch(path, json=t.body(**edit))]) as tasks:
        ws, _ = h.held[0]
        await ws.send(
            json.dumps(dict(method="thread/goal/updated", params=dict(threadId=ident, goal=h.goal)))
        )
    check(success(tasks[0].result())["state"] == "rejected", "notification superseded goal read")
    await submit(edit)
    await submit(dict(change="clear", expectedUpdatedAt=4, expectedRevision=goal_revision(h.goal)))
    check(h.goal is None, "goal survived clear")
    paused = await submit(dict(create, creationMode="paused"))
    conflict(await peer.patch(path, json=dict(paused, creationMode="start")))
    h.ambiguous = True
    late = await submit(dict(change="resume", expectedUpdatedAt=1), "unknown")
    h.ambiguous = False
    check(
        (await c.patch(path, json=t.body(change="pause", expectedUpdatedAt=2))).status_code == 409,
        "unknown bypass",
    )
    check(success(await c.post(t.record(late) + "/review"))["reviewed"], "unknown review")
    check(success(await peer.patch(path, json=late))["state"] == "unknown", "late redispatch")
    base = dict(threadId=ident, origin="user")
    check(
        h.calls(set_goal)
        == [
            dict(base, objective="目标🙂"),
            dict(base, status="paused"),
            dict(base, status="active"),
            dict(base, objective="next"),
            dict(base, objective="目标🙂", status="paused"),
            dict(base, status="active"),
        ],
        "goal native parameters",
    )
    check(h.calls(clear) == [base], "clear parameters")
    check(
        not any(h.calls(x) for x in ("turn/start", "turn/steer", "turn/interrupt")), "implicit goal trigger"
    )


async def exercise(t, peer, outsider):
    t.host.saved.remove(t.host.threads[-1])
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")
    await checklist(t, peer, outsider)
    await descendants(t, peer, outsider)
    await changes(t, peer, outsider)


if __name__ == "__main__":
    main(Progress, exercise)
