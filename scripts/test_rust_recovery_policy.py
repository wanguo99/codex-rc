"""F07-032. Owner-only device recovery changes, revisions and live epochs."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import CheckFailed, check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_connection_retire import stopped
from test_rust_connection_stop import loss
from test_rust_control import ControlFixture
from test_rust_device_switch import closed
from test_rust_manual_stop import settled
from test_rust_online import OnlineHost
from test_rust_roles import create
from test_rust_target_browser import browser

STALE = "连接或恢复设置已变化，请刷新。"
OFFLINE = "请先连接此运行环境。"


def body(status, policy):
    return dict(
        policy=policy, expectedRevision=status["recoveryRevision"], connectionEpoch=status["connectionEpoch"]
    )


async def state(actor, target):
    return success(await actor.get(f"targets/{target}/status"))


async def post(actor, target, payload):
    return await actor.post(f"targets/{target}/recovery", json=payload)


def audits(db, target):
    return db.execute(
        """SELECT user_id,device_id,outcome FROM audit WHERE action='target.recovery'
           AND object_id=? ORDER BY rowid""",
        (target,),
    ).fetchall()


def durable(db, target):
    return db.execute("SELECT policy,revision FROM target_recovery WHERE target_id=?", (target,)).fetchone()


async def controls(owner, peer, other, host, db, expect):
    original = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = original["targetId"]
    online = await state(peer, target)
    subject = success(await owner.get("auth/session"))["user"]["id"]
    expect(
        all((s["recoveryPolicy"], s["recoveryRevision"]) == ("legacy", 0) for s in (original, online)),
        "initial enrollment and status must expose legacy revision zero",
    )
    initial = durable(db, target)
    change = body(online, "disabled")
    for name, invalid in (
        ("missing epoch", {k: v for k, v in change.items() if k != "connectionEpoch"}),
        ("unknown policy", change | dict(policy="off")),
        ("negative revision", change | dict(expectedRevision=-1)),
        ("overflow revision", change | dict(expectedRevision=2**53)),
        ("overlong epoch", change | dict(connectionEpoch="a" * 129)),
        ("extra field", change | dict(targetId=target)),
    ):
        response = await post(owner, target, invalid)
        expect(response.status_code == 422 and response.json()["code"] == "INVALID_REQUEST", name)
    for requested in ("disabled", "enabled"):
        denied = await post(other, target, body(online, requested))
        expect(denied.status_code == 404, "foreign owner " + requested)
    for name, values in (
        ("wrong revision", dict(expectedRevision=online["recoveryRevision"] + 1)),
        ("online null epoch", dict(connectionEpoch=None)),
        ("stale online epoch", dict(connectionEpoch=str(uuid4()))),
    ):
        stale = await post(owner, target, change | values)
        expect(stale.status_code == 409 and stale.json()["detail"] == STALE, name)
    expect(
        initial == durable(db, target) and not audits(db, target), "rejections never change policy or audit"
    )

    proposals = [(owner, "disabled"), (peer, "legacy")]
    results = await asyncio.gather(
        *(post(actor, target, body(online, policy)) for actor, policy in proposals)
    )
    expect(
        sorted(r.status_code for r in results) == [200, 409],
        "concurrent revision yields one winner and one stale write",
    )
    winners = [i for i, r in enumerate(results) if r.status_code == 200]
    if len(winners) != 1:
        return
    winner = winners[0]
    device, policy = proposals[winner]
    updated = success(results[winner])
    expect(results[1 - winner].json().get("detail") == STALE, "concurrent loser is stale")
    expect(
        updated == await state(owner, target)
        and updated["connectionEpoch"] == online["connectionEpoch"]
        and updated["recoveryPolicy"] == policy
        and updated["recoveryRevision"] == online["recoveryRevision"] + 1,
        "server publishes the winning policy and preserves the live epoch",
    )
    expected = [(subject, device.headers["X-RC-Device"], policy)]
    expect(audits(db, target) == expected, "winner audit includes device and subject")
    repeat = await post(owner, target, change)
    expect(repeat.status_code == 409 and repeat.json()["detail"] == STALE, "old revision rejected")
    again = success(await post(peer, target, body(updated, policy)))
    expected.append((subject, peer.headers["X-RC-Device"], policy))
    expect(
        again["recoveryRevision"] == updated["recoveryRevision"] + 1, "same policy is a new explicit write"
    )
    await stopped(owner, "targets/" + target, online["connectionEpoch"])
    await closed(host)
    offline = await state(peer, target)
    for requested, epoch, detail in (
        ("enabled", None, OFFLINE),
        ("disabled", online["connectionEpoch"], STALE),
    ):
        denied = await post(owner, target, body(offline, requested) | dict(connectionEpoch=epoch))
        expect(
            denied.status_code == 409 and denied.json()["detail"] == detail, "offline rejection " + requested
        )
    result = success(await post(owner, target, body(offline, "legacy")))
    expected.append((subject, owner.headers["X-RC-Device"], "legacy"))
    expect(
        result["state"] == "offline"
        and result["connectionEpoch"] is None
        and durable(db, target) == ("legacy", again["recoveryRevision"] + 1)
        and audits(db, target) == expected
        and len(host.auth) == 1,
        "offline write and complete owner audit",
    )


async def checking(owner, peer, other, host, db, expect):
    original = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = original["targetId"]
    base = "targets/" + target
    await stopped(owner, base, original["connectionEpoch"])
    await closed(host)
    host.block = "initialize"
    try:
        attempt = success(await owner.post(base + "/reconnect", json=dict(operationId=str(uuid4()))))
        await host.wait(1)
        status = await state(peer, target)
        check(
            status["progress"] == "checking" and status["connectionEpoch"] == attempt["connectionEpoch"],
            "manual verification",
        )
        for requested, epoch, detail in (
            ("enabled", status["connectionEpoch"], OFFLINE),
            ("disabled", None, STALE),
        ):
            denied = await post(peer, target, body(status, requested) | dict(connectionEpoch=epoch))
            expect(
                denied.status_code == 409 and denied.json()["detail"] == detail,
                "checking rejection " + requested,
            )
        updated = await post(peer, target, body(status, "disabled"))
        expect(updated.status_code == 200, "can disable recovery during explicit verification")
        if updated.status_code == 200:
            value = success(updated)
            expect(
                value["connectionEpoch"] == attempt["connectionEpoch"] and value["state"] == "connecting",
                "manual verification survives policy change",
            )
    finally:
        host.block = None
        if host.held:
            await host.release()
    ready = await settled(owner, base, "online")
    expect(
        ready["connectionEpoch"] == attempt["connectionEpoch"]
        and ready["recoveryPolicy"] == "disabled"
        and ready["recoveryRevision"] == 1
        and len(host.auth) == 2
        and len(audits(db, target)) == 1,
        "manual publish cannot undo policy",
    )
    await stopped(owner, base, ready["connectionEpoch"])
    await closed(host)


async def waiting(owner, peer, other, host, db, expect):
    initial = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = initial["targetId"]
    enabled = success(await post(owner, target, body(initial, "enabled")))
    try:
        await loss(owner, host, enabled)
    except TimeoutError:
        expect(False, "loss after enabling recovery did not enter waiting")
        return
    pending = await state(owner, target)
    check(pending["progress"] == "waiting" and pending["connectionEpoch"], "wait epoch available")
    for requested, epoch, detail in (
        ("disabled", initial["connectionEpoch"], STALE),
        ("enabled", pending["connectionEpoch"], OFFLINE),
        ("disabled", None, STALE),
    ):
        result = await post(owner, target, body(pending, requested) | dict(connectionEpoch=epoch))
        expect(
            result.status_code == 409 and result.json()["detail"] == detail,
            "waiting rejection " + requested + " " + ("null" if epoch is None else "epoch"),
        )
    disabled = await post(peer, target, body(pending, "disabled"))
    expect(
        disabled.status_code == 200
        and disabled.json()["connectionEpoch"] is None
        and disabled.json()["recoveryRevision"] == 2
        and disabled.json()["recoveryPolicy"] == "disabled"
        and [row[2] for row in audits(db, target)] == ["enabled", "disabled"],
        "waiting epoch is required and consumed by disable",
    )


async def api(root, binary, dist, expect):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        hosts = []
        for case in controls, checking, waiting:
            hosts.append((case, await stack.enter_async_context(OnlineHost(root / case.__name__).listen())))
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for _, host in hosts))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, path = stack.enter_context(service)
        db = stack.enter_context(closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)))
        owner = await stack.enter_async_context(login(url, cert.parent, initial))
        password = secrets.token_urlsafe(24)
        await rotate(owner, initial, password)
        peer = await stack.enter_async_context(login(url, cert.parent, password))
        _, secret = await create(owner, url, cert.parent, "other")
        other = await stack.enter_async_context(login(url, cert.parent, secret, "other"))
        for case, host in hosts:
            await case(owner, peer, other, host, db, expect)
            check(
                not host.responses and not host.unexpected and not host.calls("thread/resume"),
                "no native effects",
            )


async def panel(root, binary, dist, expect):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with ControlFixture(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            service as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db,
        ):
            async with login(url, cert.parent, initial) as owner:
                password = secrets.token_urlsafe(24)
                await rotate(owner, initial, password)
                await browser(
                    dist,
                    url=url,
                    password=password,
                    ssh=host.enrollment(),
                    fingerprint=host.key.get_fingerprint(),
                    recoveryPolicy=True,
                )
                (row,) = success(await owner.get("targets"))["items"]
                expect(
                    durable(db, row["id"]) == ("legacy", 4)
                    and [x[2] for x in audits(db, row["id"])] == ["enabled", "legacy", "disabled", "legacy"],
                    "selector audit sequence",
                )
                check(
                    len(host.auth) == 1 and not host.responses and not host.unexpected,
                    "no unexpected dial or native write",
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--case", choices=("api", "panel"))
    args = parser.parse_args()
    failures = []
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for case in api, panel:
            if args.case and args.case != case.__name__:
                continue
            backend = "Rust" if binary else "Python"
            before = len(failures)

            def expect(condition, label):
                if not condition:
                    failures.append((backend, label))
                    print("DIFF", backend, label, flush=True)

            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                try:
                    asyncio.run(case(Path(tmp), binary, args.dist.resolve(strict=True), expect))
                except CheckFailed as error:
                    expect(False, str(error))
            if len(failures) == before:
                print("PASS", backend, "policy", case.__name__, flush=True)
    finish()
    check(not failures, "policy differences")
