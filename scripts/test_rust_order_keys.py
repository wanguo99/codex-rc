"""P5-12 F21-031, F09-069. Keyboard ordering of identically titled history in stock Chromium."""

import asyncio
from contextlib import AsyncExitStack
from functools import partial
import json
from pathlib import Path
from uuid import uuid4

import httpx

from rust_contract import validate
from rust_diff import check, db_snapshot
from rust_fixture import ENROLL, SAVED, login, success
from test_rust_chat_controls import READS
from test_rust_order import read_views, revisions
from test_rust_order_sync import USER, HistoryHost
from test_rust_roles import create
from test_rust_workspace_frames import main, profile

TITLE = "Keyboard fixture"


class KeyHistory(HistoryHost):
    def meta(self, thread):
        # Make the automatic order independent of random IDs and catalog arrival order.
        stamp = 300 if self.account == "alpha" and thread == SAVED else 200
        return super().meta(thread) | dict(name=TITLE, recencyAt=stamp, updatedAt=stamp)


async def browser(dist, url, password, views, threads):
    script = Path(__file__).with_name("rust_order_keys.mjs").resolve()
    params = dict(origin=url, username=USER, password=password, views=views, threads=threads, title=TITLE)
    proc = await asyncio.create_subprocess_exec(
        "node", str(script), cwd=dist.parent, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE
    )
    try:
        async with asyncio.timeout(75):
            output, _ = await proc.communicate(json.dumps(params).encode())
        check(proc.returncode == 0, "Chromium keyboard ordering")
        receipts = json.loads(output)
        for saved in receipts:
            request = httpx.Request("PATCH", url + "/api/v2/session-order")
            validate(httpx.Response(200, json=saved, request=request))
        return len(receipts)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def keys(root, binary, dist, port, *, single=False):
    check(port not in (7002, 8001), "reserved port")
    threads = [SAVED, str(uuid4()) if single else SAVED]
    names = ("alpha",) if single else ("alpha", "beta")
    async with AsyncExitStack() as stack:
        hosts = [await stack.enter_async_context(KeyHistory(root, name).listen()) for name in names]
        if single:
            hosts[0].saved.add(threads[1])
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
                links = [
                    success(await owner.post(ENROLL, json=h.enrollment(False) | dict(label=h.account)))
                    for h in hosts
                ]
                views = await read_views(owner, links)
                for field in ("targetId", "scope"):
                    check(len({v[field] for v in views}) == len(hosts), ("distinct", field))
                check(all(v["scope"] and v["writable"] and not v["revision"] for v in views), "fresh views")
                baseline = await revisions(owner, state, views)
                moves = await browser(dist, url, password, views, threads)
                check(moves == (1 if single else 2), "one single-target save or two cross-account moves")
                saved = await read_views(owner, views)
                for rank, initial in enumerate(views):
                    ranks = {threads[1]: 0, SAVED: 1} if single else {SAVED: rank}
                    expected = dict(
                        initial,
                        revision=moves,
                        manualRanks=ranks,
                        data=initial["data"] | dict(manualOrder=list(ranks)),
                    )
                    check(saved[rank] == expected, "independent device reads the final order")
                check(await revisions(owner, state, views) == [n + moves for n in baseline], "notices")
                snapshot = db_snapshot(central)
                check(snapshot["operations"] == 0, "no native operations")
                check(snapshot["orderRevision"] == moves * len(hosts), "exact preference revisions")
        for host in hosts:
            methods = {frame.get("method") for frame in host.frames}
            check(methods <= READS and "thread/list" in methods, ("read-only RPC", methods - READS))
            check(not host.responses and not host.unexpected and not host.loaded, "no answers or resume")
            check(host.saved == set(threads) and len(host.auth) == 1, "unchanged history and connection")


if __name__ == "__main__":
    main(__doc__, dict(cross=keys, single=partial(keys, single=True)))
