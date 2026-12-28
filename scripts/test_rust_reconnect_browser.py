"""F07-015/016/017. Original Chromium card and manual takeover of a queued retry."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_connection_retire import stopped
from test_rust_connection_stop import loss
from test_rust_device_switch import closed
from test_rust_manual_stop import settled
from test_rust_online import OnlineHost
from test_rust_roles import create
from test_rust_target_browser import browser


async def takeover(actor, host, db, method):
    initial = success(await actor.post(ENROLL, json=host.enrollment(True)))
    target = initial["targetId"]
    base = "targets/" + target
    await loss(actor, host, initial)
    waiting = success(await actor.get(base + "/status"))
    check(waiting["state"] == "connecting" and waiting["progress"] == "waiting", "queued recovery")
    body = host.enrollment(False)["credential"] if method == "connect" else dict(operationId=str(uuid4()))

    async def quick():
        response = await actor.post(base + "/reconnect", json=dict(operationId=str(uuid4())))
        check(response.status_code == 202, "acknowledged duplicate")
        return success(response)

    host.block = "initialize"
    try:
        reply = await actor.post(base + "/" + method, json=body)
        check(reply.status_code == 202, ("manual takeover", method, reply.status_code))
        pending = success(reply)
        epoch = pending["connectionEpoch"]
        check(
            pending["state"] == "connecting"
            and pending.get("progress") != "waiting"
            and epoch
            and epoch not in (waiting["connectionEpoch"], initial["connectionEpoch"])
            and pending["operationId"] == body["operationId"],
            "fresh manual attempt",
        )
        await host.wait(1)
        duplicate = await quick()
        check(
            duplicate["connectionEpoch"] == epoch
            and duplicate["operationId"] == body["operationId"]
            and len(host.auth) == 2,
            "reused in-flight verification",
        )
    finally:
        host.block = None
        if host.held:
            await host.release()
    online = await settled(actor, base, "online")
    check(
        online["connectionEpoch"] == epoch and online["operationId"] == body["operationId"], "manual online"
    )
    duplicate = await quick()
    check(duplicate["connectionEpoch"] == epoch and duplicate["state"] == "online", "healthy reuse")
    # The abandoned recovery's first deadline is three seconds from loss.
    await asyncio.sleep(3.5)
    state = success(await actor.get(base + "/status"))
    check(
        state["connectionEpoch"] == epoch
        and state["state"] == "online"
        and state["operationId"] == body["operationId"]
        and len(host.auth) == 2,
        "old timer did not displace manual verification",
    )
    rows = db.execute(
        "SELECT operation_id FROM connection_attempts WHERE target_id=? ORDER BY rowid", (target,)
    ).fetchall()
    check(rows == [(initial["operationId"],), (body["operationId"],)], "no queued recovery attempt")
    await stopped(actor, base, epoch)
    await closed(host)


async def rejected_takeover(actor, foreign, host, db):
    initial = success(await actor.post(ENROLL, json=host.enrollment(True)))
    target = initial["targetId"]
    base = "targets/" + target
    await loss(actor, host, initial)
    before = success(await actor.get(base + "/status"))
    denied = await foreign.post(base + "/reconnect", json=dict(operationId=str(uuid4())))
    check(denied.status_code == 404, "another account cannot replace a scheduled retry")
    stale = dict(method="saved_password", revision=str(uuid4()), operationId=str(uuid4()))
    check((await actor.post(base + "/connect", json=stale)).status_code == 409, "stale credential revision")
    replay = success(await actor.post(base + "/reconnect", json=dict(operationId=initial["operationId"])))
    check(replay["connectionEpoch"] == before["connectionEpoch"], "duplicate operation leaves retry alone")

    # A failure after the INSERT, while the admission transaction still owns
    # a provisional slot, must roll back without cancelling the old timer.
    rejected = str(uuid4())
    db.execute(f"""CREATE TRIGGER reject_attempt AFTER INSERT ON connection_attempts
                    WHEN NEW.operation_id='{rejected}' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    try:
        failed = await actor.post(base + "/reconnect", json=dict(operationId=rejected))
        check(failed.status_code >= 400, "transaction refused")
    finally:
        db.execute("DROP TRIGGER reject_attempt")
    status = success(await actor.get(base + "/status"))
    check(
        status["connectionEpoch"] == before["connectionEpoch"]
        and status["progress"] == "waiting"
        and len(host.auth) == 1,
        "failed requests preserve the original waiting epoch",
    )
    host.block = "initialize"
    try:
        # Observe the fixture, without polling the status route to provoke work.
        async with asyncio.timeout(6):
            while not host.held:
                await asyncio.sleep(0.02)
        await host.wait(1)
        retry = success(await actor.get(base + "/status"))
        check(retry["operationId"].startswith("recovery-"), "timer admitted a recovery")
        reuse = success(await actor.post(base + "/reconnect", json=dict(operationId=str(uuid4()))))
        check(
            reuse["operationId"] == retry["operationId"]
            and reuse["connectionEpoch"] == retry["connectionEpoch"],
            "manual request arriving after retry registration reuses it",
        )
    finally:
        host.block = None
        if host.held:
            await host.release()
    online = await settled(actor, base, "online")
    check(
        online["connectionEpoch"] == retry["connectionEpoch"]
        and len(host.auth) == 2
        and db.execute(
            "SELECT operation_id FROM connection_attempts WHERE target_id=? ORDER BY rowid", (target,)
        ).fetchall()
        == [(initial["operationId"],), (retry["operationId"],)],
        "only one recovered connection",
    )
    await stopped(actor, base, online["connectionEpoch"])
    await closed(host)


async def interrupt_fixture(actor, host, flags):
    async def wait(name, seconds):
        async with asyncio.timeout(seconds):
            while not (flags / name).exists():
                await asyncio.sleep(0.01)

    await wait("reconnect-ready", 35)
    (card,) = success(await actor.get("targets"))["items"]
    await loss(actor, host, {"targetId": card["id"]})
    host.block = "initialize"
    try:
        (flags / "reconnect-waiting").touch(exist_ok=False)
        await host.wait(1)
        await wait("reconnect-checking", 5)
    finally:
        host.block = None
        if host.held:
            await host.release()


async def exercise(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with (
        OnlineHost(root / "browser").listen() as card,
        OnlineHost(root / "connect").listen() as direct,
        OnlineHost(root / "reconnect").listen() as saved,
        OnlineHost(root / "rejected").listen() as rejected,
    ):
        # An empty catalog keeps the card independent of history selection and item paging.
        card.saved.clear()
        hosts = card, direct, saved, rejected
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            service as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
        ):
            async with login(url, cert.parent, initial) as actor:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                async with asyncio.TaskGroup() as group:
                    group.create_task(interrupt_fixture(actor, card, root / "TMPDIR"))
                    group.create_task(
                        browser(
                            dist,
                            url=url,
                            cardReconnect=True,
                            password=password,
                            ssh=card.enrollment(),
                            fingerprint=card.key.get_fingerprint(),
                        )
                    )
                check(
                    not card.calls("thread/items/list")
                    and len(card.auth) == 3
                    and not card.channels
                    and not db.execute("SELECT 1 FROM target_passwords").fetchone()
                    and db.execute("SELECT count(*) FROM connection_attempts").fetchone() == (5,),
                    "three authentications, two stops and no credential after deletion",
                )
                _, secret = await create(actor, url, cert.parent, "other")
                async with login(url, cert.parent, secret, "other") as other, asyncio.TaskGroup() as group:
                    group.create_task(takeover(actor, direct, db, "connect"))
                    group.create_task(takeover(actor, saved, db, "reconnect"))
                    group.create_task(rejected_takeover(actor, other, rejected, db))
                check(
                    not any(h.calls("thread/resume") or h.responses or h.unexpected for h in hosts),
                    "native effects",
                )
    print(
        "PASS",
        "Rust" if binary else "Python",
        "Chromium reconnect, missing credentials and focus, manual takeover and rollback during backoff",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(exercise(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
