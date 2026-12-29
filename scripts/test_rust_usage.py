"""P4-02. Shared native capabilities, token usage and quota windows across two devices."""

import asyncio
import json
from websockets.exceptions import ConnectionClosed

from rust_diff import check
from rust_fixture import eventually, success
from test_rust_capabilities import Catalog, PRIVATE, main
from test_rust_intent import hidden

USAGE = "account/usage/read"
LIMITS = "account/rateLimits/read"


class Fixture(Catalog):
    sample = 1

    async def rpc(self, ws, method, p):
        if method in (USAGE, LIMITS):
            check(p == {}, "read parameters")
        if method == USAGE:
            daily = [dict(startDate=str(i), tokens=i, private=PRIVATE) for i in range(95)]
            return dict(
                summary=dict(total=self.sample, cost=2.25, private=PRIVATE, nested={}),
                dailyUsageBuckets=daily + [None, {}, dict(tokens=10), dict(startDate="late", tokens="5")],
            )
        if method == LIMITS:
            if self.sample != 1:
                return dict(rateLimits=dict(limitId="legacy", primary=dict(usedPercent=31)))
            return dict(
                rateLimitsByLimitId={
                    "codex": dict(
                        limitName="Custom",
                        planType="team",
                        rateLimitReachedType="limit",
                        private=PRIVATE,
                        primary=dict(usedPercent=6.25, windowDurationMins=91, resetsAt=123),
                        secondary=dict(usedPercent=100, windowDurationMins=10081),
                    ),
                    "other": dict(primary=dict(usedPercent=False), secondary=dict(usedPercent=9)),
                    "empty": dict(primary=dict(usedPercent="7")),
                    "bad": None,
                },
                rateLimits=dict(limitId="ignored"),
            )
        return await super().rpc(ws, method, p)


async def context(t, peer):
    c, h = t.client, t.host
    path = t.thread(0) + "/control"

    async def row(device):
        return success(await device.get(path))["thread"]

    check((await row(c))["tokenUsage"] is None, "unexpected initial usage")
    for sequence, (window, last, expected) in enumerate(
        [
            (100000, 12000, 100),
            (100000, 56000, 50),
            (100000, 120000, 0),
            (12000, 1, 0),
            (12008, 12007, 13),
            (None, 2, None),
            (0, 2, None),
            (100000, -1, None),
            (100000, True, None),
        ]
    ):
        total = 1000000 + sequence
        value = dict(last=dict(totalTokens=last), total=dict(totalTokens=total), private=PRIVATE)
        if window is not None:
            value["modelContextWindow"] = window
        await h.emit("thread/tokenUsage/updated", threadId=h.threads[0], turnId="fixture", tokenUsage=value)

        async def applied(target=total):
            v = await row(peer)
            return v if (v.get("tokenUsage") or {}).get("total", {}).get("totalTokens") == target else None

        remote = await eventually(applied)
        for v in (remote, await row(c)):
            u = v["tokenUsage"]
            check(v["contextRemainingPercent"] == expected, (window, last, "remaining"))
            check(u["observedAt"] > 0 and PRIVATE not in str(u), "usage projection")
            if type(last) is int and last >= 0:
                check(u["last"]["totalTokens"] == last, "cumulative instead of last")


async def exercise(t, peer, outsider):
    c, h = t.client, t.host
    account = t.base + "/account"
    usage = account + "/usage"
    limits = t.base + "/limits"
    models = t.thread(0) + "/models"
    for path in (account, usage, limits, models):
        hidden(await outsider.get(path))
    check(not h.calls(USAGE) and not h.calls(LIMITS) and not h.calls("model/list"), "outsider I/O")

    async def pair(path, method, count=1):
        before = len(h.calls(method))
        a, b = map(success, await asyncio.gather(c.get(path), peer.get(path)))
        check(a == b and PRIVATE not in str(a), ("device mismatch", method))
        actual = len(h.calls(method)) - before
        check(actual == count, ("unexpected RPC count", method, "expected", count, "actual", actual))
        return a

    check((await pair(account, "account/read"))["plan"] == "team", "initial plan")
    active = await pair(usage, USAGE)
    check(
        active
        == dict(
            available=True,
            summary=dict(total=1, cost=2.25),
            daily=[dict(date=str(i), tokens=i) for i in range(5, 95)],
        ),
        "valid last 90 buckets",
    )
    quota = await pair(limits, LIMITS)
    check(quota["available"] and quota["updatedAt"] > 0 and len(quota["items"]) == 3, "quota groups")
    groups = {item["id"]: item for item in quota["items"]}

    def window(kind, percent, duration=None, reset=None):
        return dict(kind=kind, usedPercent=percent, durationMinutes=duration, resetsAt=reset)

    check(
        groups["codex"]
        == dict(
            id="codex",
            label="Custom",
            plan="team",
            reached="limit",
            windows=[window("primary", 6.25, 91, 123), window("secondary", 100, 10081)],
        ),
        "dynamic windows",
    )
    check(
        groups["other"]
        == dict(id="other", label="other", plan=None, reached=None, windows=[window("secondary", 9)])
        and not groups["empty"]["windows"],
        "malformed windows",
    )
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")
    catalog = await pair(models, "model/list", 2)
    check(catalog["provider"] == "local" and catalog["items"][0]["model"] == "fixture", "provider")
    check([p.get("cursor") for p in h.calls("model/list")] == [None, "next"], "page coalescing")
    await h.broadcast(dict(method="account/rateLimits/updated", params={}))
    h.plan = "enterprise"
    h.sample = 2
    await context(t, peer)
    check((await pair(account, "account/read", 0))["plan"] == "team", "plan cache")
    check(await pair(models, "model/list", 0) == catalog, "model cache")
    check(await pair(usage, USAGE, 0) == active, "usage cache")
    check(await pair(limits, LIMITS, 0) == quota, "quota cache shortened by event")

    async def reconnect():
        h.loaded.clear()
        await t.switch(h.account)

    async def scanned():
        page = success(await c.get(t.base + "/active-threads"))
        check(page["targetId"] == t.id and page["epoch"] == t.epoch, "plan snapshot scope")
        return page["loadedComplete"] is True

    # Only Rust starts discovery without a workbench subscriber. Let its
    # account/read finish before counting the paired GETs on a cold plan cache.
    if h.is_rust:
        async with asyncio.timeout(8):
            await reconnect()
            await eventually(scanned)
    else:
        await reconnect()
    check((await pair(account, "account/read"))["plan"] == "enterprise", "plan epoch")
    legacy = await pair(limits, LIMITS)
    check(
        legacy["items"]
        == [dict(id="legacy", label="legacy", windows=[window("primary", 31)], plan=None, reached=None)],
        "legacy group",
    )
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "next attachment")
    current = success(await peer.get(t.thread(0) + "/control"))["thread"]
    check(current["tokenUsage"] is None and current["contextRemainingPercent"] is None, "cross-epoch context")
    check(await pair(models, "model/list", 2) == catalog, "fresh provider query")
    async with h.hold(USAGE, [peer.get(usage)]) as tasks:
        ws, raw = h.held.pop()
        h.pause = None
        h.sample = 3
        await reconnect()
        try:
            await ws.send(raw)
        except ConnectionClosed:
            pass
    old = tasks[0].result()
    check(
        old.status_code == 503
        and old.json().get("code") == "TARGET_READ_UNAVAILABLE"
        and "daily" not in old.json(),
        ("retired read", old.status_code),
    )
    print("Retired usage read", old.status_code, old.json().get("code"))
    check((await pair(usage, USAGE))["summary"]["total"] == 3, "late usage entered cache")
    await reconnect()
    for method, path in ((USAGE, usage), (LIMITS, limits)):
        async with h.hold(method, [c.get(path)]) as jobs:
            ws, raw = h.held.pop()
            await ws.send(
                json.dumps(dict(id=json.loads(raw)["id"], error=dict(code=-32601, message=PRIVATE)))
            )
        error = success(jobs[0].result())
        check(not error["available"] and PRIVATE not in str(error), "RPC refusal")
        if method == USAGE:
            check(error == dict(available=False, summary={}, daily=[]), "activity unavailable")
        else:
            check(error["items"] == [] and error["updatedAt"] > 0, "limits unavailable")
        check(await pair(path, method, 0) == error, "unavailable cache")
    check(not h.calls("turn/start") and not h.calls("thread/settings/update"), "implicit write")


if __name__ == "__main__":
    main(Fixture, exercise)
