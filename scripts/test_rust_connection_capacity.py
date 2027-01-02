"""F07-011. Saturate one isolated service with synthetic loopback SSH clients."""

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
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, MACOS, login, success
from test_rust_accounts import USERS, rotate
from test_rust_control import ControlFixture
from test_rust_online import OnlineHost

CAPACITY = 128


def authorize(db, owner, host):
    target = str(uuid4())
    workspace, user = owner["workspace"]["id"], owner["user"]["id"]
    socket = "macos-default:" + host.login if MACOS else host.expected_path
    label = "fixture-" + target
    db.execute(
        "INSERT INTO targets(id,workspace_id,label,kind,status,created_at) VALUES(?,?,?,'ssh','unconfigured',unixepoch())",
        (target, workspace, label),
    )
    db.execute("INSERT INTO target_grants VALUES(?,?,?,'owner')", (workspace, target, user))
    db.execute(
        "INSERT INTO approved_bindings VALUES(?,?,?,?,'127.0.0.1',?,?,?,?,1,?,unixepoch())",
        (
            str(uuid4()),
            workspace,
            user,
            label,
            host.port,
            host.login,
            socket,
            host.key.export_public_key().decode().strip(),
            target,
        ),
    )
    return f"targets/{target}"


async def connect(owner, path, host):
    value = await owner.post(path + "/connect", json=host.enrollment(False)["credential"])
    check(value.status_code == 202, ("admission", value.status_code, value.json().get("code")))
    view = success(value)
    async with asyncio.timeout(26):
        while view["state"] == "connecting":
            await asyncio.sleep(0.25)
            view = success(await owner.get(path + "/status"))
    check(
        view["state"] == "online" and host.channels,
        ("initial verification", view["state"], view.get("errorCode")),
    )
    return view["connectionEpoch"]


async def exercise(db, admin, member, owner, other, hosts):
    filling, pending, waiting, extra = hosts[:-3], *hosts[-3:]
    with db:
        paths = [authorize(db, owner, h) for h in filling]
        standby = authorize(db, other, waiting)
    epochs = []
    # Work in small waves so the HTTP pool and the SSH capacity are independent.
    for start in range(0, len(paths), 12):
        epochs.extend(
            await asyncio.gather(
                *(connect(admin, paths[i], filling[i]) for i in range(start, min(start + 12, len(paths))))
            )
        )
    check(sum(bool(h.channels) for h in hosts) == CAPACITY - 1, "127 distinct online SSH targets")
    pending.block = "initialize"
    task = asyncio.create_task(admin.post(ENROLL, json=pending.enrollment(False)))
    try:
        await pending.wait(1)
        check(not task.done() and pending.channels, "pending enrollment owns the last slot")
        for path, body in (
            (ENROLL, extra.enrollment(False)),
            (standby + "/connect", waiting.enrollment(False)["credential"]),
        ):
            reply = await member.post(path, json=body)
            check(
                reply.status_code == 429
                and reply.json()["code"] == "HTTP_429"
                and reply.json()["detail"] == "服务器的 128 个 SSH 连接名额已用完，请先断开闲置连接。",
                "capacity refusal",
            )
        check(
            not waiting.auth and not extra.auth and not waiting.channels and not extra.channels,
            "no overflow dial",
        )
        check(
            not db.execute(
                "SELECT 1 FROM connection_attempts WHERE target_id=?", (standby.split("/")[-1],)
            ).fetchone(),
            "no attempt charged",
        )
    finally:
        pending.block = None
        if pending.held:
            await pending.release()
        enrolled = await task
    check(success(enrolled)["state"] == "online", "pending target published")
    check(sum(bool(h.channels) for h in hosts) == CAPACITY, "128 live clients")
    released = success(await admin.post(paths[0] + "/disconnect", json={"connectionEpoch": epochs[0]}))
    check(released["manuallyDisconnected"], "explicit release")
    await connect(member, standby, waiting)
    check(len(waiting.auth) == 1 and not extra.auth, "different owner uses exactly the released slot")
    check(not any(h.unexpected or h.responses for h in hosts), "no native writes")
    check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")


async def run(root, binary, dist):
    async with AsyncExitStack() as stack:
        hosts = []
        for i in range(CAPACITY + 2):
            cls = OnlineHost if i == CAPACITY - 1 else ControlFixture
            host = cls(root / str(i))
            await stack.enter_async_context(host.listen())
            hosts.append(host)
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        # Choose the HTTPS port after all 130 SSH listeners have bound their
        # ephemeral ports so the synthetic targets cannot consume it first.
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as admin:
                owner = await rotate(admin, initial, secrets.token_urlsafe(24))
                initial = secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": initial}))
                async with login(url, cert.parent, initial, "worker") as member:
                    other = await rotate(member, initial, secrets.token_urlsafe(24))
                    await exercise(db, admin, member, owner, other, hosts)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "127 online + 1 verifying, 2 refusals before dial, other owner after release",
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
