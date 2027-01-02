"""P5-01 to P5-03. Paired account-scoped preferences and private catalog probes."""

import asyncio
from contextlib import closing
import sqlite3
from uuid import uuid4
from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import Catalog, main


class Directory(Catalog):
    def __init__(self, root):
        super().__init__(root)
        self.threads = [str(uuid4()) for _ in range(502)]
        self.saved = set(self.threads[:-1])
        self.lookups = []

    async def rpc(self, ws, method, p):
        if method == "thread/list" and p.get("includedThreadIds") and p.get("limit") == 100:
            check(p["currentAccountOnly"] and p["useStateDbOnly"], "account-only lookups")
            ids = p["includedThreadIds"]
            self.lookups.append((p["archived"], ids))
            return dict(
                data=[
                    dict(self.meta(i), archived=p["archived"])
                    for i in ids
                    if i in self.threads and (i == self.threads[-1]) == p["archived"]
                ]
            )
        return await super().rpc(ws, method, p)


async def verify(t, peer, other):
    c = t.client
    path = t.base + "/preferences"
    h = t.host
    ids = h.threads
    a, b = ids[0], ids[-1]
    initial = success(await c.get(path))
    check(initial["writable"] and initial["revision"] == 0, "fresh")
    check((await other.get(path)).status_code in (403, 404), "other user")

    async def send(rev, data):
        return await c.patch(
            path, json=dict(connectionEpoch=t.epoch, scope=initial["scope"], revision=rev, data=data)
        )

    h.lookups.clear()
    check((await send(0, dict(manualOrder=ids))).status_code == 409 and not h.lookups, "cap before RPC")
    check((await send(0, dict(pins=[str(uuid4())]))).status_code == 409, "foreign id")
    check(initial == success(await peer.get(path)), "atomic rejection")
    h.lookups.clear()
    deleted = ids[400]
    async with h.hold("thread/list", [send(0, dict(pins=[deleted]))]) as jobs:
        h.pause = None
        await h.emit("thread/deleted", threadId=deleted)
    check(jobs[0].result().status_code == 409, "delete before first pin")
    check(success(await peer.get(path)) == initial, "stale directory did not resurrect")
    h.lookups.clear()
    refs = ids[:101] + [b]
    data = dict(pins=[b, a, b], manualOrder=refs + [b], seen={a: "1" * 24, b: None})
    saved = success(await send(0, data))
    check(saved == success(await peer.get(path)) and saved["revision"] == 1, "shared revision")
    check(saved["data"] == dict(data, pins=[b, a], manualOrder=refs), "deduplicated")
    batches = sorted(refs)
    expected = [(archived, chunk) for chunk in (batches[:100], batches[100:]) for archived in (False, True)]
    check(h.lookups == expected, ("directory probes", [(ar, len(rows)) for ar, rows in h.lookups]))
    h.lookups.clear()
    check((await send(0, dict(pins=[ids[333]]))).status_code == 409, "stale")
    data["seen"][a] = "2" * 24
    changed = success(await send(1, data))
    check(not h.lookups and changed["data"]["seen"][a] == "2" * 24, "seen-only CAS")
    entry = dict(
        targetId=t.id,
        connectionEpoch=t.epoch,
        scope=initial["scope"],
        revision=2,
        positions={ids[1]: 1, ids[2]: 0},
    )
    left = entry | dict(positions={a: 0})
    right = entry | dict(targetId=str(uuid4()), positions={a: 1})
    for n in (0, 2, -1, True, 1.0, "1"):
        bad = dict(pinned=False, targets=[left, right | dict(positions={a: n})])
        check((await c.patch("session-order", json=bad)).status_code == 422, "permutation")
    pair = dict(pinned=False, targets=[left, right])
    check((await c.patch("session-order", json=pair)).status_code == 404, "authorize every target")
    check((await other.patch("session-order", json=pair)).status_code == 404, "foreign owner")
    check(
        (await c.patch("session-order", json=pair, headers={"X-RC-Device": "wrong"})).status_code == 401,
        "device",
    )
    check(not h.lookups and success(await peer.get(path)) == changed, "no partial admission")
    for malformed in [
        [False, [entry]],
        dict(pinned=False, targets=[list(entry.values())]),
        dict(pinned=0, targets=[entry]),
        dict(pinned=False, targets=[]),
        dict(pinned=False, targets=[entry, entry]),
        dict(pinned=True, targets=[entry | dict(positions={})]),
        dict(pinned=True, targets=[entry | dict(revision=True)]),
    ]:
        check((await c.patch("session-order", json=malformed)).status_code == 422, "invalid order")
    check(not h.lookups, "invalid order before directory")
    order = dict(pinned=False, targets=[entry])
    (saved,) = success(await c.patch("session-order", json=order))
    check(saved["revision"] == 3 and saved["manualRanks"] == {ids[2]: 0, ids[1]: 1}, "slots")
    check(saved["data"]["manualOrder"][:3] == [a, ids[2], ids[1]], "hidden slot")
    check((await c.patch("session-order", json=order)).status_code == 409, "stale order")
    check(success(await peer.get(path)) == saved, "order visible")
    check("manualRanks" not in saved["data"], "ranks are not client data")
    pinned = success(await send(3, saved["data"] | dict(pins=[b, a, ids[1]])))
    check(
        pinned["manualRanks"] == {ids[2]: 0} and success(await peer.get(path)) == pinned,
        "only moved row loses rank",
    )
    unpinned = success(await send(4, pinned["data"] | dict(pins=[a, b])))
    check(unpinned["manualRanks"] == {ids[2]: 0} and success(await peer.get(path)) == unpinned, "unpin sync")
    # Exercise only the synthetic personal store. A lock cannot cause a second
    # catalog scan, an ambiguous write or a revision bump.
    (personal,) = h.root.glob("*/central.sqlite3.personal.sqlite3")
    with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db:
        db.execute("BEGIN EXCLUSIVE")
        h.lookups.clear()
        frozen = await c.patch("session-order", json=dict(pinned=False, targets=[entry | dict(revision=5)]))
        check(frozen.status_code == 503 and len(h.lookups) == 1, "busy sorting never repeats the catalog")
        h.lookups.clear()
        blocked = await send(5, unpinned["data"] | dict(pins=[a, b, ids[355]]))
        check(blocked.status_code == 503 and len(h.lookups) == 2, "busy preference never repeats the catalog")
        for response in (frozen, blocked):
            error = response.json()
            check(
                error["code"] == "HTTP_503" and error["detail"] == "个人数据暂时不可用。",
                ("personal contention", error["code"], error["detail"]),
            )
            check(set(error) == {"code", "detail", "requestId"} and error["requestId"], "safe read error")
        db.rollback()
    check(success(await peer.get(path)) == unpinned, "no write after busy failure")
    # Reopening the private file for another snapshot must recheck its
    # permissions even if the service already had a pooled connection.
    mode = personal.stat().st_mode & 0o777
    check(mode == 0o600, "private synthetic store")
    try:
        personal.chmod(0o640)
        h.lookups.clear()
        exposed = await c.patch("session-order", json=dict(pinned=False, targets=[entry | dict(revision=5)]))
        check(
            exposed.status_code == 503
            and exposed.json()["code"] == "HTTP_503"
            and exposed.json()["detail"] == "个人数据暂时不可用。",
            ("unsafe synthetic permissions", exposed.status_code),
        )
        check(len(h.lookups) == 1, "no extra catalog read on a storage error")
    finally:
        personal.chmod(mode)
    check(success(await peer.get(path)) == unpinned, "no write after a permission error")
    check(
        (await send(5, unpinned["data"] | dict(pins=[a, b, deleted]))).status_code == 409, "durable tombstone"
    )
    check(success(await peer.get(path)) == unpinned, "removed thread stays removed")
    account = h.account
    await t.switch("second-synthetic-owner")
    fresh = success(await peer.get(path))
    check(
        fresh["scope"] != initial["scope"]
        and not fresh["data"]["manualOrder"]
        and not fresh.get("manualRanks"),
        "account isolation",
    )
    await t.switch(account)
    restored = success(await peer.get(path))
    check(restored == unpinned | dict(epoch=t.epoch), "reconnect restores scoped preferences")
    # Pin both slots with synthetic negative lookups. The ordered write must
    # wait for handoff and revalidate the peer before touching the directory.
    pair = dict(pinned=False, targets=[entry | dict(revision=5, connectionEpoch=t.epoch)])
    async with h.hold("thread/list", [send(5, dict(pins=[str(uuid4())])) for _ in range(2)]) as jobs:
        h.pause = None
        full = await c.patch("session-order", json=pair)
        check(
            full.status_code == 429 and "retry-after" not in full.headers,
            ("write queue timeout", full.status_code),
        )
        h.lookups.clear()
        queued = asyncio.create_task(peer.patch("session-order", json=pair))
        await asyncio.sleep(0.12)
        check(not queued.done() and not h.lookups, "pending before handoff")
        check(success(await other.get("appearance"))["revision"] == 0, "other account remains responsive")
        with (
            closing(
                sqlite3.connect((personal.parent / "central.sqlite3").as_uri() + "?mode=rw", uri=True)
            ) as db,
            db,
        ):
            check(
                db.execute(
                    "UPDATE devices SET revoked_at=1 WHERE id=?", (peer.headers["X-RC-Device"],)
                ).rowcount
                == 1,
                "fixture device",
            )
    denied = await queued
    check(denied.status_code == 403, ("device recheck", denied.status_code))
    check(all(job.result().status_code == 409 for job in jobs), "synthetic unknown refs")
    check(all(archived for archived, _ in h.lookups), "queued revoke before membership")
    check(success(await c.get(path)) == restored, "no change after revoked write")
    check(not h.calls("thread/resume") and not h.calls("turn/start"), "no loading")


if __name__ == "__main__":
    main(Directory, verify)
