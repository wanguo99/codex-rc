"""Disposable H064 quota probe. Only the lab driver mounts synthetic inputs and one 023 binary."""

import asyncio
import json
from pathlib import Path
import secrets
import socket
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from websockets.exceptions import ConnectionClosed

from rust_cli import free_port
from rust_contract import finish
from rust_diff import private_environment, start_rust
from rust_fixture import ENROLL, login, success
from target_019_service_probe import packaged
from test_rust_accounts import USERS, rotate
from test_rust_admission import Target
from test_rust_roles import create
from test_rust_usage import Fixture, LIMITS, PRIVATE


def record(case, **fields):
    print("Q23", json.dumps(dict(case=case, **fields), separators=(",", ":")), flush=True)


def accepted(response):
    value = success(response)
    assert response.status_code == 200 and "x-rc-stub" not in response.headers
    assert value["updatedAt"] > 0 and PRIVATE not in response.text
    return value


def blocked(response):
    return (
        response.status_code >= 400
        and PRIVATE not in response.text
        and all(
            key not in response.text for key in ('"items"', '"usedPercent"', '"updatedAt"', '"available"')
        )
    )


async def verify(target, peer, other, user):
    actor, h, path = target.client, target.host, target.base + "/limits"

    def count():
        return len(h.calls(LIMITS))

    outsider = await other.get(path)
    assert blocked(outsider) and outsider.status_code == 404 and count() == 0
    record("foreign-cold", status=outsider.status_code, native=count())

    sent = asyncio.Event()

    async def trace(name, _):
        if name == "http11.send_request_headers.complete":
            sent.set()

    start = monotonic()

    def elapsed():
        return round((monotonic() - start) * 1000)

    async with h.hold(LIMITS, [actor.get(path)]) as calls:
        second = asyncio.create_task(peer.get(path, extensions={"trace": trace}))
        await asyncio.wait_for(sent.wait(), 2)
        sent_at = elapsed()
        # Separate client start time from cache admission by at least one second.
        await asyncio.sleep(1)
        assert not calls[0].done() and not second.done() and count() == 1 and len(h.held) == 1
        release_at = elapsed()
    first = accepted(calls[0].result())
    assert accepted(await second) == first
    completed = monotonic()
    assert first["available"] and {i["id"] for i in first["items"]} == {"codex", "empty", "other"}
    assert count() == 1
    record(
        "concurrent",
        requests=2,
        native=count(),
        secondHeadersMs=sent_at,
        releaseMs=release_at,
        bothMs=elapsed(),
    )
    h.sample = 2
    for n in (1, 2):
        assert accepted(await actor.get(path)) == first and count() == 1
        record(f"repeat-{n}", native=count(), atMs=elapsed())
    outsider = await other.get(path)
    assert blocked(outsider) and outsider.status_code == 404 and count() == 1
    record("foreign-hot", status=outsider.status_code, native=count())

    # No renderer or service clock override. Distinguish start+30s from response+30s.
    await asyncio.sleep(max(0, start + 30.1 - monotonic()))
    at = elapsed()
    value = accepted(await peer.get(path))
    record("start-plus-30", atMs=at, endMs=elapsed(), native=count(), same=value == first)
    await asyncio.sleep(max(0, completed + 30.1 - monotonic()))
    at = elapsed()
    fresh = accepted(await actor.get(path))
    assert fresh["available"] and [x["id"] for x in fresh["items"]] == ["legacy"] and count() == 2
    record("reply-plus-30", atMs=at, endMs=elapsed(), native=count(), same=fresh == first)

    before = target.epoch
    h.sample = 1
    await target.switch("replacement")
    replacement = accepted(await peer.get(path))
    assert target.epoch != before and replacement["items"] == first["items"] and count() == 3
    assert accepted(await actor.get(path)) == replacement and count() == 3
    record("native-switch", newEpoch=True, native=count())
    await target.switch(h.account)
    async with h.hold(LIMITS, [actor.get(path)]) as tasks:
        ws, raw = h.held.pop()
        await ws.send(json.dumps(dict(id=json.loads(raw)["id"], error=dict(code=-32601, message=PRIVATE))))
    denial = accepted(tasks[0].result())
    assert not denial["available"] and not denial["items"] and count() == 4
    for _ in range(2):
        assert accepted(await peer.get(path)) == denial and count() == 4
    record("rpc-refused", status=200, available=False, requests=3, native=count())
    await target.switch(h.account)
    success(await actor.post("auth/logout"))
    removed = await actor.get(path)
    assert blocked(removed) and removed.status_code == 401 and count() == 4
    record("signed-out", status=removed.status_code, native=count())
    async with h.hold(LIMITS, [peer.get(path)]) as tasks:
        ws, raw = h.held.pop()
        disabled = success(await other.patch(USERS + "/" + user, json={"enabled": False}))
        assert not disabled["enabled"]
        try:
            await ws.send(raw)
        except ConnectionClosed:
            pass
    old = tasks[0].result()
    late = await peer.get(path)
    record(
        "disabled",
        inFlight=old.status_code,
        after=late.status_code,
        hidden=blocked(old) and blocked(late),
        native=count(),
    )
    assert blocked(old) and blocked(late) and late.status_code == 401 and count() == 5
    assert not h.responses and not h.unexpected
    assert all(
        not h.calls(op) for op in ("turn/start", "turn/steer", "thread/resume", "thread/settings/update")
    )
    record("complete", native=count(), writes=0)


async def run(root, group):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Fixture(root).listen() as host:
        assert all(p > 1024 and p not in (6202, 7002, 8001) for p in (port, host.port))
        service = packaged(root, port, None) if group == "B" else start_rust(root, port, Path("/rc/D"))
        with service as (initial, cert, _):
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                user, secret = await create(admin, url, cert.parent, "worker")
                async with (
                    login(url, cert.parent, secret, "worker") as owner,
                    login(url, cert.parent, secret, "worker") as peer,
                ):
                    assert owner.headers["X-RC-Device"] != peer.headers["X-RC-Device"]
                    link = success(await owner.post(ENROLL, json=host.enrollment(False)))
                    await verify(Target(owner, host, None, link), peer, admin, user)


if __name__ == "__main__":
    if (
        not __debug__
        or Path.cwd() != Path("/lab")
        or sys.argv[1:] not in (["B"], ["D"])
        or {n for _, n in socket.if_nameindex()} != {"lo"}
        or not (Path("/rc") / sys.argv[1]).is_file()
    ):
        raise SystemExit("Private 023 H064 lab required")
    with TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        asyncio.run(run(Path(tmp), sys.argv[1]))
    finish()
