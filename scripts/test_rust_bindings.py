"""F04-008/009. Real TLS and SSH, two private Web identities, synthetic shared App Server."""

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
from rust_fixture import ACTIVE, ENROLL, SAVED, Fixture, login, success
from test_rust_accounts import USERS, rotate
from test_rust_scopes import denied
from test_rust_visible import blocked, seed


class Host(Fixture):
    during_catalog = None
    catalog_reply = None

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("archived") is True:
            check(params["currentAccountOnly"] and params["useStateDbOnly"], "archived preference check")
            return {"data": []}
        if self.during_catalog and method == "thread/list":
            change, self.during_catalog = self.during_catalog, None
            change()
        if self.catalog_reply is not None and method == "thread/list":
            check(params["useStateDbOnly"] and params["currentAccountOnly"], "read-only account verification")
            reply, self.catalog_reply = self.catalog_reply, None
            return reply
        return await super().rpc(ws, method, params)

    @property
    def pin(self):
        return self.key.export_public_key().decode().strip()


async def refused(client, host):
    before = len(host.auth)
    denied(await client.post(ENROLL, json=host.enrollment()), 409)
    check(len(host.auth) == before, "rejected registration reached SSH")


def pending(db, owner, host, *, pin=None, login_name=None):
    ident = str(uuid4())
    with db:
        db.execute(
            """INSERT INTO approved_bindings VALUES(?,?,?,'reserved','127.0.0.1',?,?,?,?,1,NULL,unixepoch())""",
            (
                ident,
                owner["workspace"]["id"],
                owner["user"]["id"],
                host.port,
                login_name or host.login,
                host.expected_path,
                pin or host.pin,
            ),
        )
    return ident


async def shared(db, admin, member, owner, host, alias, rust):
    other_pin = host.client.export_public_key().decode().strip()
    for conflict in ({"pin": other_pin}, {"login_name": "other"}):
        approval = pending(db, owner, host, **conflict)
        await refused(member, host)
        with db:
            db.execute("UPDATE approved_bindings SET enabled=0 WHERE id=?", (approval,))
    approval = pending(db, owner, host)
    await refused(member, alias)
    first, second = await asyncio.gather(
        admin.post(ENROLL, json=host.enrollment()), member.post(ENROLL, json=host.enrollment())
    )
    a, b = success(first), success(second)
    check(a["catalogEmpty"] is False and b["catalogEmpty"] is False, "shared nonempty catalog")
    check(first.status_code == second.status_code == 201 and len(host.auth) == 2, "separate SSH logins")
    check(a["binding"]["id"] == approval and a["binding"]["label"] == "reserved", "pending approval")
    check(a["connectionEpoch"] != b["connectionEpoch"] and len(host.clients) == 2, "separate RPC leases")
    left, right = a["targetId"], b["targetId"]
    check(left != right and approval != b["binding"]["id"], "distinct bindings")
    counts = db.execute(
        """SELECT COUNT(DISTINCT ciphertext),COUNT(DISTINCT user_id),COUNT(DISTINCT workspace_id),
            COUNT(DISTINCT binding_id) FROM target_passwords WHERE target_id IN (?,?)""",
        (left, right),
    ).fetchone()
    check(counts == (2, 2, 2, 2), "owner-bound encrypted credentials")
    await refused(member, host)
    await blocked(admin, right, host)
    await blocked(member, left, host)
    scopes = set()
    for client, target, thread in ((admin, left, ACTIVE), (member, right, SAVED)):
        path = f"targets/{target}"
        threads = success(await client.get(path + "/threads"))["threads"]
        check({t["id"] for t in threads} == {ACTIVE, SAVED}, "shared current-account catalog")
        prefs = success(await client.get(path + "/preferences"))
        scopes.add(prefs["scope"])
        check(prefs["data"]["pins"] == [], "initial pins")
        body = dict(
            connectionEpoch=prefs["epoch"],
            scope=prefs["scope"],
            revision=prefs["revision"],
            data={"pins": [thread]},
        )
        success(await client.patch(path + "/preferences", json=body))
    check(len(scopes) == 2, "independent preference scopes")
    for client, target, thread in ((admin, left, ACTIVE), (member, right, SAVED)):
        prefs = success(await client.get(f"targets/{target}/preferences"))
        check(prefs["data"]["pins"] == [thread], "independent preference readback")
    success(await admin.post(f"targets/{left}/disconnect", json={"connectionEpoch": a["connectionEpoch"]}))
    check(success(await member.get(f"targets/{right}/status"))["state"] == "online", "private disconnect")
    with db:
        db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (right,))
    await blocked(member, right, host)
    with db:
        db.execute("UPDATE target_grants SET role='owner' WHERE target_id=?", (right,))
        db.execute("UPDATE approved_bindings SET enabled=0 WHERE target_id=?", (right,))
    await blocked(member, right, host)

    # Disabled bindings release their address but their remaining granted
    # targets still count towards the per-owner 128-target limit.
    with db:
        db.execute("UPDATE approved_bindings SET enabled=0 WHERE target_id=?", (left,))
        for _ in range(126):
            seed(db, owner, "capacity fixture", binding=(left, 1))
    last = success(await admin.post(ENROLL, json=host.enrollment(False)))
    with db:
        db.execute("UPDATE approved_bindings SET enabled=0 WHERE target_id=?", (last["targetId"],))
    before = len(host.auth)
    denied(await admin.post(ENROLL, json=host.enrollment(False)), 409)
    if rust:
        check(len(host.auth) == before, "full target capacity reached SSH")
    count = db.execute("SELECT COUNT(*) FROM target_grants WHERE user_id=?", (owner["user"]["id"],))
    check(count.fetchone()[0] == 128, "target capacity")


def inventory(db, owner, host, alias, *, invalid=False):
    # Install only synthetic schema-25 rows in this service's own fresh database.
    hosts = (host, alias)
    data = {
        "hosts": [{"id": "host", "endpoints": [f"[127.0.0.1]:{item.port}" for item in hosts]}],
        "sockets": [
            {
                "id": "socket",
                "host": "host",
                "user_id": owner["user"]["id"],
                "workspace_id": str(uuid4()) if invalid else owner["workspace"]["id"],
                "linux_user": host.login,
                "paths": [host.expected_path],
            }
        ],
    }
    pins = [["127.0.0.1", item.port, item.pin] for item in hosts]
    with db:
        db.execute(
            "INSERT OR REPLACE INTO socket_policy VALUES(1,?,?,?)",
            (str(uuid4()), json.dumps(data), json.dumps(pins)),
        )


async def exclusive(db, admin, member, owner, host, alias, rust):
    inventory(db, owner, host, alias)
    policy = success(await admin.get("enrollment-policy"))
    check(not policy["firstUseAvailable"] and not policy["windowsAvailable"], "exclusive policy")
    await refused(member, host)
    host.during_catalog = lambda: inventory(db, owner, host, alias, invalid=True)
    denied(await admin.post(ENROLL, json=host.enrollment()), 409)
    check(host.during_catalog is None and len(host.auth) == 1, "changed policy during verification")
    for table in ("targets", "approved_bindings", "socket_claims", "target_passwords"):
        check(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, "atomic registration")
    await refused(admin, host)
    inventory(db, owner, host, alias)
    if rust:
        host.loaded.add(ACTIVE)
        host.during_catalog = lambda: inventory(db, owner, host, alias, invalid=True)
        denied(await admin.post(ENROLL, json=host.enrollment()), 409)
        check(not host.calls("thread/resume"), "revoked while scanning loaded threads")
        host.loaded.clear()
        inventory(db, owner, host, alias)
    host.catalog_reply = {"data": [{}]}
    denied(await admin.post(ENROLL, json=host.enrollment()), 409)
    check(not db.execute("SELECT 1 FROM targets").fetchall(), "unverified catalog published")
    host.catalog_reply = {"data": [], "nextCursor": "more"}
    view = success(await admin.post(ENROLL, json=host.enrollment()))
    check(view["catalogEmpty"] is None, "partial page does not prove an empty catalog")
    target = view["targetId"]
    check(
        db.execute("SELECT * FROM socket_claims").fetchall() == [("socket", view["binding"]["id"])],
        "published claim",
    )
    await refused(admin, alias)
    await refused(member, alias)
    await blocked(member, target, host)
    if rust:
        with db:
            db.execute("UPDATE socket_policy SET pins='[]'")
        await blocked(admin, target, host)
        await refused(admin, alias)
        inventory(db, owner, host, alias)
        with db:
            db.execute("UPDATE socket_policy SET inventory='{}'")
        await blocked(admin, target, host)
        inventory(db, owner, host, alias)
        # A claim row for a different socket must never authorize access even
        # when a damaged fixture still references the correct binding id.
        with db:
            db.execute("UPDATE socket_claims SET socket_id='another'")
        await blocked(admin, target, host)
        check(not success(await admin.get("targets"))["items"][0]["manageable"], "mismatched claim")
    with db:
        db.execute("DELETE FROM socket_claims")
    await blocked(admin, target, host)
    check(not success(await admin.get("approved-bindings"))["items"], "missing claim")


async def run(root, binary, dist, scenario):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    host, alias = Host(root / "primary"), Host(root / "alias")
    for item in (host, alias):
        item.pending = None
        item.running = False
        item.loaded.clear()
    if scenario is shared:
        alias.key = host.key
    async with host.listen(), alias.listen():
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((item.root / "known_hosts").read_bytes() for item in (host, alias)))
        pins.chmod(0o600)
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as admin:
                owner = await rotate(admin, initial, secrets.token_urlsafe(24))
                password = secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "worker", "password": password}))
                async with login(url, cert.parent, password, "worker") as member:
                    await rotate(member, password, secrets.token_urlsafe(24))
                    await scenario(db, admin, member, owner, host, alias, bool(binary))
                    check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
                    check(not host.unexpected and not alias.auth, "unexpected native operation")
    print("PASS", "Rust" if binary else "Python", "F04-008/009", scenario.__name__, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for scenario in (shared, exclusive):
        for binary in (None, args.binary.resolve(strict=True)):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), scenario))
    finish()
