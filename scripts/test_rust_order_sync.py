"""P5-11 F21-133, F09-069/078. Two Chromium devices ordering same-ID history across SSH targets."""

import asyncio
from functools import partial
import json
from pathlib import Path

import httpx

from rust_contract import validate
from rust_diff import ROOT, check, db_snapshot
from rust_fixture import ENROLL, SAVED, login, success
from test_rust_chat_controls import READS
from test_rust_control import ControlFixture
from test_rust_order import read_views, revisions
from test_rust_roles import create
from test_rust_workspace_frames import main, profile

USER = "fixture-one"  # The unmodified browser-receipts driver signs in as this user.


class HistoryHost(ControlFixture):
    def __init__(self, root, name):
        super().__init__(root / name)
        self.account = name

    def meta(self, thread):
        return super().meta(thread) | dict(
            name=self.account, updatedAt=300 if self.account == "alpha" else 200
        )

    async def rpc(self, ws, method, params):
        check(method in READS, ("unexpected native RPC", method))
        if method == "account/rateLimits/read":
            return {"rateLimits": {}}
        return await super().rpc(ws, method, params)


async def browsers(dist, url, password, views, baseline, touch):
    script = ROOT / "frontend/tests/browser-receipts.mjs"
    params = dict(
        origin=url,
        password=password,
        target=views[0]["targetId"],
        otherTarget=views[1]["targetId"],
        thread=SAVED,
        scenario="order-sync",
    )
    if touch:
        # Playwright dragTo uses a mouse even in a context with hasTouch enabled.
        script = Path(__file__).with_name("rust_order_sync.mjs").resolve()
        params.update(views=views, baseline=baseline)
    proc = await asyncio.create_subprocess_exec(
        "node", str(script), cwd=dist.parent, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE
    )
    try:
        async with asyncio.timeout(75):
            proc.stdin.write(json.dumps(params).encode() + b"\n")
            await proc.stdin.drain()
            check(await proc.stdout.readline() == b"order-ready\n", "both workbenches ready")
            output, _ = await proc.communicate(b"order-start\n")
            check(proc.returncode == 0, "Chromium order synchronization")
            if touch:
                receipts = json.loads(output)
                check(len(receipts) == 2, "two browser receipts")
                for saved in receipts:
                    request = httpx.Request("PATCH", url + "/api/v2/session-order")
                    validate(httpx.Response(200, json=saved, request=request))
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def sync(root, binary, dist, port, *, touch=False):
    check(port not in (7002, 8001), "reserved port")
    async with HistoryHost(root, "alpha").listen() as left, HistoryHost(root, "beta").listen() as right:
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
                links = [
                    success(await owner.post(ENROLL, json=h.enrollment(False) | dict(label=h.account)))
                    for h in hosts
                ]
                views = await read_views(owner, links)
                check(
                    len({v["targetId"] for v in views}) == len({v["scope"] for v in views}) == 2,
                    "distinct target and account scopes",
                )
                check(all(v["scope"] and v["writable"] and not v["revision"] for v in views), "fresh views")
                baseline = await revisions(owner, state, views)
                await browsers(dist, url, password, views, baseline, touch)
                saved = await read_views(owner, views)
                for rank, initial in enumerate(views):
                    expected = dict(
                        initial,
                        revision=2,
                        manualRanks={SAVED: rank},
                        data=initial["data"] | dict(manualOrder=[SAVED]),
                    )
                    check(saved[rank] == expected, "both orders persisted in the original scopes")
                check(await revisions(owner, state, views) == [n + 2 for n in baseline], "two notices each")
                snapshot = db_snapshot(central)
                check(snapshot["operations"] == 0 and snapshot["orderRevision"] == 4, "only two paired saves")
        for host in hosts:
            methods = {frame.get("method") for frame in host.frames}
            check(methods <= READS and "thread/list" in methods, ("catalog reads only", methods - READS))
            check(not host.responses and not host.unexpected and not host.loaded, "history never resumed")
            check(host.saved == {SAVED} and len(host.auth) == 1, "unchanged history and SSH connection")


if __name__ == "__main__":
    main(__doc__, dict(sync=sync, touch=partial(sync, touch=True)))
