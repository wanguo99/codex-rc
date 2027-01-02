"""INT-100 isolated control on a fresh target. Hold one H064 across an administrator disable."""

import argparse
import asyncio
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory


async def revoke(target, peer, other, user):
    from websockets.exceptions import ConnectionClosed
    from quota_service_023_probe import LIMITS, USERS, blocked, record, success

    host, owner, path = target.host, target.client, target.base + "/limits"

    def refusal(reply):
        value = reply.json()
        code = value["code"]
        assert code in {
            "AUTH_REQUIRED",
            "SESSION_REQUIRED",
            "HTTP_401",
            "HTTP_403",
            "FORBIDDEN",
            "HTTP_409",
            "HTTP_503",
            "STALE_SCOPE",
            "TARGET_READ_UNAVAILABLE",
        }
        assert blocked(reply) and "x-rc-stub" not in reply.headers
        return dict(status=reply.status_code, code=code, requestIdPresent=bool(value.get("requestId")))

    success(await owner.post("auth/logout"))
    stale = await owner.get(path)
    assert stale.status_code == 401 and not host.calls(LIMITS)
    record("signed-out", **refusal(stale), native=0)
    async with host.hold(LIMITS, [peer.get(path)]) as calls:
        ws, frame = host.held.pop()
        assert not calls[0].done() and len(host.calls(LIMITS)) == 1
        status = success(await other.patch(USERS + "/" + user, json={"enabled": False}))
        assert status["enabled"] is False
        pending = not calls[0].done()
        try:
            await ws.send(frame)
            sent = True
        except ConnectionClosed:
            sent = False
    old = calls[0].result()
    record(
        "in-flight",
        **refusal(old),
        pendingAfterDisable=pending,
        socketAccepted=sent,
        native=len(host.calls(LIMITS)),
    )
    next_read = await peer.get(path)
    assert next_read.status_code == 401 and len(host.calls(LIMITS)) == 1
    assert not host.responses and not host.unexpected
    assert not any(
        host.calls(method)
        for method in ("turn/start", "turn/steer", "thread/resume", "thread/settings/update")
    )
    record("after", **refusal(next_read), native=1, writes=0)


def inside(group):
    import quota_service_023_probe as probe

    assert {n for _, n in socket.if_nameindex()} == {"lo"} and (Path("/rc") / group).is_file()
    probe.verify = revoke
    with TemporaryDirectory() as tmp, probe.private_environment(Path(tmp)):
        asyncio.run(probe.run(Path(tmp), group))
    probe.finish()


def outside():
    from candidate_controls import bound
    import quota_service_023 as driver

    name = Path(__file__).name

    def stage(src, pins):
        driver.stage(src, pins)
        shutil.copyfile(Path(__file__), src / name)

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    invoke = bound(driver.run, PROBE=name, stage=stage, __file__=__file__)
    return invoke(args.matrix.resolve(strict=True), args.output.absolute())


if __name__ == "__main__":
    if Path.cwd() == Path("/lab") and sys.argv[1:] in (["B"], ["D"]) and __debug__:
        inside(sys.argv[1])
    else:
        raise SystemExit(outside())
