"""P5-12 F09-069/082, F21-030. Filtered Chromium drags and rejected cross-tier drops."""

import asyncio
from functools import partial
import json
from pathlib import Path
from uuid import uuid4

import httpx

from rust_contract import validate
from rust_diff import check, db_snapshot
from rust_fixture import ENROLL, SAVED, login, success
from test_rust_chat_controls import READS
from test_rust_order import read_views, revisions, version
from test_rust_order_receipts import catalog
from test_rust_order_sync import USER, HistoryHost
from test_rust_roles import create
from test_rust_workspace_frames import main, profile


# Both accounts carry the same six raw IDs. Search hides a slot between the two
# moving rows, leaving a third visible peer and two rows in the other tier.
HIDDEN, SECOND, THIRD, OTHER, LAST = (str(uuid4()) for _ in range(5))
ROWS = [SAVED, HIDDEN, SECOND, THIRD, OTHER, LAST]
TITLES = dict(zip(ROWS, ["match 1", "hidden", "match 2", "match 3", "match 4", "match 5"], strict=True))


class FilterHost(HistoryHost):
    def __init__(self, root, name):
        super().__init__(root, name)
        self.saved = set(ROWS)

    def meta(self, thread):
        return super().meta(thread) | dict(name=f"{self.account} {TITLES[thread]}")

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params["archived"]:
            check(params["currentAccountOnly"] and params["includedThreadIds"], "pin lookup")
            return dict(data=[])
        result = await super().rpc(ws, method, params)
        if method == "thread/list" and params.get("searchTerm"):
            term = params["searchTerm"].lower()
            result["data"] = [row for row in result["data"] if term in row["name"].lower()]
        return result


async def seed(owner, hosts, pinned):
    links = [
        success(await owner.post(ENROLL, json=h.enrollment(False) | dict(label=h.account))) for h in hosts
    ]
    views = await read_views(owner, links)
    check(all(v["writable"] and v["scope"] and v["revision"] == 0 for v in views), "fresh preferences")
    for key in ("targetId", "scope"):
        check(len({v[key] for v in views}) == 2, ("distinct accounts", key))
    pins = ROWS[:4] if pinned else ROWS[4:]
    for i, view in enumerate(views):
        data = dict(pins=pins, manualOrder=[], seen={HIDDEN: str(i + 1) * 24})
        path = f"targets/{view['targetId']}/preferences"
        views[i] = success(await owner.patch(path, json=dict(**version(view), data=data)))
        check(views[i] == view | dict(revision=1, data=data), "seed pins and hidden read marker")

    # Allocate alternating slots through the real API before observing browser writes.
    for tier, threads in ((pinned, ROWS[:4]), (not pinned, ROWS[4:])):
        targets = [
            dict(
                targetId=v["targetId"],
                **version(v),
                positions={thread: 2 * n + i for n, thread in enumerate(threads)},
            )
            for i, v in enumerate(views)
        ]
        views = success(await owner.patch("session-order", json=dict(pinned=tier, targets=targets)))
    for i, view in enumerate(views):
        check(
            view["manualRanks"] == {thread: 2 * n + i for n, thread in enumerate(ROWS)}
            and view["data"] == dict(pins=pins, manualOrder=ROWS, seen={HIDDEN: str(i + 1) * 24})
            and view["revision"] == 3,
            "interleaved ranks in both tiers",
        )
    check(await read_views(owner, links) == views, "initial durable ranks")
    return views


async def browser(dist, url, password, hosts, views, touch):
    script = Path(__file__).with_name("rust_order_filter.mjs").resolve()
    titles = {
        view["targetId"]: {thread: host.meta(thread)["name"] for thread in ROWS}
        for host, view in zip(hosts, views, strict=True)
    }
    params = dict(
        origin=url, user=USER, password=password, views=views, threads=ROWS, titles=titles, touch=touch
    )
    process = await asyncio.create_subprocess_exec(
        "node", str(script), cwd=dist.parent, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(json.dumps(params).encode()), 75)
        check(process.returncode == 0, "Chromium filtered ordering")
        receipt = json.loads(output)
        request = httpx.Request("PATCH", url + "/api/v2/session-order")
        validate(httpx.Response(200, json=receipt, request=request))
        return receipt
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def filtered(root, binary, dist, port, *, touch=False):
    check(port not in (7002, 8001), "reserved port")
    async with FilterHost(root, "alpha").listen() as left, FilterHost(root, "beta").listen() as right:
        hosts = left, right
        check(all(h.port not in (7002, 8001) for h in hosts), "reserved SSH port")
        (root / "known_hosts").write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        async with profile(root, binary, dist, port) as (admin, _, url, state, central):
            landing = await admin.get(url + "/login")
            check(
                landing.status_code == 200 and landing.content == (dist / "index.html").read_bytes(),
                "stock workbench build",
            )
            _, password = await create(admin, url, state, USER)
            async with login(url, state, password, USER) as owner:
                views = await seed(owner, hosts, pinned=touch)
                baseline = await revisions(owner, state, views)
                starts = [len(host.calls("thread/list")) for host in hosts]
                receipt = await browser(dist, url, password, hosts, views, touch)
                # Mouse moves alpha's ordinary rows. Touch moves beta's pinned rows.
                i = 1 if touch else 0
                view = views[i]
                expected = views.copy()
                expected[i] = view | dict(
                    revision=4,
                    manualRanks=view["manualRanks"] | {SECOND: i, SAVED: i + 4},
                    data=view["data"] | dict(manualOrder=[SECOND, HIDDEN, SAVED, THIRD, OTHER, LAST]),
                )
                check(receipt == [expected[i]], "complete single-target receipt with sparse ranks")
                check(await read_views(owner, views) == expected, "hidden, opposite and other account slots")
                baseline[i] += 1
                check(await revisions(owner, state, views) == baseline, "only the filtered target notified")
                snapshot = db_snapshot(central)
                check(snapshot["operations"] == 0 and snapshot["orderRevision"] == 7, "one browser save")
        for index, host in enumerate(hosts):
            # Exclude setup and per-row clock reads. Only the selected target
            # should need a batch membership check for the three visible peers.
            batches = [
                p | dict(includedThreadIds=sorted(p["includedThreadIds"]))
                for p in host.calls("thread/list")[starts[index] :]
                if len(p.get("includedThreadIds", [])) > 1
            ]
            wanted = [catalog([SAVED, SECOND, THIRD])] if index == i else []
            check(batches == wanted, ("filtered directory check", index, len(batches)))
            methods = {frame.get("method") for frame in host.frames}
            check(methods <= READS and "thread/list" in methods, ("catalog reads only", methods - READS))
            check(not host.responses and not host.unexpected and not host.loaded, "history never resumed")
            check(host.saved == set(ROWS) and len(host.auth) == 1, "unchanged history and SSH connection")


if __name__ == "__main__":
    main(__doc__, dict(mouse=filtered, touch=partial(filtered, touch=True)))
