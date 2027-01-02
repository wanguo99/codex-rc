"""P0-03B F04-007. Compare SSH target visibility and authority on private loopback fixtures."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, Fixture, login, success
from test_rust_accounts import USERS, rotate
from test_rust_scopes import denied


def summary(ident, label, **fields):
    return {
        "id": ident,
        "label": label,
        "kind": "ssh",
        "status": "unconfigured",
        "role": "owner",
        "manageable": False,
        "terminalRestricted": False,
        "configRevision": 1,
        "connectionState": "offline",
        "lastVerifiedAt": None,
    } | fields


def seed(db, view, label, *, role="owner", status="unconfigured", kind="ssh", binding=None):
    target = str(uuid4())
    workspace, user = view["workspace"]["id"], view["user"]["id"]
    db.execute(
        """INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
           VALUES(?,?,?,?,?,unixepoch())""",
        (target, workspace, label, kind, status),
    )
    if role:
        db.execute("INSERT INTO target_grants VALUES(?,?,?,?)", (workspace, target, user, role))
    if binding is not None:
        # Only the private SSH fixture's endpoint and key are reused. None of
        # these synthetic records are enrolled or need a real control socket.
        db.execute(
            """INSERT INTO approved_bindings
               SELECT ?,workspace_id,user_id,?,address,port,linux_user,?,host_key,?,?,created_at
               FROM approved_bindings WHERE target_id=?""",
            (str(uuid4()), label, "/fixture/" + target, binding[1], target, binding[0]),
        )
    db.executemany(
        "INSERT INTO connection_attempts VALUES(?,?,?,?,?)",
        [(target, str(uuid4()), 1, 1.5, None), (target, str(uuid4()), 2, None, "fixture-private-error")],
    )
    return summary(target, label, role=role, status=status)


async def check_list(client, expected):
    wanted = sorted(expected, key=lambda r: (r["label"], r["id"]))
    response = await client.get("targets")
    check(success(response) == {"items": wanted[:128]}, "summary fields, order, limit and privacy")
    for row in wanted if len(wanted) < 128 else wanted[-1:]:
        single = await client.get("targets/" + row["id"])
        check(success(single) == row, "single-target summary")


async def unavailable(client, target):
    response = await client.get("targets/" + target)
    denied(response, 404)
    check(response.json()["detail"] == "运行环境不可用。", "uniform missing target")


async def blocked(client, target, host):
    before = len(host.auth)
    path = "targets/" + target
    for suffix in ("/status", "/credentials"):
        denied(await client.get(path + suffix), 404)
    denied(await client.patch(path, json={"label": "not-authorized", "expectedRevision": 1}), 404)
    denied(await client.post(path + "/connect", json=host.enrollment(False)["credential"]), 404)
    denied(await client.post(path + "/reconnect", json={"operationId": str(uuid4())}), 404)
    denied(await client.post(path + "/disconnect", json={}), 404)
    check(len(host.auth) == before, "protected action reached SSH")


def policy(db, target):
    binding, user, workspace, address, port, login_name, path, key = db.execute(
        """SELECT id,user_id,workspace_id,address,port,linux_user,socket_path,host_key
           FROM approved_bindings WHERE target_id=?""",
        (target,),
    ).fetchone()
    inventory = {
        "hosts": [{"id": "host", "endpoints": [f"[{address}]:{port}"]}],
        "sockets": [
            {
                "id": "socket",
                "host": "host",
                "user_id": user,
                "workspace_id": workspace,
                "linux_user": login_name,
                "paths": [path],
            }
        ],
    }
    with db:
        db.execute(
            "INSERT INTO socket_policy VALUES(1,?,?,?)",
            (str(uuid4()), json.dumps(inventory), json.dumps([[address, port, key]])),
        )
        db.execute("INSERT INTO socket_claims VALUES('socket',?)", (binding,))


async def verify(db, admin, member, view, host):
    connected = success(await member.post(ENROLL, json=host.enrollment(False)))
    target = connected["targetId"]
    online = summary(
        target,
        "Loopback fixture",
        manageable=True,
        connectionState="online",
        lastVerifiedAt=connected["lastVerifiedAt"],
    )
    check(online["lastVerifiedAt"] is not None and host.channels, "verified loopback fixture")
    await check_list(member, [online])
    await check_list(admin, [])
    await unavailable(admin, target)
    await blocked(admin, target, host)
    forged = {"X-User-Id": view["user"]["id"], "X-RC-Workspace": view["workspace"]["id"]}
    check(not success(await admin.get("targets", headers=forged))["items"], "admin cannot impersonate owner")

    with db:
        hidden = [
            seed(db, view, "retired", kind="local"),
            seed(db, view, "missing", role=None),
        ]
        masked = [
            seed(db, view, "A-read", role="read", binding=(target, 1)),
            seed(db, view, "C-disabled", status="disabled", binding=(target, 1)),
            seed(db, view, "B-revoked", binding=(target, 0)),
            seed(db, view, "B-placeholder"),
        ]
        failed = seed(db, view, "D-failed", binding=(target, 1))
    visible_failure = failed | {"manageable": True, "connectionState": "failed", "lastVerifiedAt": 1.5}
    await check_list(member, [online, visible_failure, *masked])
    for item in hidden:
        await unavailable(member, item["id"])
    for item in masked + hidden:
        await blocked(member, item["id"], host)

    policy(db, target)
    before = len(host.auth)
    denied(await admin.post(ENROLL, json=host.enrollment(False)), 409)
    check(len(host.auth) == before, "new enrollment bypassed ownership policy")
    # A claim for another binding cannot authorize this target.
    await check_list(member, [online, failed, *masked])
    await blocked(member, failed["id"], host)
    check(success(await member.get(f"targets/{target}/status"))["state"] == "online", "matching claim")

    # The live transport still exists when authority changes.
    with db:
        db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (target,))
    read = summary(target, online["label"], role="read")
    await check_list(member, [read, failed, *masked])
    await blocked(member, target, host)
    with db:
        db.execute("UPDATE target_grants SET role='owner' WHERE target_id=?", (target,))
        db.execute("DELETE FROM socket_claims")
    no_claim = summary(target, online["label"])
    await check_list(member, [no_claim, failed, *masked])
    await blocked(member, target, host)
    with db:
        extra = [seed(db, view, "Z-equal") for _ in range(125)]
    await check_list(member, [no_claim, failed, *masked, *extra])
    check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    host = Fixture(root)
    host.pending = None
    host.running = False
    host.loaded.clear()
    async with host.listen():
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (temporary, cert, path), closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, temporary) as admin:
                await rotate(admin, temporary, secrets.token_urlsafe(24))
                password = secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": password}))
                async with login(url, cert.parent, password, "worker") as member:
                    view = await rotate(member, password, secrets.token_urlsafe(24))
                    await verify(db, admin, member, view, host)
    print("PASS", "Rust" if binary else "Python", "F04-007 visibility, authority, claims", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
