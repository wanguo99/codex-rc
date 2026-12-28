"""F07-004/018/041. Retire only the selected operation and end a terminal recovery plan."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_device_switch import closed
from test_rust_online import OnlineHost


async def reconnect(actor, base, host, remember):
    response = await actor.post(base + "/connect", json=host.enrollment(remember)["credential"])
    check(response.status_code == 202, "asynchronous admission")
    value = success(response)
    check(value["state"] == "connecting" and value["connectionEpoch"], "attempt epoch")
    return value


async def stopped(actor, base, epoch):
    status = success(await actor.post(base + "/disconnect", json={"connectionEpoch": epoch}))
    check(
        status["state"] == "offline"
        and status["connectionEpoch"] is None
        and status["manuallyDisconnected"]
        and status["errorCode"] is None,
        "manual state",
    )
    return status


async def projection(actor, target, state):
    rows = success(await actor.get("targets"))["items"]
    row = next(item for item in rows if item["id"] == target)
    check(row["connectionState"] == state, "matching target projection")
    detail = success(await actor.get("targets/" + target))
    check(detail["connectionState"] == state, "matching detail projection")


async def exercise(actor, host, db):
    first = success(await actor.post(ENROLL, json=host.enrollment(False)))
    target = first["targetId"]
    base = "targets/" + target
    await stopped(actor, base, first["connectionEpoch"])
    await closed(host)
    host.block = "initialize"
    held = await reconnect(actor, base, host, True)
    await host.wait(1)
    await projection(actor, target, "connecting")
    waiting = success(await actor.get(base + "/status"))
    check(
        waiting["progress"] == "checking" and waiting["connectionEpoch"] == held["connectionEpoch"],
        "checking",
    )
    manual = await stopped(actor, base, held["connectionEpoch"])
    await closed(host)
    host.block = None
    host.held.clear()
    await projection(actor, target, "offline")
    check(not db.execute("SELECT 1 FROM target_passwords").fetchone(), "cancelled verification published")
    replacement = await reconnect(actor, base, host, True)

    async def current():
        data = success(await actor.get(base + "/status"))
        check(data["operationId"] == replacement["operationId"], "old task overwrote replacement")
        return data if data["state"] == "online" else None

    online = await eventually(current)
    check(
        online["connectionEpoch"] == replacement["connectionEpoch"] != held["connectionEpoch"], "fresh epoch"
    )
    check(online["errorCode"] is None and online.get("progress") is None, "online phase")
    await projection(actor, target, "online")
    old = await actor.post(base + "/disconnect", json={"connectionEpoch": held["connectionEpoch"]})
    check(old.status_code == 409 and await current() == online, "retired confirmation")
    check(
        db.execute(
            "SELECT error_code FROM connection_attempts WHERE operation_id=?", (manual["operationId"],)
        ).fetchone()
        == ("manual_disconnect",),
        "separate manual row",
    )
    policy = {
        "policy": "enabled",
        "expectedRevision": online["recoveryRevision"],
        "connectionEpoch": online["connectionEpoch"],
    }
    durability = success(await actor.post(base + "/recovery", json=policy))
    check(durability["recoveryPolicy"] == "enabled", "extended policy")

    def saved():
        return db.execute(
            "SELECT operation_id,next_at FROM target_recovery WHERE target_id=?", (target,)
        ).fetchone()

    check(saved()[0] == online["operationId"], "saved grant before change")
    await host.change_account()

    async def failed():
        data = success(await actor.get(base + "/status"))
        return data if data["state"] == "failed" else None

    end = await eventually(failed)
    check(
        end["operationId"] == online["operationId"]
        and end["lastVerifiedAt"] == online["lastVerifiedAt"]
        and end["errorCode"] == "codex_account_changed"
        and end["connectionEpoch"] is None
        and not end["manuallyDisconnected"],
        "account change retires this operation",
    )
    await closed(host)
    await projection(actor, target, "failed")
    check(saved() == (None, None), "terminal failure cannot resume")
    check(
        db.execute(
            "SELECT outcome FROM audit WHERE action='target.connect' AND object_id=? AND outcome='codex_account_changed'",
            (target,),
        ).fetchall()
        == [("codex_account_changed",)],
        "retirement audit",
    )
    await asyncio.sleep(3.2)
    check(not host.channels and len(host.auth) == 3 and not host.responses, "no replay or recovery")
    check(await failed() == end, "stable terminal state")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with OnlineHost(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                await exercise(actor, host, db)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "cancel checking, replacement epoch, terminal grant retirement",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
