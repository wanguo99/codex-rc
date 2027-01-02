"""P5-11 F21-133. Check complete order receipts and live peer rereads across three targets."""

import asyncio
from uuid import UUID

from rust_diff import check
from rust_fixture import ENROLL, login, success
from test_rust_admission import Target
from test_rust_catalog_probe import PROBE
from test_rust_device_switch import device
from test_rust_order import OrderHost, read_views, rows, version
from test_rust_workspace_frames import count, first, main, profile, stream


def catalog(ids, archived=False):
    return PROBE | dict(limit=100, includedThreadIds=sorted(ids), archived=archived)


def check_native(hosts, phase, queries=None):
    # Enrollment and explicit reconnect each require a limit=1 catalog probe.
    # Check and reset every phase separately so a GET cannot mask a missing PATCH lookup.
    for index, host in enumerate(hosts):
        expected = (queries or {}).get(index, [])
        calls = host.calls("thread/list")
        check(len(calls) == len(expected), (phase, index, "catalog reads", len(calls), len(expected)))
        for params, wanted in zip(calls, expected, strict=True):
            if "includedThreadIds" in params:
                params = params | dict(includedThreadIds=sorted(params["includedThreadIds"]))
            check(params == wanted, (phase, index, "scoped catalog parameters"))
        allowed = {"account/read", "thread/loaded/list", "thread/list"}
        if expected == [PROBE]:
            allowed.update(("initialize", "initialized"))
        methods = {frame.get("method") for frame in host.frames}
        check(methods <= allowed and not host.loaded and not host.unexpected, (phase, index, "read-only RPC"))
        host.frames.clear()
        host.lookups.clear()


async def seed(owner, peer, hosts):
    views = []
    for index, host in enumerate(hosts):
        link = success(await owner.post(ENROLL, json=host.enrollment(False)))
        check(link["state"] == "online", ("enrollment", index))
        check_native(hosts, "enrollment", {index: [PROBE]})
        target = Target(owner, host, None, link)
        path = target.base + "/preferences"
        view = success(await peer.get(path))
        check(
            view["scope"]
            and view
            == dict(
                targetId=target.id,
                epoch=target.epoch,
                scope=view["scope"],
                revision=0,
                writable=True,
                data=dict(pins=[], manualOrder=[], seen={}),
            ),
            ("fresh preferences", index),
        )
        check_native(hosts, "initial GET")
        a, b, hidden = host.threads[:3]
        pin = host.threads[3 + index]
        for revision in range(1, index + 2):
            data = dict(
                pins=[pin],
                manualOrder=[a, hidden, b, pin],
                seen={a: f"{index + 1:012x}{revision:012x}", hidden: None},
            )
            saved = success(await owner.patch(path, json=dict(**version(view), data=data)))
            check(saved == view | dict(revision=revision, data=data), ("seed", index, revision))
            refs = data["manualOrder"]
            queries = [catalog(refs), catalog(refs, archived=True)] if revision == 1 else []
            check_native(hosts, "seed PATCH", {index: queries})
            view = saved
        if index == 2:
            # Reset only this live counter. Its durable revision must survive.
            await target.switch(host.account)
            check_native(hosts, "reconnect", {index: [PROBE]})
            view = view | dict(epoch=target.epoch)
        views.append(view)
    for key in ("targetId", "epoch", "scope"):
        check(len({v[key] for v in views}) == 3, ("distinct", key))
    check(await read_views(peer, views) == views, "peer sees all seeded preferences")
    check_native(hosts, "seed GET")
    return views


async def counters(ws, views):
    targets = await first(ws)
    check(set(targets) == {v["targetId"] for v in views}, "all three targets remain online")
    result = []
    for view in views:
        row = targets[view["targetId"]]
        check(set(row) == {"epoch", "revision", "catalogRevision", "preferencesRevision"}, "versions only")
        check(row["epoch"] == view["epoch"], "original generation")
        check(all(type(n) is int and n >= 0 for k, n in row.items() if k != "epoch"), "integer counters")
        result.append(row["preferencesRevision"])
    return result


async def changed(ws, views, before, expected):
    # A workbench may coalesce updates or publish an unrelated catalog tick.
    current = before
    async with asyncio.timeout(5):
        while current != expected:
            observed = await counters(ws, views)
            for i, value in enumerate(observed):
                check(current[i] <= value <= expected[i], ("unexpected preference notice", i, value))
            current = observed


async def exercise(owner, peer, hosts, state, central):
    check(device(owner) != device(peer), "independent devices")
    views = await seed(owner, peer, hosts)
    notices = [1, 2, 0]
    a, b, hidden = hosts[0].threads[:3]

    def item(index, positions):
        view = views[index]
        return dict(targetId=view["targetId"], **version(view), positions=positions)

    async def commit(writer, reader, *groups):
        # Keep expected sparse ranks independent of the submitted dense positions.
        request = []
        expected = []
        after = views.copy()
        signals = notices.copy()
        for index, positions, (rank_a, rank_hidden, rank_b) in groups:
            view = views[index]
            request.append(item(index, positions))
            order = [a, hidden, b] if rank_a < rank_b else [b, hidden, a]
            after[index] = view | dict(
                revision=view["revision"] + 1,
                manualRanks={a: rank_a, hidden: rank_hidden, b: rank_b},
                data=view["data"] | dict(manualOrder=order + view["data"]["pins"]),
            )
            expected.append(after[index])
            signals[index] += 1
        async with stream(reader, state) as ws:
            check(await counters(ws, views) == notices, "pre-commit snapshot")
            check_native(hosts, "open feed")
            reply = await writer.patch("session-order", json=dict(pinned=False, targets=request))
            check(reply.status_code == 200 and success(reply) == expected, "complete ordered receipt")
            check_native(hosts, "order PATCH", {i: [catalog(ids)] for i, ids, _ in groups})
            await changed(ws, views, notices, signals)
            check(await read_views(reader, views) == after, "peer reread triggered by live versions")
            check_native(hosts, "peer GET")
        await count(reader, 0)
        check(await read_views(writer, views) == after, "writer sees the same committed views")
        check_native(hosts, "writer GET")
        views[:] = after
        notices[:] = signals
        print("HTTP 200 revision", [v["revision"] for v in views], "preferencesRevision", notices)

    # Target order 2, 0, 1 differs from both enrollment and first visible rank.
    await commit(
        owner,
        peer,
        (2, {a: 3, hidden: 5, b: 7}, (3, 5, 7)),
        (0, {a: 0, hidden: 2, b: 6}, (0, 2, 6)),
        (1, {a: 8, hidden: 4, b: 1}, (8, 4, 1)),
    )
    # Reverse the request, exchanging only slots 0, 1, 3, 6, 7 and 8.
    await commit(
        peer,
        owner,
        (1, {a: 2, b: 5}, (3, 4, 8)),
        (0, {a: 3, b: 1}, (6, 2, 1)),
        (2, {a: 4, b: 0}, (7, 5, 0)),
    )
    old = views[0]["revision"]
    await commit(owner, peer, (2, {a: 1, b: 2}, (1, 5, 6)), (0, {a: 0, b: 3}, (0, 2, 7)))

    # Only the last item is stale. The first target passes its catalog check.
    before = rows(central)
    stale = [item(2, {a: 0}), item(0, {a: 1}) | dict(revision=old)]
    async with stream(owner, state) as ws:
        check(await counters(ws, views) == notices, "pre-conflict snapshot")
        check_native(hosts, "pre-conflict feed")
        response = await peer.patch("session-order", json=dict(pinned=False, targets=stale))
        check_native(hosts, "stale PATCH", {2: [catalog([a])]})
    await count(owner, 0)
    error = response.json()
    check(
        response.status_code == 409
        and set(error) == {"code", "detail", "requestId"}
        and error["code"] == "HTTP_409"
        and error["detail"] == "其他设备已更新偏好，请刷新后重试。"
        and UUID(error["requestId"]).version == 4,
        "stale last target rejected",
    )
    check(rows(central) == before, "no partial write")
    check(await read_views(owner, views) == views, "owner unchanged")
    check(await read_views(peer, views) == views, "peer unchanged")
    # Reopen the feed to sample all counters even if a wake was coalesced.
    async with stream(owner, state) as ws:
        check(await counters(ws, views) == notices, "no increment after conflict")
    check_native(hosts, "post-conflict GET and feed")
    print("HTTP 409 unchanged preferencesRevision", notices)


async def receipts(root, binary, dist, port):
    async with (
        OrderHost(root / "a").listen() as left,
        OrderHost(root / "b").listen() as middle,
        OrderHost(root / "c").listen() as right,
    ):
        hosts = left, middle, right
        for index, host in enumerate(hosts):
            host.account = f"synthetic-{index}"
            host.threads, host.saved = left.threads.copy(), left.saved.copy()
        (root / "known_hosts").write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        async with (
            profile(root, binary, dist, port) as (owner, password, url, state, central),
            login(url, state, password) as peer,
        ):
            await exercise(owner, peer, hosts, state, central)


if __name__ == "__main__":
    main(__doc__, dict(receipts=receipts))
