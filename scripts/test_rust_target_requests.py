"""P1-02 target requests and optional P1-03 offline handoff in disposable state.

Run the Python reference alone by omitting the binary. Python uses in-memory
ASGI and blocks SSH. The optional Rust candidate serves only loopback HTTPS,
without configured login credentials or any SSH operations.
"""

import argparse
import asyncio
from contextlib import asynccontextmanager, closing, contextmanager, redirect_stdout
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
from unittest.mock import patch
from uuid import UUID, uuid4

import asyncssh
import httpx

from codex_rc.instance import instance_locks
from codex_rc.passwords import hash_password
from codex_rc.server.config import ServerConfig, initialize_private_directory
from codex_rc.server.provision import provision
from codex_rc.server.web import create_app
from rust_cli import free_port
from rust_contract import async_response, finish
from rust_diff import check, private_environment, start_rust
from rust_fixture import login, success
from rust_target_guards import reference_guards
from test_rust_accounts import USERS, rotate
from test_rust_visible import check_list, seed

ROUTE = "environment-requests"
ORIGIN = "https://127.0.0.1:6202"
ENDPOINT = dict(
    label="Lab", address="2001:db8::4", port=2222, linuxUser="worker", socketPath="/fixture/control"
)
DENIED = "已达到登记数量上限。"


def no_ssh(*args, **kwargs):
    raise AssertionError("SSH transport during request handling")


@asynccontextmanager
async def reference_login(app, password, user="admin"):
    async with httpx.AsyncClient(
        base_url=ORIGIN + "/api/v2/",
        headers={"Origin": ORIGIN},
        transport=httpx.ASGITransport(app=app),
        trust_env=False,
        event_hooks={"response": [async_response]},
    ) as client:
        version = success(await client.get("auth/session"))["loginVersion"]
        success(
            await client.post(
                "auth/login", headers={"X-RC-Login": version}, json={"username": user, "password": password}
            )
        )
        client.headers["X-RC-Device"] = success(await client.get("auth/session"))["deviceId"]
        yield client


@asynccontextmanager
async def service(root, binary, dist, *, direct=False):
    state = root / "state"
    if binary:
        port = free_port()
        profile = root / "test.toml"
        settings = f"port={port}\nconfig_dir='state'\n"
        if direct:
            settings += "ssh_direct_only=true\nssh_auto_first_use_networks=['10.23.4.0/24']\n"
        profile.write_text(settings)
        profile.chmod(0o600)
        with start_rust(root, port, binary) as (initial, cert, path):
            yield initial, path, lambda *args: login(f"https://127.0.0.1:{port}", cert.parent, *args)
        return
    key = initialize_private_directory(state)
    path = state / "central.sqlite3"
    fresh = not path.exists()
    config = ServerConfig(
        path,
        key,
        frozenset({ORIGIN}),
        state / "tls.crt",
        state / "tls.key",
        dist,
        ssh_direct_only=direct,
        ssh_auto_first_use_networks=("10.23.4.0/24",) if direct else (),
    )
    app = create_app(config)
    app.state.connections.transport_factory = no_ssh
    try:
        initial = None
        if fresh:
            initial = secrets.token_urlsafe(24)
            app.state.repository.bootstrap_admin("admin", hash_password(initial), must_change_password=True)
        with patch.object(asyncssh, "connect", no_ssh), patch.object(asyncssh, "get_server_host_key", no_ssh):
            yield initial, path, lambda *args: reference_login(app, *args)
    finally:
        await app.state.connections.close()


def valid_id(value):
    return value and str(UUID(value)) == value


async def request(client, **changes):
    response = await client.post(ROUTE, json=ENDPOINT | changes)
    check("x-rc-stub" not in response.headers, "request placeholder")
    return success(response)


async def refuse(client, change, status, detail=None):
    response = await client.post(ROUTE, json=ENDPOINT | change)
    check(response.status_code == status, "request validation")
    if detail:
        check(response.json()["detail"] == detail, "request refusal reason")


async def items(client, route=ROUTE):
    response = await client.get(route)
    check("x-rc-stub" not in response.headers, "list placeholder")
    return success(response)["items"]


def policy(view):
    return {
        "hosts": [{"id": "machine", "endpoints": ["[2001:db8::4]:2222"]}],
        "sockets": [
            dict(
                id="control",
                host="machine",
                user_id=view["user"]["id"],
                workspace_id=view["workspace"]["id"],
                linux_user="worker",
                paths=[ENDPOINT["socketPath"]],
            )
        ],
    }


async def proposals(db, owner, view, other, key, handoff, binary):
    for change in (
        {"label": " "},
        {"label": "A\nB"},
        {"label": "字" * 121},
        {"address": "hostname"},
        {"address": "2001:0db8::4"},
        {"port": 0},
        {"port": 65536},
        {"linuxUser": "root"},
        {"linuxUser": "domain\\user"},
        {"socketPath": "relative"},
        {"socketPath": "/x/../y"},
        {"socketPath": "/x//y"},
        {"socketPath": "/" + "字" * 36},
        {"hostKey": key},
    ):
        await refuse(owner, change, 422)
    check(not await items(owner), "invalid requests have no side effects")
    result = await request(owner, label="  Lab  ")
    ident = result["requestId"]
    check(valid_id(ident) and result["approvalId"] is None, "new request id")
    check(await items(owner) == [dict(id=ident, **ENDPOINT)], "canonical request")
    check(not await items(other), "foreign pending request hidden")
    check(
        not await items(owner, "approved-bindings") and not await items(owner, "targets"),
        "no approval or target",
    )
    check(
        db.execute(
            "SELECT user_id,device_id,object_id,outcome FROM audit WHERE action='environment.request'"
        ).fetchall()
        == [(view["user"]["id"], view["deviceId"], ident, "success")],
        "request audit",
    )
    # The equivalent and conflicting owners must be checked even when
    # the exact request already exists.
    duplicate = await request(other)
    check(valid_id(duplicate["requestId"]) and duplicate != result, "independent owners")
    with db:
        db.execute(
            "INSERT INTO socket_policy VALUES(1,?,?,?)",
            (str(uuid4()), json.dumps(policy(view)), json.dumps([[ENDPOINT["address"], 2222, key]])),
        )
    await refuse(other, {}, 409, DENIED)
    check(await request(owner, label="Other") == result, "existing request reused")
    await refuse(owner, {"linuxUser": "different"}, 409, DENIED)
    unknown = await request(owner, socketPath="/fixture/unknown")
    check(valid_id(unknown["requestId"]), "unknown path can be submitted")
    with db:
        db.execute("DELETE FROM socket_policy")
    candidate = await asyncio.gather(
        *(request(owner, address="192.0.2.4", socketPath="/" + "a" * 106) for _ in range(3))
    )
    check(
        all(x == candidate[0] for x in candidate) and valid_id(candidate[0]["requestId"]),
        "concurrent duplicate requests",
    )
    check(len(await items(owner)) == 3, "duplicate rows")
    uid, wid = view["user"]["id"], view["workspace"]["id"]
    synthetic = str(uuid4())
    with db:
        db.executemany(
            "INSERT INTO environment_requests VALUES(?,?,?,?,?,?,?,?,?)",
            [
                (str(uuid4()), wid, uid, "Capacity", "192.0.2.5", n, "worker", "/fixture/limit", n)
                for n in range(1, 97)
            ],
        )
        db.execute(
            "INSERT INTO approved_bindings VALUES(?,?,?,?,?,?,?,?,?,1,NULL,0)",
            (synthetic, wid, uid, "Approved", "2001:db8::4", 2222, "worker", "/fixture/approved", key),
        )
    last = await request(owner, socketPath="/" + "字" * 35)
    check(valid_id(last["requestId"]) and len(await items(owner)) == 100, "100 requests")
    await refuse(owner, {"socketPath": "/fixture/overflow"}, 409, DENIED)
    check(await request(owner) == result, "reuse before capacity")
    check(
        await request(owner, socketPath="/fixture/approved") == dict(approvalId=synthetic, requestId=None),
        "approval before capacity",
    )
    with db:
        db.execute("DELETE FROM environment_requests WHERE label='Capacity'")
        db.execute("UPDATE approved_bindings SET enabled=0 WHERE id=?", (synthetic,))
    check(
        valid_id((await request(owner, socketPath="/fixture/approved"))["requestId"]),
        "disabled approval not reused",
    )
    if handoff:
        route = f"{ROUTE}/{unknown['requestId']}"
        check((await other.delete(route)).status_code == 404, "foreign cancellation")
        if binary:
            db.execute("""CREATE TRIGGER fail_cancel BEFORE INSERT ON audit
                WHEN NEW.action='environment.cancel' BEGIN SELECT abs(-9223372036854775808); END""")
            try:
                check((await owner.delete(route)).status_code >= 500, "cancel audit failure")
            finally:
                db.execute("DROP TRIGGER fail_cancel")
            check(any(x["id"] == unknown["requestId"] for x in await items(owner)), "cancel rollback")
        check(success(await owner.delete(route)) == {"accepted": True}, "cancel own")
        check((await owner.delete(route)).status_code == 404, "already cancelled")
        check(all(x["id"] != unknown["requestId"] for x in await items(owner)), "removed pending")
        check(
            db.execute(
                "SELECT object_id,user_id,device_id FROM audit WHERE action='environment.cancel'"
            ).fetchall()
            == [(unknown["requestId"], uid, view["deviceId"])],
            "single owner cancellation audit",
        )
    check(await items(owner, "targets") == [], "pending never grants access")
    check(not db.execute("SELECT 1 FROM connection_attempts").fetchall(), "no connection attempt")
    with db:
        masked = [seed(db, view, "Disabled", status="disabled"), seed(db, view, "Read", role="read")]
    await check_list(owner, masked)
    for row in masked:
        check((await owner.get("targets/" + row["id"] + "/status")).status_code == 404, "disabled actions")
    return ident


def command(binary, path, *args, ok=True):
    if binary:
        result = subprocess.run(
            [binary, "--data-dir", path.parent, *args],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
        )
        check((result.returncode == 0) == ok, "candidate offline result")
        return result.stdout.decode().strip()
    with (
        patch.dict(os.environ, {"CODEX_RC_CENTRAL_DIR": str(path.parent)}),
        redirect_stdout(io.StringIO()) as output,
    ):
        try:
            code = provision(list(map(str, args)))
        except ValueError:
            check(not ok, "reference offline result")
            return ""
    check(code == 0 and ok, "reference CLI")
    return output.getvalue().strip()


@contextmanager
def held_lock(binary, path):
    if binary:
        with (path.parent / "rust-server.lock").open("r+b") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
    else:
        with instance_locks(path):
            yield


def offline_rollback(binary, path, action, *args):
    """Reject the last write in a CLI transaction, after ownership or binding changes."""
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:

        def snapshot():
            tables = (
                "socket_policy",
                "socket_claims",
                "approved_bindings",
                "targets",
                "environment_requests",
                "audit",
            )
            return tuple(db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall() for table in tables)

        before = snapshot()
        db.execute(f"""CREATE TRIGGER reject_offline BEFORE INSERT ON audit
                    WHEN NEW.action='{action}' BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END""")
        try:
            if binary:
                command(binary, path, *args, ok=False)
            else:
                try:
                    command(binary, path, *args, ok=False)
                except sqlite3.IntegrityError:
                    pass
            check(snapshot() == before, "offline rollback")
        finally:
            db.execute("DROP TRIGGER reject_offline")


def inspect(binary, path, view, key, handoff):
    root = path.parent.parent
    manifest = root / "inventory.toml"
    pins = root / "pins"
    public = root / "public"
    public.write_text(key + "\n")
    pins.write_text("[2001:db8::4]:2222 " + key + "\n")
    manifest.write_text(f"""[[hosts]]
id="machine"
endpoints=["[2001:db8::4]:2222"]
[[sockets]]
id="control"
host="machine"
user_id="{view["user"]["id"]}"
workspace_id="{view["workspace"]["id"]}"
linux_user="worker"
paths=["/fixture/control"]
""")
    for file in (manifest, pins, public):
        file.chmod(0o600)
    sources = ("--inventory", manifest, "--known-hosts", pins)

    def snapshot():
        return hashlib.sha256(path.read_bytes()).digest(), path.stat().st_mtime_ns

    before = snapshot()
    report = json.loads(command(binary, path, "check-socket-owners", *sources))["items"]
    check(
        all(set(item) == {"type", "id", "status", "reason"} for item in report), "redacted ownership report"
    )
    check(
        {x["reason"] for x in report}
        == {"pending_approval", "unknown_socket", "unknown_host", "owner_mismatch"},
        "inventory reasons",
    )
    with pins.open("a") as f:
        other = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        f.write("[2001:db8::4]:2222 " + other)
    command(binary, path, "check-socket-owners", *sources, ok=False)
    pins.write_text("[2001:db8::4]:2223 " + key + "\n")
    command(binary, path, "check-socket-owners", *sources, ok=False)
    check(snapshot() == before, "read-only assessment")
    if not handoff:
        return None
    pins.write_text("[2001:db8::4]:2222 " + key + "\n")
    with held_lock(binary, path):
        command(binary, path, "activate-socket-owners", *sources, ok=False)
    check(snapshot() == before, "exclusive activation")
    command(binary, path, "activate-socket-owners", *sources)
    approval = (
        "approve-target",
        "--user",
        "worker",
        "--label",
        "Offline",
        "--address",
        "2001:db8::4",
        "--port",
        "2222",
        "--linux-user",
        "worker",
        "--host-key-file",
        public,
        "--socket-path",
    )
    command(binary, path, *approval, "/fixture/unknown", ok=False)
    for bad_key in (key + "\n" + key, key.ljust(4097), other):
        public.write_text(bad_key)
        command(binary, path, *approval, ENDPOINT["socketPath"], ok=False)
    public.write_text(key + "\n")
    # Only Rust locks for approval and audits inside that transaction.
    if binary:
        with held_lock(binary, path):
            command(binary, path, *approval, ENDPOINT["socketPath"], ok=False)
        offline_rollback(binary, path, "binding.approve", *approval, ENDPOINT["socketPath"])
    accepted = command(binary, path, *approval, ENDPOINT["socketPath"])
    check(
        valid_id(accepted) and accepted == command(binary, path, *approval, ENDPOINT["socketPath"]),
        "repeat approval",
    )
    check(
        [
            x["reason"]
            for x in json.loads(command(binary, path, "check-socket-owners"))["items"]
            if x["type"] == "binding"
        ]
        == ["matches_inventory"],
        "active inventory",
    )
    return accepted, (*approval, ENDPOINT["socketPath"])


def reclassify(binary, path, view, approval, approve):
    # Attach an inert synthetic target to verify that revocation disables
    # both rows without using the later Web claim route.
    root = path.parent.parent
    manifest = root / "inventory.toml"
    args = ("activate-socket-owners", "--inventory", manifest, "--known-hosts", root / "pins")
    original = manifest.read_text()
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            target = seed(db, view, "Offline fixture")["id"]
            db.execute("UPDATE approved_bindings SET target_id=? WHERE id=?", (target, approval))

        def status():
            return db.execute(
                """SELECT b.enabled,t.status,c.socket_id,p.revision
                FROM approved_bindings b JOIN targets t ON t.id=b.target_id
                LEFT JOIN socket_claims c ON c.binding_id=b.id CROSS JOIN socket_policy p
                WHERE b.id=?""",
                (approval,),
            ).fetchone()

        baseline = status()
        check(baseline[:3] == (1, "unconfigured", "control"), "claimed inventory")
        manifest.write_text(original.replace(view["user"]["id"], str(uuid4())))
        command(binary, path, *args, ok=False)
        check(status() == baseline, "invalid inventory rollback")
        manifest.write_text(original)
        command(binary, path, *args)
        check(status()[:3] == baseline[:3] and status()[3] != baseline[3], "unchanged claim retained")
        manifest.write_text(original.replace('id="control"', 'id="replacement"'))
        offline_rollback(binary, path, "socket_policy.activate", *args)
        command(binary, path, *args)
        check(status()[:3] == (0, "disabled", None), "changed canonical id cannot acquire old binding")
        manifest.write_text(original)
        command(binary, path, *args)
        check(status()[:3] == (0, "disabled", None), "no revival on rollback")
        check(
            db.execute(
                "SELECT outcome FROM audit WHERE action='binding.revoke' AND object_id=?", (approval,)
            ).fetchall()
            == [("ownership_changed",)],
            "single revocation audit",
        )
        for change in (
            original.replace("/fixture/control", "/fixture/unrelated"),
            original.replace('linux_user="worker"', 'linux_user="unrelated"'),
        ):
            ident = command(binary, path, *approve)
            check(valid_id(ident) and ident != approval, "fresh explicit approval")
            manifest.write_text(change)
            command(binary, path, *args)
            manifest.write_text(original)
            command(binary, path, *args)
            check(
                db.execute(
                    """SELECT b.enabled,c.socket_id FROM approved_bindings b
                LEFT JOIN socket_claims c ON c.binding_id=b.id WHERE b.id=?""",
                    (ident,),
                ).fetchone()
                == (0, None),
                "lost or conflicting claims stay disabled",
            )
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "activation foreign keys")


async def audit_failure(db, owner):
    db.execute("""CREATE TRIGGER fail_request BEFORE INSERT ON audit
        WHEN NEW.action='environment.request' BEGIN SELECT abs(-9223372036854775808); END""")
    try:
        result = await owner.post(ROUTE, json=ENDPOINT)
        check(result.status_code >= 500, "audit failure must refuse the request")
    finally:
        db.execute("DROP TRIGGER fail_request")
    check(not await items(owner), "no pending request after audit rollback")


async def defaults(root, binary, dist):
    async with service(root, binary, dist) as (_, path, _):
        pass
    public = root / "key.pub"
    public.write_text(
        asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip().ljust(4096)
    )
    public.chmod(0o600)
    args = (
        "approve-target",
        "--host-key-file",
        public,
        "--address",
        "192.0.2.9",
        "--linux-user",
        "worker",
        "--user",
    )
    command(binary, path, *args, "unknown", ok=False)
    for bad in ["/", "/x/../y", "relative", "/" + "界" * 36]:
        command(binary, path, *args, "admin", "--socket-path", bad, ok=False)
    ident = command(binary, path, *args, "admin")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        check(
            db.execute("SELECT id,label,port,socket_path,target_id FROM approved_bindings").fetchall()
            == [
                (
                    ident,
                    "worker@192.0.2.9",
                    22,
                    "/home/worker/.codex/app-server-control/app-server-control.sock",
                    None,
                )
            ],
            "default approval values, no implicit target",
        )


async def direct_only(root, binary, dist):
    async with (
        service(root, binary, dist, direct=True) as (initial, path, login_as),
        login_as(initial) as admin,
    ):
        await rotate(admin, initial, secrets.token_urlsafe(24))
        await refuse(admin, {}, 409, "请通过 SSH 验证并直接连接运行环境。")
        check(not await items(admin), "direct-only deployment")
        probe = dict(address="127.0.0.1", port=2222, linuxUser="worker")

        async def rejected(detail):
            result = await admin.post("ssh-host-check", json=probe)
            check(result.status_code == 403 and result.json()["detail"] == detail, "first-use prerequisites")

        await rejected("此地址不在允许首次连接的 SSH 网段内。")
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
            db.execute(
                "INSERT INTO socket_policy VALUES(1,?,?,?)", (str(uuid4()), '{"hosts":[],"sockets":[]}', "[]")
            )
        await rejected("当前部署使用预先核验的 SSH 主机。")
    print("PASS", "Rust" if binary else "Python", "direct-only and inventory gates", flush=True)


async def run(root, binary, dist, handoff):
    key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()
    password = secrets.token_urlsafe(24)
    async with service(root, binary, dist) as (initial, path, login_as), login_as(initial) as admin:
        await rotate(admin, initial, secrets.token_urlsafe(24))
        temp = secrets.token_urlsafe(24)
        success(await admin.post(USERS, json={"username": "worker", "password": temp}))
        async with login_as(temp, "worker") as owner:
            view = await rotate(owner, temp, password)
            with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                if binary:
                    await audit_failure(db, owner)
                pending = await proposals(db, owner, view, admin, key, handoff, binary)
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "request foreign keys")
    result = inspect(binary, path, view, key, handoff)
    if handoff:
        accepted, approve = result
        async with service(root, binary, dist) as (_, _, login_as), login_as(password, "worker") as worker:
            remaining = await items(worker)
            check(remaining and all(x["id"] != pending for x in remaining), "only matching proposal removed")
            approvals = await items(worker, "approved-bindings")
            check(
                len(approvals) == 1 and approvals[0]["id"] == accepted and approvals[0]["targetId"] is None,
                "unclaimed approval",
            )
            check(
                await request(worker) == dict(approvalId=accepted, requestId=None), "offline approval reuse"
            )
            check(len(await items(worker, "targets")) == 2, "approval does not claim")
        reclassify(binary, path, view, accepted, approve)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "target proposals, privacy, capacity, pins, ownership",
        "+ offline handoff" if handoff else "",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument(
        "--handoff", action="store_true", help="also exercise cancellation, offline activation and approval"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        asyncio.run(reference_guards(Path(tmp)))
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), args.handoff))
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(direct_only(Path(tmp), binary, args.dist.resolve(strict=True)))
        if args.handoff:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(defaults(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
