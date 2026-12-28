"""P4-02. Two isolated devices, buffered plan updates and encrypted personal storage."""

import asyncio
import signal
from contextlib import closing
import hashlib
import hmac
import json
import sqlite3

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from rust_diff import check
from rust_fixture import eventually, success
from test_rust_capabilities import Catalog, main
from test_rust_intent import hidden

TURN = "phase"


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


async def exercise(t, peer, outsider):
    h, c = t.host, t.client
    tid, owner = h.threads[0], h.account
    path = t.thread(0) + "/details?section=plan"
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

    async def view(client=c):
        d = success(await client.get(path))
        check((d["threadId"], d["targetId"], d["epoch"]) == (tid, t.id, t.epoch), "details scope")
        return d

    async def current(plan):
        async def ready():
            d = await view()
            return d if d["plan"] == plan and d["lastPlan"] is None else None

        d = await eventually(ready)
        other = await view(peer)
        check(other["plan"] == plan and other["planConfirmedAt"] == d["planConfirmedAt"], "devices")
        return d["planConfirmedAt"]

    async def historical(plan, at=None):
        before = len(h.calls("thread/resume"))
        for client in (c, peer):
            d = await view(client)
            check(not d["thread"]["attached"] and not d["thread"].get("planRevision"), "woke history")
            check(d["plan"] is None and d["planConfirmedAt"] is None, "restored as live")
            check((d["lastPlan"], d["lastPlanConfirmedAt"]) == (plan, at), "history isolation")
        check(len(h.calls("thread/resume")) == before, "implicit resume")

    async def switch(account):
        h.loaded.clear()
        await t.switch(account)

    def steps(label):
        return dict(turnId=TURN, steps=[dict(step="fixture-step-" + label, status="inProgress")])

    first, latest = steps("buffered"), steps("latest-核验🙂")
    async with h.hold("thread/resume", [t.resume(0, t.body())]) as tasks:
        await emit(first)
        await emit(latest, "wrong-turn")
    check(success(tasks[0].result())["state"] == "confirmed", "initial resume")
    nonce = await persisted(first, await current(first))
    # A busy personal database must not block native delivery or the live view.
    with closing(sqlite3.connect(db)) as locked:
        locked.execute("BEGIN IMMEDIATE")
        for i in range(16):
            await emit(steps("intermediate-" + str(i)))
        await emit(latest)
        await emit(None, "wrong-turn")
        stamp = await current(latest)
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
    check(stamp > 0 and await persisted(latest, stamp) != nonce, "nonce reuse")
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
        v = (await view(peer))["thread"]
        return v if v.get("actualModel") == "rerouted" and v["contextRemainingPercent"] == 50 else None

    check((await eventually(routed))["model"] == "fixture", "configured vs rerouted model")
    item = "bounded"
    text = "完整方案🙂"
    await h.emit("item/plan/delta", threadId=tid, turnId=TURN, itemId=item, delta="partial")

    async def pending():
        v = await view(peer)
        return v["proposalPending"] and v["proposal"] is None

    await eventually(pending)
    await h.emit("item/completed", threadId=tid, turnId=TURN, item=dict(type="plan", id=item, text=text))
    expected = dict(turnId=TURN, itemId=item, text=text, truncated=False, revision=digest(tid, text))

    async def final():
        v = await view()
        return v["proposal"] == expected and not v["proposalPending"]

    await eventually(final)
    check(
        (await view(peer))["thread"]["planRevision"] == digest(digest(latest, None), expected, None),
        "combined plan revision",
    )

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

    async def advanced():
        return (await view())["thread"]["activeTurnId"] == "next"

    await eventually(advanced)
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
    await emit(first)
    await persisted(first, await current(first))
    await emit(None)
    check(await current(None) is None, "clear confirmation")
    await persisted(None)

    async def close():
        h.loaded.discard(tid)
        await h.emit("thread/closed", threadId=tid)

        async def gone():
            return not success(await c.get(t.thread(0) + "/control"))["thread"]["attached"]

        await eventually(gone)

    await close()
    await historical(None)
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "deletion fixture")
    await emit(first)
    await persisted(first, await current(first))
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
    at = await current(transient)
    await close()
    await historical(transient, at)
    await persisted(None)
    check(len(h.calls("thread/resume")) == 4, "unexpected resume")
    check(len(h.calls("turn/steer")) == 1, "repeated steering")
    check(not any(h.calls(m) for m in ("thread/start", "turn/start")), "implicit work")


if __name__ == "__main__":
    main(Drain, exercise)
    main(Fixture, exercise)
