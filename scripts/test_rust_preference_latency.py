"""Two devices share a preference proof even while the synthetic quota reply is withheld."""

import asyncio
from inspect import signature
import re
import select

from codex_rc.server.preferences import PreferenceService
from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import PRIVATE, main
from test_rust_usage import LIMITS, Fixture

ACCOUNT = "account/read"


async def shared_view(t, peer, path):
    a, b = map(success, await asyncio.gather(t.client.get(path), peer.get(path)))
    check(a == b == success(await peer.get(path)), "two devices and cached reread")
    check(a["targetId"] == t.id and a["epoch"] == t.epoch and a["scope"] and a["writable"], "scope")
    return a


async def blocked_quota(t, peer, path):
    h = t.host
    async with h.hold(LIMITS, [t.client.get(t.base + "/limits")]) as quota:
        # Count between the quota endpoint's own before/after identity probes.
        before = len(h.calls(ACCOUNT))
        h.pause = ACCOUNT
        async with asyncio.timeout(2), asyncio.TaskGroup() as tasks:
            view = tasks.create_task(shared_view(t, peer, path))
            while len(h.held) < 2:
                check(not view.done(), "cold preference lookup required")
                await asyncio.sleep(0.01)
            # Leave the first reply pending while the other device joins it.
            await asyncio.sleep(0.1)
            check(len(h.held) == 2 and not view.done(), "one quota and one identity in flight")
            h.pause = None
            ws, reply = h.held.pop()
            await ws.send(reply)
        check(not quota[0].done(), "preferences must finish before quota")
        check(len(h.calls(ACCOUNT)) == before + 1, "one actual account/read including cached reread")
    check(success(quota[0].result())["available"] and len(h.calls(LIMITS)) == 1, "quota completed once")
    return view.result()


def check_log(pipe, private):
    # The fixture owns this child's stderr. Never echo raw diagnostics on failure.
    data = bytearray()
    while select.select([pipe], [], [], 0)[0]:
        chunk = pipe.read1(8192)
        if not chunk:
            break
        data.extend(chunk)
    check(all(value.encode() not in data for value in private), "private preference data in stderr")
    lines = [line for line in data.splitlines() if b"Slow preference GET" in line]
    check(len(lines) == 1, "one slow log across both devices")
    match = re.fullmatch(rb"Slow preference GET queue_ms=(\d+) account_ms=(\d+) total_ms=(\d+)", lines[0])
    check(match, "only timing fields allowed")
    queue, account, total = map(int, match.groups())
    check(account >= 2000 and queue + account <= total + 1, "slow identity timing")


async def verify(t, peer, outsider):
    c, h = t.client, t.host
    path = t.base + "/preferences"
    devices = [client.headers["X-RC-Device"] for client in (c, peer)]
    check(devices[0] != devices[1], "separate devices")
    check((await outsider.get(path)).status_code in (403, 404), "private target")
    # The frozen Python reference predates the separate identity lock. A
    # pinned main reference with the new GET timing API runs the full race.
    if not h.is_rust and "queued_at" not in signature(PreferenceService.read).parameters:
        await shared_view(t, peer, path)
        print("Legacy Python reference exercised shared preferences only")
        return

    success(await c.get(t.base + "/active-threads"))
    initial = await blocked_quota(t, peer, path)
    if not h.is_rust:
        return

    # A new connection has no cached private identity. Finish initial discovery
    # before delaying the RPC so the gate captures only preference traffic.
    await t.switch("synthetic-slow-account")
    success(await c.get(t.base + "/active-threads"))
    async with asyncio.TaskGroup() as tasks:
        async with h.hold(ACCOUNT, [c.get(path)]) as first:
            second = tasks.create_task(peer.get(path))
            await asyncio.sleep(2.25)
            check(not first[0].done() and not second.done() and len(h.held) == 1, "shared slow read")
    current = success(first[0].result())
    check(current == success(second.result()) and current["epoch"] == t.epoch, "peer scope")
    check(current["scope"] and current["scope"] != initial["scope"], "account isolation")
    check_log(
        h.service_child.stderr,
        [*devices, h.account, PRIVATE, t.id, t.epoch, initial["scope"], current["scope"], "Loopback fixture"],
    )


if __name__ == "__main__":
    main(Fixture, verify)
