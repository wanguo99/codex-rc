"""P5-04/06/07. Reverse target admission, rank ownership and bounded personal contention."""

import asyncio
from contextlib import closing
import json
import sqlite3

from rust_diff import check
from rust_fixture import ENROLL, login, success
from test_rust_admission import Target
from test_rust_preferences import Directory
from test_rust_workspace_frames import main, profile


def version(view):
    return dict(scope=view["scope"], revision=view["revision"], connectionEpoch=view["epoch"])


async def exercise(c, peer, left, right, central):
    hosts = (left, right)
    paths = []
    for h in hosts:
        target = success(await c.post(ENROLL, json=h.enrollment(False)))["targetId"]
        paths.append(f"targets/{target}/preferences")

    async def views():
        return [success(await peer.get(p)) for p in paths]

    a, b, keep = left.threads[:3]
    initial = await views()
    targets = [
        dict(**version(v), targetId=v["targetId"], positions={a: i, b: i + 2, keep: i + 4})
        for i, v in enumerate(initial)
    ]
    body = dict(targets=targets, pinned=False)
    for h in hosts:
        h.lookups.clear()
    for data in [dict(manualRanks={a: 3}), [[], [], {}], dict(pins=left.threads[:101])]:
        bad = await c.patch(paths[0], json=dict(**version(initial[0]), data=data))
        check(bad.status_code == 422, "malformed preference data")
    bad = body | dict(targets=[targets[0] | dict(manualRanks={a: 9}), targets[1]])
    check((await c.patch("session-order", json=bad)).status_code == 422, "client-supplied ranks")
    check(not any(h.lookups for h in hosts), "validation before native access")

    async with right.hold("thread/list", [c.patch("session-order", json=body)]) as jobs:
        ws, reply = right.held[0]
        error = dict(code=-32603, message="synthetic-private-error")
        right.held[0] = ws, json.dumps(dict(id=json.loads(reply)["id"], error=error))
    failed = jobs[0].result()
    check(
        failed.status_code == 503
        and failed.json()["code"] == "TARGET_READ_UNAVAILABLE"
        and error["message"] not in failed.text,
        "private RPC failure",
    )
    check(await views() == initial, "second target failure rolled back")

    def reserve(i):
        unknown = dict(**version(initial[i]), data=dict(pins=["synthetic-unknown"]))
        return hosts[i].hold("thread/list", [c.patch(paths[i], json=unknown)])

    # One slot remains available per target. Keeping the first while
    # acquiring the second would deadlock the two reverse-order requests.
    async with reserve(0) as first, reserve(1) as second:
        left.pause = right.pause = None
        pair = await asyncio.gather(
            c.patch("session-order", json=body),
            peer.patch("session-order", json=body | dict(targets=targets[::-1])),
        )
    check(all(t.result().status_code == 409 for t in first + second), "reserved readers did not write")
    check(sorted(r.status_code for r in pair) == [200, 409], "reverse orders have a single winner")
    x, y = await views()
    check(x["revision"] == y["revision"] == 1, "one revision per target")
    check(
        x["manualRanks"] == {a: 0, b: 2, keep: 4} and y["manualRanks"] == {a: 1, b: 3, keep: 5},
        "shared IDs stay scoped",
    )
    check(
        success(pair[0]) == [x, y] if pair[0].is_success else success(pair[1]) == [y, x],
        "response target order",
    )

    async def save(view, **change):
        return await c.patch(paths[0], json=dict(**version(view), data=view["data"] | change))

    left.lookups.clear()
    seen = success(await save(x, manualOrder=[], seen={a: "1" * 24}))
    check(seen["manualRanks"] == x["manualRanks"] and not left.lookups, "legacy edits preserve ranks")
    personal = central.with_name(central.name + ".personal.sqlite3")
    pins = [a, b] + left.threads[3:101]
    with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db:
        db.execute("BEGIN EXCLUSIVE")
        count = len(left.calls("account/read"))
        async with asyncio.TaskGroup() as tasks:
            task = tasks.create_task(save(seen, pins=pins))
            async with asyncio.timeout(4):
                while len(left.calls("account/read")) < count + 2:
                    check(not task.done(), "no early commit")
                    await asyncio.sleep(0.002)
            await asyncio.sleep(0.15)
            check(not task.done(), "second check released writer and is backing off")
            db.rollback()
        pinned = success(task.result())
        check(len(left.calls("account/read")) == count + 3, "three proofs on short lock")
        check(len(left.lookups) == 2 and pinned["revision"] == 3, "one catalog pair and one commit")
        check(pinned["data"]["pins"] == pins and pinned["manualRanks"] == {keep: 4}, "batch transition")
        db.execute("BEGIN EXCLUSIVE")
        count = len(left.calls("account/read"))
        exhausted = await save(pinned, pins=[left.threads[103]])
        check(
            exhausted.status_code == 503 and len(left.calls("account/read")) == count + 3,
            "three attempts only",
        )
        db.rollback()
    check(await views() == [pinned, y], "no replay after release")
    cleared = success(await save(pinned, pins=[]))
    check(cleared["manualRanks"] == {keep: 4} and cleared["revision"] == 4, "old ranks are not restored")
    check(await views() == [cleared, y], "peer and other target")
    check(
        not any(
            h.calls(method) for h in hosts for method in ("thread/resume", "turn/start", "thread/delete")
        ),
        "no native side effects",
    )

    def item(view, positions):
        return dict(targetId=view["targetId"], **version(view), positions=positions)

    def reorder(*items):
        return c.patch("session-order", json=dict(pinned=False, targets=list(items)))

    x, y = success(await reorder(item(cleared, {a: 0, b: 1}), item(y, {a: 2, b: 3})))
    check(
        x["manualRanks"] == {a: 1, b: 3, keep: 4} and y["manualRanks"] == {a: 6, b: 7, keep: 5},
        "reuse before allocation",
    )
    x, y = success(await reorder(item(x, {a: 1}), item(y, {a: 0})))
    check(
        x["manualRanks"] == {a: 6, b: 3, keep: 4} and y["manualRanks"] == {a: 1, b: 7, keep: 5},
        "filtered exchange",
    )
    (x,) = success(await reorder(item(x, {a: 0, b: 1})))
    check(x["manualRanks"] == {a: 3, b: 6, keep: 4} and await views() == [x, y], "single target subset")

    async def refused(*items, detail, tier=False):
        response = await c.patch("session-order", json=dict(pinned=tier, targets=list(items)))
        check(
            (response.status_code, response.json()["code"], response.json()["detail"])
            == (409, "HTTP_409", detail),
            (detail, response.status_code),
        )
        check(await views() == [x, y], "no partial order")

    outside = "部分会话不在当前账户的授权目录中。"
    right.threads[0], right.threads[-1] = right.threads[-1], right.threads[0]
    right.lookups.clear()
    await refused(item(x, {a: 0}), item(y, {a: 1}), detail=outside)
    check(right.lookups == [(False, [a])], "ranked archived row rechecked")
    right.threads[0], right.threads[-1] = right.threads[-1], right.threads[0]
    original = right.meta
    for fields in [
        dict(ephemeral=True),
        dict(parentThreadId=b),
        dict(attachedToThreadId=b),
        dict(source={"subAgent": "review"}),
    ]:
        right.meta = lambda thread, patch=fields: original(thread) | (patch if thread == a else {})
        await refused(item(x, {b: 0}), item(y, {a: 1}), detail=outside)
    right.meta = original
    old = x
    x = success(await save(x, pins=[keep]))
    await refused(item(old, {keep: 0}), item(y, {keep: 1}), detail="其他设备已更新偏好，请刷新后重试。")
    for tier in [False, True]:
        await refused(
            item(x, {keep: 0}), item(y, {keep: 1}), tier=tier, detail="会话置顶状态已变化，请刷新。"
        )
    y = success(await peer.patch(paths[1], json=dict(**version(y), data=y["data"] | dict(pins=[keep]))))
    x, y = success(
        await c.patch(
            "session-order", json=dict(pinned=True, targets=[item(x, {keep: 1}), item(y, {keep: 0})])
        )
    )
    check(
        x["manualRanks"] == {a: 3, b: 6, keep: 9} and y["manualRanks"] == {a: 1, b: 7, keep: 8},
        "pinned partition",
    )
    added = right.threads[205]
    (y,) = success(await reorder(item(y, {a: 0, added: 1})))
    check(y["manualRanks"][added] == 10 and await views() == [x, y], "other target has global maximum")
    x = success(await save(x, manualOrder=[a, keep]))
    x, y = success(await reorder(item(x, {b: 0, a: 2}), item(y, {a: 1})))
    check(x["data"]["manualOrder"] == [b, keep, a] and await views() == [x, y], "legacy hidden slot")
    doc = y["data"] | dict(manualRanks=y["manualRanks"])
    for field in ("manualRanks", "manualOrder"):
        for size in (2000, 1999):
            hidden = {f"h{i}": 100 + i for i in range(size - len(doc[field]))}
            seeded = doc[field] | hidden if field == "manualRanks" else doc[field] + list(hidden)
            with closing(sqlite3.connect(central.as_uri() + "?mode=rw", uri=True)) as db, db:
                db.execute(
                    "UPDATE central_preferences SET data=? WHERE target_id=? AND account_scope=?",
                    (json.dumps(doc | {field: seeded}), y["targetId"], y["scope"]),
                )
            x, y = await views()
            positions = item(x, {a: 0}), item(y, {right.threads[207]: 1})
            if size == 2000:
                right.lookups.clear()
                await refused(*positions, detail="已超出会话手动排序上限。")
                check(not right.lookups, "capacity before directory")
            else:
                x, y = success(await reorder(*positions))
                actual = y["manualRanks"] if field == "manualRanks" else y["data"][field]
                check(
                    len(actual) == 2000 and set(seeded) <= set(actual) and await views() == [x, y],
                    "hidden capacity",
                )
    with closing(sqlite3.connect(central.as_uri() + "?mode=rw", uri=True)) as db, db:
        row = db.execute(
            "SELECT data FROM central_preferences WHERE target_id=?", (y["targetId"],)
        ).fetchone()
        doc = json.loads(row[0])
        doc["manualRanks"][added] = 2**53 - 1
        db.execute(
            "UPDATE central_preferences SET data=? WHERE target_id=?", (json.dumps(doc), y["targetId"])
        )
    y["manualRanks"][added] = 2**53 - 1
    await refused(item(x, {a: 0, left.threads[206]: 1}), detail="已超出会话手动排序上限。")
    check(
        not any(
            h.calls(method)
            for h in hosts
            for method in ("thread/resume", "turn/start", "thread/delete", "thread/archive")
        ),
        "ordering is catalog-only",
    )
    one, two = item(x, {a: 0}), item(y, {a: 1})
    check(
        (await reorder(one | dict(scope=y["scope"]), two | dict(scope=x["scope"]))).status_code == 409
        and await views() == [x, y],
        "swapped scopes",
    )
    owner = success(await c.get("auth/session"))
    key = y["targetId"], y["scope"], a
    with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True, isolation_level=None)) as db:
        for pending in (0, 1):
            db.execute(
                "INSERT INTO thread_deletions VALUES(?,?,?,?,?,?,?)",
                (*key, owner["workspace"]["id"], owner["user"]["id"], y["epoch"], pending),
            )
            r = await reorder(one, two)
            check(
                r.status_code == 409
                and r.json()["code"] == "STALE_SCOPE"
                and r.json()["detail"] == "会话已删除，请刷新。"
                and await views() == [x, y],
                "ranked tombstone",
            )
            db.execute("DELETE FROM thread_deletions WHERE target=? AND scope=? AND thread=?", key)
    with closing(sqlite3.connect(central.as_uri() + "?mode=ro", uri=True)) as db:

        def snapshot():
            return db.execute("SELECT * FROM central_preferences ORDER BY target_id,account_scope").fetchall()

        before = snapshot()
        async with left.hold("thread/list", [reorder(two, one)]) as jobs:
            n = len(right.calls("account/read"))
            right.account = "changed-account"
        r = jobs[0].result()
        check(
            r.status_code == 409
            and r.json()["code"] == "STALE_SCOPE"
            and r.json()["detail"] == "账户作用域已变化。"
            and len(right.calls("account/read")) > n
            and snapshot() == before,
            ("first account changed", r.status_code, r.json().get("detail")),
        )
        check(
            (await reorder(one, two)).status_code == 409
            and success(await peer.get(paths[0])) == x
            and snapshot() == before,
            "cached scope cannot authorize second target",
        )
    t = Target(c, left, None, one)
    await t.switch("other-account")
    fresh = success(await peer.get(paths[0]))
    check(
        fresh["scope"] != x["scope"]
        and fresh["revision"] == 0
        and not fresh.get("manualRanks")
        and not fresh["data"]["manualOrder"],
        "new account isolation",
    )


async def order(root, binary, dist, port):
    async with Directory(root / "a").listen() as left, Directory(root / "b").listen() as right:
        (root / "known_hosts").write_bytes(
            b"".join((h.root / "known_hosts").read_bytes() for h in (left, right))
        )
        right.threads, right.saved = left.threads.copy(), left.saved.copy()
        async with (
            profile(root, binary, dist, port) as (c, password, url, state, central),
            login(url, state, password) as peer,
        ):
            await exercise(c, peer, left, right, central)


if __name__ == "__main__":
    main(__doc__, dict(order=order))
