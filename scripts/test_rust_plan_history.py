"""P4-02. Two isolated devices, buffered plan updates and encrypted personal storage."""

import asyncio
import signal
from contextlib import closing
import hashlib
import hmac
import json
import re
import sqlite3

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from codex_rc import plan_proposals
from rust_diff import check
from rust_fixture import eventually, success
from test_rust_capabilities import Catalog, PRIVATE, main
from test_rust_intent import hidden

TURN = "phase"
EMPTY_ISSUE = "没有收到有效的阶段列表。"


class Fixture(Catalog):
    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.loaded:
            row["status"] = dict(type="active", activeFlags=[])
        return row

    async def rpc(self, ws, method, p):
        if method == "account/read" and self.account == "apiKey":
            return dict(account=dict(type="apiKey"), requiresOpenaiAuth=False)
        if method == "thread/turns/list":
            return dict(data=[dict(id=TURN, status="inProgress", itemsView="notLoaded", items=[])])
        if method == "thread/items/list":
            return dict(data=[])
        return await super().rpc(ws, method, p)


class Drain(Fixture):
    """Signal only the disposable service while a personal write is queued."""


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def limit_steps():
    # Exercise character counting, including a non-BMP character, at all three limits.
    rows = [dict(step="核" * 4095 + "🙂", status="completed")]
    rows.extend(dict(step=f"fixture-step-{i}".ljust(392, "x"), status="pending") for i in range(498))
    remaining = 200_000 - sum(len(row["step"]) for row in rows)
    return rows + [dict(step="测" * remaining, status="inProgress")]


class PlanViews:
    """Check both devices after the native reader has processed even an ignored event."""

    def __init__(self, t, peer):
        self.t, self.peer = t, peer
        self.tid = t.host.threads[0]
        self.path = t.thread(0) + "/details?section=plan"
        # The frozen Python reference predates native report metadata. Rust always
        # follows the new contract, even when paired with that reference.
        self.latest = t.host.is_rust or hasattr(plan_proposals, "checklist_issue")
        self.seen = set()

    async def view(self, client):
        d = success(await client.get(self.path))
        check((d["threadId"], d["targetId"], d["epoch"]) == (self.tid, self.t.id, self.t.epoch), "scope")
        check(d["children"] is None and d["goal"] is None and PRIVATE not in str(d), "plan only")
        return d

    async def verify(self, name, current, last=None, *, report="new", issue=None, saved=False, proposal=None):
        await self.t.host.emit("thread/name/updated", threadId=self.tid, threadName=name)

        async def ready():
            d = await self.view(self.t.client)
            return d if d["thread"]["title"] == name else None

        a = await eventually(ready)
        b = await self.view(self.peer)
        if self.latest and report == "new":
            report = a["thread"]["planReportId"]
            check(
                isinstance(report, str)
                and re.fullmatch(r"[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}", report)
                and report not in self.seen,
                ("fresh native report", name),
            )
            self.seen.add(report)
        # A restored encrypted row is historical only, outside the live revision.
        revision = digest(current, last) if (current or last) and not saved else None
        if proposal:
            revision = digest(revision, proposal, None)
        for d in (a, b):
            thread = d["thread"]
            check(thread["attached"] and thread["planRevision"] == revision, ("plan revision", name))
            check(d["proposal"] == proposal and not d["proposalPending"], ("proposal", name))
            if self.latest:
                check(thread["planReportId"] == report and d["planIssue"] == issue, ("report", name))
            else:
                check("planReportId" not in thread and "planIssue" not in d, ("frozen reference", name))
            for key, expected in (("plan", current), ("lastPlan", last)):
                at = key + "ConfirmedAt"
                check(d[key] == expected and d[at] == a[at], ("two device snapshot", name, key))
                check(d[at] > 0 if expected else d[at] is None, ("confirmation", name, key))
        return a


async def exercise(t, peer, outsider):
    h, c = t.host, t.client
    tid, owner = h.threads[0], h.account
    plans = PlanViews(t, peer)
    path = plans.path
    hidden(await outsider.get(path))
    (central,) = h.root.glob("*/central.sqlite3")
    db = central.with_name(central.name + ".personal.sqlite3")
    key = (central.parent / "session-key").read_bytes()
    cipher = AESGCM(hmac.digest(key, b"codex-rc/personal/plan/v1", "sha256"))

    async def persisted(plan, at=None):
        async def ready():
            if not db.is_file():
                return False
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
                if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='thread_plans'").fetchone():
                    return False
                rows = conn.execute(
                    "SELECT target,binding,thread,scope,confirmed_at,nonce,ciphertext FROM thread_plans"
                ).fetchall()
            if not plan:
                return not rows
            if not rows:
                return False
            (row,) = rows
            target, binding, ident, scope, stamp, nonce, payload = row
            check((target, ident) == (t.id, tid) and len(binding) == len(scope) == 64, "saved scope")
            check(len(nonce) == 12 and b"fixture-step-" not in payload, "plaintext plan")
            context = json.dumps(["thread-plan-v1", *row[:5]]).encode()
            value = json.loads(cipher.decrypt(nonce, payload, context))
            return nonce if value == plan and stamp == at else False

        return await eventually(ready)

    async def emit(plan, turn=TURN):
        await h.emit("turn/plan/updated", threadId=tid, turnId=turn, plan=plan["steps"] if plan else [])

    async def historical(plan, at=None):
        before = len(h.calls("thread/resume"))
        for client in (c, peer):
            d = await plans.view(client)
            check(not d["thread"]["attached"] and not d["thread"].get("planRevision"), "woke history")
            if plans.latest:
                check(d["thread"]["planReportId"] is None and d["planIssue"] is None, "historical report")
            check(d["plan"] is None and d["planConfirmedAt"] is None, "restored as live")
            check((d["lastPlan"], d["lastPlanConfirmedAt"]) == (plan, at), "history isolation")
        check(len(h.calls("thread/resume")) == before, "implicit resume")

    async def switch(account):
        h.loaded.clear()
        await t.switch(account)

    def steps(label):
        return dict(turnId=TURN, steps=[dict(step="fixture-step-" + label, status="inProgress")])

    first, latest = steps("buffered"), steps("latest-核验🙂")
    empty_issue = EMPTY_ISSUE if plans.latest else None
    if plans.latest:
        latest = dict(turnId=TURN, steps=limit_steps())
    async with h.hold("thread/resume", [t.resume(0, t.body())]) as tasks:
        await emit(first)
        if plans.latest:
            await emit(None)
        await emit(latest, "wrong-turn")
    check(success(tasks[0].result())["state"] == "confirmed", "initial resume")
    buffered = await plans.verify("buffered", first, issue=empty_issue)
    nonce = await persisted(first, buffered["planConfirmedAt"])
    # A busy personal database must not block native delivery or the live view.
    with closing(sqlite3.connect(db)) as locked:
        locked.execute("BEGIN IMMEDIATE")
        for i in range(16):
            await emit(steps("intermediate-" + str(i)))
        await emit(latest)
        await emit(None, "wrong-turn")
        live = await plans.verify("queued", latest)
        stamp = live["planConfirmedAt"]
        if plans.latest:
            await emit(None)
            live = await plans.verify("queued-empty", latest, issue=EMPTY_ISSUE)
            check(live["planConfirmedAt"] == stamp, "empty update replaced queued confirmation")
        draining = isinstance(h, Drain)
        if draining:
            child = h.service_child
            if h.is_rust:
                child.send_signal(signal.SIGTERM)
            else:
                child.stdin.close()
            # Python drains storage before closing all of its native sockets.
            # Observe listener retirement before unlocking, then require both
            # the durable write and closure of every test channel.
            async with asyncio.timeout(3):
                while True:
                    try:
                        _, writer = await asyncio.open_connection("127.0.0.1", c.base_url.port)
                    except ConnectionRefusedError:
                        break
                    writer.close()
                    await writer.wait_closed()
                    await asyncio.sleep(0.02)
            check(child.poll() is None, "abandoned blocked writer")
        locked.rollback()
    if draining:
        check(await asyncio.to_thread(child.wait, timeout=10) == 0, "failed to stop")
        async with asyncio.timeout(3):
            while h.clients or h.channels:
                await asyncio.sleep(0.01)
    latest_nonce = await persisted(latest, stamp)
    check(stamp > 0 and latest_nonce != nonce, "nonce reuse")
    if draining:
        return

    await h.emit("model/rerouted", threadId=tid, turnId=TURN, toModel="rerouted")
    await h.emit(
        "thread/tokenUsage/updated",
        threadId=tid,
        turnId=TURN,
        tokenUsage=dict(
            last=dict(totalTokens=56000), total=dict(totalTokens=1000000), modelContextWindow=100000
        ),
    )

    async def routed():
        v = (await plans.view(peer))["thread"]
        return v if v.get("actualModel") == "rerouted" and v["contextRemainingPercent"] == 50 else None

    check((await eventually(routed))["model"] == "fixture", "configured vs rerouted model")
    item = "bounded"
    text = "完整方案🙂"
    await h.emit("item/plan/delta", threadId=tid, turnId=TURN, itemId=item, delta="partial")

    async def pending():
        v = await plans.view(peer)
        return v["proposalPending"] and v["proposal"] is None

    await eventually(pending)
    await h.emit("item/completed", threadId=tid, turnId=TURN, item=dict(type="plan", id=item, text=text))
    expected = dict(turnId=TURN, itemId=item, text=text, truncated=False, revision=digest(tid, text))

    report = live["thread"]["planReportId"] if plans.latest else None
    combined = await plans.verify("proposal", latest, report=report, issue=empty_issue, proposal=expected)
    check(combined["planConfirmedAt"] == stamp, "proposal changed native confirmation")

    control = t.thread(0) + "/control"
    version = success(await c.get(control))["inputVersion"]
    request = t.body(
        text="合成测试，请继续执行并逐阶段更新完整计划。", expectedTurnId=TURN, inputVersion=version
    )
    receipt = success(await t.message(0, request))
    check(receipt["state"] == "confirmed", "request checklist")
    check(success(await peer.post(t.thread(0) + "/messages", json=request)) == receipt, "duplicate steer")
    stale = t.body(text=request["text"], expectedTurnId=TURN, inputVersion=version)
    await h.emit("turn/completed", threadId=tid, turn=dict(id=TURN, status="completed", items=[]))
    await h.emit("turn/started", threadId=tid, turn=dict(id="next", status="inProgress", items=[]))

    rolled = await plans.verify("proposal-roll", None, latest, report=None, proposal=expected)
    check(rolled["thread"]["activeTurnId"] == "next" and rolled["lastPlanConfirmedAt"] == stamp, "rollover")
    check(success(await t.message(0, stale))["state"] == "rejected", "stale steer")
    (sent,) = h.calls("turn/steer")
    check(
        sent["threadId"] == tid
        and sent["expectedTurnId"] == TURN
        and sent["input"][0]["text"] == request["text"],
        "wrong plan update",
    )

    await switch("other-synthetic-account")
    await historical(None)
    await switch(owner)
    await historical(latest, stamp)
    hidden(await outsider.get(path))
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "second resume")
    replacement = first
    if plans.latest:
        replacement = dict(steps("replacement"), turnId="restored")
        await h.emit("turn/started", threadId=tid, turn=dict(id="restored", status="inProgress", items=[]))
        for label, update, issue in (
            ("restored-empty", None, EMPTY_ISSUE),
            ("restored-invalid", dict(steps=[dict(step="", status="pending")]), "阶段 1 缺少有效内容。"),
        ):
            await emit(update, "restored")
            d = await plans.verify(label, None, latest, issue=issue, saved=True)
            check(d["lastPlanConfirmedAt"] == stamp, "lost saved confirmation")
            check(await persisted(latest, stamp) == latest_nonce, "rewrote saved plan")
    turn = replacement["turnId"]
    await emit(replacement, turn)
    at = (await plans.verify("replacement", replacement))["planConfirmedAt"]
    replacement_nonce = await persisted(replacement, at)
    await emit(None, turn)
    if plans.latest:
        d = await plans.verify("empty", replacement, issue=EMPTY_ISSUE)
        check(d["planConfirmedAt"] == at, "empty update replaced current confirmation")
        await emit(dict(steps=[dict(step=PRIVATE, status=PRIVATE)]), turn)
        d = await plans.verify("invalid", replacement, issue="阶段 1 的状态无效。")
        check(d["planConfirmedAt"] == at, "invalid update replaced current confirmation")
        check(await persisted(replacement, at) == replacement_nonce, "rewrote confirmed plan")
    else:
        check((await plans.verify("clear", None))["planConfirmedAt"] is None, "clear confirmation")
        await persisted(None)

    async def close():
        h.loaded.discard(tid)
        await h.emit("thread/closed", threadId=tid)

        async def gone():
            return not success(await c.get(t.thread(0) + "/control"))["thread"]["attached"]

        await eventually(gone)

    await close()
    if plans.latest:
        await historical(replacement, at)
        check(await persisted(replacement, at) == replacement_nonce, "closed with a different plan")
    else:
        await historical(None)
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "deletion fixture")
    await emit(first)
    await persisted(first, (await plans.verify("before-deletion", first))["planConfirmedAt"])
    # A delayed plan write must never resurrect a removed thread.
    await emit(latest)
    h.loaded.discard(tid)
    h.saved.remove(tid)
    await h.emit("thread/deleted", threadId=tid)
    await persisted(None)
    hidden(await c.get(path))

    await switch("apiKey")
    h.saved.add(tid)
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "accountless resume")
    transient = steps("memory-only")
    await emit(transient)
    at = (await plans.verify("memory-only", transient))["planConfirmedAt"]
    if plans.latest:
        await emit(None)
        d = await plans.verify("memory-empty", transient, issue=EMPTY_ISSUE)
        check(d["planConfirmedAt"] == at, "lost memory-only confirmation")
    await close()
    await historical(transient, at)
    await persisted(None)
    check(len(h.calls("thread/resume")) == 4, "unexpected resume")
    check(len(h.calls("turn/steer")) == 1, "repeated steering")
    check(not any(h.calls(m) for m in ("thread/start", "turn/start")), "implicit work")


if __name__ == "__main__":
    main(Drain, exercise)
    main(Fixture, exercise)
