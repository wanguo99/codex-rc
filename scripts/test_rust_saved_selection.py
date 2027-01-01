"""Select one eligible saved SSH credential in disposable loopback environments."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import monotonic
from uuid import uuid4

import asyncssh

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_credential_setup import Host, disconnect, online
from test_rust_dedicated import verify
from test_rust_key_limits import denied
from test_rust_lifecycle import wait_disconnected
from test_rust_manual_stop import settled


async def reconnect(owner, base, host, method=None):
    operation = str(uuid4())
    opened = host.channels.opened
    check(not host.channels and not host.auth, "fresh authentication")
    reply = await owner.post(base + "/reconnect", json={"operationId": operation})
    if not method:
        denied(reply, 409, "SAVED_SSH_CREDENTIALS_UNAVAILABLE")
        check(not host.auth and host.channels.opened == opened, "no alternate dial")
        return reply.json()["detail"]
    check(reply.status_code == 202 and success(reply)["operationId"] == operation, "accepted reconnect")
    live = await online(owner, base)
    check(live["operationId"] == operation and not live["manuallyDisconnected"], "new verified attempt")
    check({m for _, m in host.auth} == {method} and host.channels.opened == opened + 1, "one method only")
    return live


async def generated(owner, host, db, remember):
    ready = success(await owner.post(ENROLL, json=host.enrollment(remember)))
    target = ready["targetId"]
    base = "targets/" + target
    info = success(await owner.post(base + "/credentials", json={"method": "dedicated"}))
    host.client = asyncssh.import_public_key(info["publicKey"])
    await disconnect(owner, base, host, ready)
    host.auth.clear()
    if not remember:
        check(
            await reconnect(owner, base, host) == "请在详情中验证并保存此连接的 SSH 凭据。",
            "key not verified",
        )
    signed = await verify(owner, host, db, target)
    return base, signed


async def proof_order(owner, host, db, base, live):
    # Preserve the verified password's timestamp. Failure to open the selected
    # ciphertext must not cause the target to be tried with another credential.
    await disconnect(owner, base, host, live)
    host.auth.clear()
    target = live["targetId"]
    (ciphertext,) = db.execute(
        "SELECT ciphertext FROM target_passwords WHERE target_id=?", (target,)
    ).fetchone()
    db.execute(
        "UPDATE target_passwords SET ciphertext=randomblob(length(ciphertext)) WHERE target_id=?", (target,)
    )
    check(
        await reconnect(owner, base, host) == "保存的 SSH 凭据不可用，请在详情中检查。",
        "invalid saved password",
    )
    db.execute("UPDATE target_passwords SET ciphertext=? WHERE target_id=?", (ciphertext, target))
    chosen = await reconnect(owner, base, host, "password")
    await disconnect(owner, base, host, chosen)
    host.auth.clear()
    db.execute(
        """UPDATE target_passwords SET updated_at=(SELECT max(verified_at)+60 FROM connection_attempts
                       WHERE target_id=?) WHERE target_id=?""",
        (target, target),
    )
    await reconnect(owner, base, host, "key")


async def drop_link(owner, base, host, live):
    before = monotonic()
    host.auth.clear()
    for channel in list(host.channels):
        channel.abort()

    async def restored():
        current = success(await owner.get(base + "/status"))
        if current["state"] == "online" and current["connectionEpoch"] != live["connectionEpoch"]:
            return current

    renewed = await eventually(restored, seconds=12)
    check(renewed["operationId"] != live["operationId"] and monotonic() - before >= 2.9, "bounded retry")
    check({m for _, m in host.auth} == {"key"}, "automatic dedicated authentication")
    await disconnect(owner, base, host, renewed)
    host.auth.clear()
    await reconnect(owner, base, host, "key")


async def run(root, binary, dist, case):
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def start():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    password = secrets.token_urlsafe(24)
    async with Host(root).listen() as host:
        # Keep both synthetic sessions unloaded so no subscription is allowed.
        host.loaded.clear()
        with start() as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, password)
                base, signed = await generated(owner, host, db, case != "key")
                if case == "order":
                    await proof_order(owner, host, db, base, signed)
        await wait_disconnected(host)
        if case != "order":
            host.auth.clear()
            with start() as (_, cert, _):
                async with login(url, cert.parent, password) as owner:
                    live = await settled(owner, base, "online")
                    check(live["operationId"] != signed["operationId"], "fresh login proof")
                    check({m for _, m in host.auth} == {case}, "login selected eligible credential")
                    if case == "key":
                        await drop_link(owner, base, host, live)
        check(
            not host.calls("thread/resume") and not host.calls("turn/start") and not host.responses,
            "no native writes",
        )
    print("PASS", "Rust" if binary else "Python", case, "verified SSH credential selection", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for case in ("order", "password", "key"):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), case))
    finish()
