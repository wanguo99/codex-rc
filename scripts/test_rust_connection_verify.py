"""F07-012/013. No stale grant can publish an SSH verification in progress."""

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


async def exercise(owner, host, db, revoke):
    link = success(await owner.post(ENROLL, json=host.enrollment(False)))
    target = link["targetId"]
    base = "targets/" + target
    success(await owner.post(base + "/disconnect", json={"connectionEpoch": link["connectionEpoch"]}))
    await closed(host)
    host.block = "initialize"
    supplied = host.enrollment(True)["credential"]
    original = supplied["operationId"]

    def attempt():
        return db.execute(
            "SELECT verified_at,error_code FROM connection_attempts WHERE target_id=? AND operation_id=?",
            (target, original),
        ).fetchone()

    async def submit(body):
        response = await asyncio.wait_for(owner.post(base + "/connect", json=body), 5)
        check(response.status_code == 202, ("expected admission", response.status_code))
        return success(response)

    pending = await submit(supplied)
    await host.wait(1)
    check(
        pending["state"] == "connecting"
        and pending["operationId"] == original
        and pending["connectionEpoch"],
        "visible attempt",
    )
    check(attempt() == (None, None), "pending attempt")
    for value in (supplied, host.enrollment(False)["credential"]):
        other = await submit(value)
        check(
            (other["state"], other["operationId"], other["connectionEpoch"])
            == ("connecting", original, pending["connectionEpoch"]),
            "same in-flight attempt",
        )
    check(len(host.auth) == 2, "no extra authentication")
    with db:
        count = db.execute(revoke, (target,)).rowcount
        check(count == 1, "exactly one synthetic target changed")
    # The upstream reply is never released. The service must retire on its
    # own periodic permission check, before any final success can be recorded.
    await closed(host)

    async def refused():
        return attempt() == (None, "authorization_changed")

    await eventually(refused)
    check((await owner.get(base + "/status")).status_code == 404, "revoked target no longer manageable")
    check(
        not db.execute("SELECT 1 FROM target_passwords WHERE target_id=?", (target,)).fetchone(),
        "no saved password",
    )
    check(len(host.auth) == 2 and not host.calls("turn/start") and not host.responses, "no subsequent work")


async def run(root, binary, dist, sql):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with OnlineHost(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                await exercise(owner, host, db, sql)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for statement in (
            "UPDATE target_grants SET role='read' WHERE target_id=?",
            "UPDATE approved_bindings SET enabled=0 WHERE target_id=?",
        ):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), statement))
        print("PASS", "Rust" if binary else "Python", "verification cancelled on grant and binding change")
    finish()
