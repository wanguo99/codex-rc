"""023 synthetic owner grant loss and a real service RPC deadline, with Web login kept valid."""

import asyncio
from contextlib import closing
from functools import partial
from hashlib import sha256
from pathlib import Path
import socket
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import monotonic

FIXTURES = {
    "scripts/test_rust_connection_retire.py": "ac1bf2642affa259532d1f39d7c6ac9a188f08e451abd83b19d65b267e617ae1",
    "scripts/test_rust_reads.py": "1ecbbf9cca6e9394796e9543afeb74f2d3ab3550f79fcc6c9b1d3991220e3316",
}


def revoke(root, ident, user):
    # Fixture only. No database path supplied by the caller or environment.
    assert Path.cwd() == Path("/lab") and root.parent == Path("/r")
    path = root / "state/central.sqlite3"
    assert path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        grant = """SELECT g.role,b.enabled,t.status FROM target_grants g
                   JOIN targets t ON t.id=g.target_id AND g.workspace_id=t.workspace_id
                   JOIN approved_bindings b ON b.target_id=g.target_id AND b.user_id=g.user_id
                   WHERE g.target_id=? AND g.user_id=?"""
        with db:
            prior = db.execute(grant, (ident, user)).fetchall()
            assert len(prior) == 1 and prior[0][:2] == ("owner", 1) and prior[0][2] != "disabled"
            changed = db.execute(
                "UPDATE target_grants SET role='read' WHERE target_id=? AND user_id=? AND role='owner'",
                (ident, user),
            )
            assert changed.rowcount == 1
        assert db.execute(grant, (ident, user)).fetchall() == [("read", 1, prior[0][2])]


def reply(response):
    from quota_service_023_probe import blocked

    value = response.json()
    code = value.get("code")
    assert code in {
        None,
        "STALE_SCOPE",
        "TARGET_READ_UNAVAILABLE",
        "HTTP_409",
        "HTTP_503",
        "AUTH_REQUIRED",
        "SESSION_REQUIRED",
        "HTTP_401",
        "HTTP_403",
        "FORBIDDEN",
        "SERVICE_UNAVAILABLE",
        "HTTP_404",
    }
    return dict(
        status=response.status_code,
        code=code,
        hidden=blocked(response),
        envelope=set(value) == {"code", "detail", "requestId"} and bool(value.get("requestId")),
        stub="x-rc-stub" in response.headers,
    )


async def verify(root, target, peer, _admin, user):
    from quota_service_023_probe import LIMITS, accepted, record, success
    from websockets.exceptions import ConnectionClosed

    host = target.host
    path = target.base + "/limits"
    account = host.account

    async def session():
        value = success(await peer.get("auth/session"))
        assert value["user"]["id"] == user and value["deviceId"] == peer.headers["X-RC-Device"]
        assert account == host.account
        return value["user"], value["deviceId"], value["workspace"]

    async def online():
        state = success(await peer.get(target.base + "/status"))
        return state["state"] == "online" and state["connectionEpoch"] == target.epoch

    initial = await session()
    assert await online() and len(host.auth) == 1
    start = monotonic()
    # Follow the existing 26 s observer for the real, shorter service deadline.
    async with host.hold(LIMITS, [peer.get(path, timeout=26)]) as tasks:
        assert not tasks[0].done() and len(host.held) == 1 and len(host.calls(LIMITS)) == 1
        late, frame = host.held.pop()
        failed = await tasks[0]
        elapsed = round((monotonic() - start) * 1000)
        current = await online()
        try:
            await late.send(frame)
            sent = True
        except ConnectionClosed:
            sent = False
    record(
        "timeout",
        **reply(failed),
        elapsedMs=elapsed,
        native=len(host.calls(LIMITS)),
        loginStable=await session() == initial,
        onlineSameEpoch=current,
        sentLate=sent,
    )
    host.sample = 2
    value = accepted(await peer.get(path))
    record(
        "recovery",
        native=len(host.calls(LIMITS)),
        loginStable=await session() == initial,
        onlineSameEpoch=await online(),
        fresh=value["available"] and [r["id"] for r in value["items"]] == ["legacy"],
        authentications=len(host.auth),
    )

    # Independent cold read in a new connection for the same authorized native account.
    await target.switch(account)
    host.sample = 1
    assert await online() and await session() == initial
    async with host.hold(LIMITS, [peer.get(path)]) as tasks:
        ws, frame = host.held.pop()
        assert not tasks[0].done() and len(host.calls(LIMITS)) == 3
        revoke(root, target.id, user)
        try:
            await ws.send(frame)
            sent = True
        except ConnectionClosed:
            sent = False
    record(
        "owner-lost",
        **reply(tasks[0].result()),
        native=len(host.calls(LIMITS)),
        loginStable=await session() == initial,
        bindingEnabled=True,
        ownerRemoved=True,
        sentLate=sent,
    )
    repeat = await peer.get(path)
    record("repeat", **reply(repeat), native=len(host.calls(LIMITS)), loginStable=await session() == initial)
    assert not host.responses and not host.unexpected
    assert not any(
        host.calls(method)
        for method in ("turn/start", "turn/steer", "thread/resume", "thread/settings/update")
    )
    record("complete", native=len(host.calls(LIMITS)), writes=0)


def inside(group):
    import quota_service_023_probe as probe

    assert {n for _, n in socket.if_nameindex()} == {"lo"} and (Path("/rc") / group).is_file()
    assert all(sha256(Path(k).read_bytes()).hexdigest() == v for k, v in FIXTURES.items())
    with TemporaryDirectory() as tmp, probe.private_environment(Path(tmp)):
        root = Path(tmp).resolve(strict=True)
        assert root.parent == Path("/r")
        probe.verify = partial(verify, root)
        asyncio.run(probe.run(root, group))
    probe.finish()


if __name__ == "__main__":
    if Path.cwd() == Path("/lab") and sys.argv[1:] in (["B"], ["D"]) and __debug__:
        inside(sys.argv[1])
    else:
        from candidate_controls import bound
        from quota_service_023_revoke import outside

        raise SystemExit(bound(outside, __file__=__file__)())
