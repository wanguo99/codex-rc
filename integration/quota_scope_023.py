"""INT-100 controls. Change the target epoch or cut the synthetic transport, retaining Web login."""

import asyncio
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory


async def verify(target, peer, _admin, _user):
    from quota_service_023_probe import LIMITS, accepted, blocked, record, success
    from websockets.exceptions import ConnectionClosed

    host = target.host
    path = target.base + "/limits"
    account = host.account

    async def session():
        view = success(await peer.get("auth/session"))
        assert view["deviceId"] == peer.headers["X-RC-Device"]
        return view["user"], view["deviceId"], view["workspace"]

    original = await session()

    async def status():
        return success(await peer.get(target.base + "/status"))

    async def hold(case, count):
        online = await status()
        old_epoch = target.epoch
        assert online["state"] == "online" and online["connectionEpoch"] == old_epoch
        assert await session() == original and host.account == account
        async with host.hold(LIMITS, [peer.get(path)]) as tasks:
            ws, frame = host.held.pop()
            assert not tasks[0].done() and len(host.calls(LIMITS)) == count
            if case == "epoch":
                await target.switch(account)
                pending = not tasks[0].done()
                try:
                    await ws.send(frame)
                    sent = True
                except ConnectionClosed:
                    sent = False
            else:
                # Only drop the lab's matching synthetic native connection.
                ws.transport.abort()
                sent = pending = None
        response = tasks[0].result()
        value = response.json()
        assert value.get("code") in {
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
        assert set(value) == {"detail", "code", "requestId"}
        assert blocked(response) and "x-rc-stub" not in response.headers
        assert await session() == original and host.account == account
        state = await status()
        if case == "epoch":
            assert state["state"] == "online" and state["connectionEpoch"] == target.epoch != old_epoch
        assert len(host.calls(LIMITS)) == count
        record(
            case,
            status=response.status_code,
            code=value["code"],
            requestIdPresent=bool(value["requestId"]),
            sessionStable=True,
            nativeAccountStable=True,
            hidden=True,
            native=count,
            onlineAfter=state["state"] == "online",
            sameEpochAfter=state.get("connectionEpoch") == old_epoch,
            pendingAfterReconnect=pending,
            socketAccepted=sent,
        )

    await hold("epoch", 1)
    host.sample = 2
    first = accepted(await peer.get(path))
    assert first["available"] and [i["id"] for i in first["items"]] == ["legacy"]
    assert len(host.calls(LIMITS)) == 2 and await session() == original
    record("fresh", native=2, available=True, replacement=True)
    await target.switch(account)
    host.sample = 1
    await hold("transport", 3)
    assert not host.responses and not host.unexpected
    assert not any(
        host.calls(method)
        for method in ("turn/start", "turn/steer", "thread/resume", "thread/settings/update")
    )
    record("complete", native=len(host.calls(LIMITS)), writes=0)


def inside(group):
    import quota_service_023_probe as probe

    assert {n for _, n in socket.if_nameindex()} == {"lo"} and (Path("/rc") / group).is_file()
    probe.verify = verify
    with TemporaryDirectory() as tmp, probe.private_environment(Path(tmp)):
        asyncio.run(probe.run(Path(tmp), group))
    probe.finish()


if __name__ == "__main__":
    if Path.cwd() == Path("/lab") and sys.argv[1:] in (["B"], ["D"]) and __debug__:
        inside(sys.argv[1])
    else:
        from candidate_controls import bound
        from quota_service_023_revoke import outside

        raise SystemExit(bound(outside, __file__=__file__)())
