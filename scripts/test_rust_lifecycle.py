"""P0-02B. Account lifecycle checks against two independent HTTPS services and synthetic SSH."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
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

ADMIN = {"platformRole": "admin"}
MEMBER = {"platformRole": "user"}
GENERATED = USERS + "/generated"


def error(response, status):
    check(response.status_code == status, (response.request.url.path, response.status_code, status))
    check("x-rc-stub" not in response.headers, "placeholder response")
    check(set(response.json()) == {"code", "detail", "requestId"}, "error response")


async def private_profile(actor, policy):
    for capability in ("browser-login", "future-capability", "%20", "&capabilities=last"):
        probe = await actor.get("auth/session?capabilities=" + capability, headers={"X-RC-Device": "stale"})
        check(success(probe) == {"authenticated": False, "sharedLogin": True}, "anonymous capability")
        check("set-cookie" not in probe.headers, "unexpected cookie")
    view = success(await actor.get("auth/session?capabilities="))
    check(view["initialPasswordPolicy"] == policy and view["canOffboard"], "admin policy")
    return view["user"]["id"]


async def generation(actor, url, tls, db, owner):
    body = {"username": "Extra-admin", **ADMIN}
    password = secrets.token_urlsafe(24)
    error(await actor.post(USERS, json=body | {"password": password}), 422)
    error(await actor.post(GENERATED, json=body | {"password": password}), 422)
    response = await actor.post(GENERATED, json=body)
    check(response.status_code == 201, "generated user")
    created = success(response)
    temporary, user = created["initialPassword"], created["user"]
    check(len(temporary) == 32 and user["username"] == "extra-admin", "generated password")
    check(user["mustChangePassword"] and user["platformRole"] == "admin", "pending admin")
    error(await actor.post(GENERATED, json=body), 409)
    listing = await actor.get(USERS)
    check(temporary not in listing.text and "initialPassword" not in listing.text, "password readback")
    self_path = USERS + "/" + owner
    error(await actor.patch(self_path + "/role", json=MEMBER), 409)
    error(await actor.post(self_path + "/temporary-password", json={"password": password}), 409)
    error(await actor.post(self_path + "/offboard"), 409)
    async with (
        login(url, tls, temporary, user["username"]) as first,
        login(url, tls, temporary, user["username"]) as second,
    ):
        error(await first.get(USERS), 403)
        view = await rotate(first, temporary, password)
        check(view["canOffboard"] and view["initialPasswordPolicy"] == "random", "new admin policy")
        error(await second.get(USERS), 401)
        check(not success(await first.get("targets"))["items"], "admin target isolation")
        success(await first.get(USERS))
        check(
            db.execute("SELECT COUNT(*) FROM web_sessions WHERE user_id=?", (user["id"],)).fetchone() == (1,),
            "single replacement",
        )
        db.execute(
            "INSERT INTO account_tickets VALUES(?, 'invite', 'unclaimed', NULL, ?, ?, 9999999999)",
            (str(uuid4()), user["id"], str(uuid4())),
        )
        subject = USERS + "/" + user["id"]
        success(
            await actor.post(subject + "/temporary-password", json={"password": secrets.token_urlsafe(24)})
        )
        error(await first.get(USERS), 401)
        check(
            not db.execute("SELECT 1 FROM account_tickets WHERE issuer=?", (user["id"],)).fetchone(),
            "issuer cleanup",
        )
    audits = db.execute("SELECT action FROM audit WHERE object_id=? ORDER BY id", (user["id"],)).fetchall()
    check(
        audits == [("user.create",), ("platform.promote",), ("account.password.temporary",)],
        "new admin audit",
    )
    check(temporary not in str(db.execute("SELECT * FROM audit").fetchall()), "credential leak")


async def wait_disconnected(host):
    async with asyncio.timeout(8):
        while host.channels:
            await asyncio.sleep(0.05)


async def offboard(actor, worker, db, host, subject, user, view):
    target = success(await worker.post(ENROLL, json=host.enrollment(remember=True)))["targetId"]
    check(bool(host.channels), "fixture is connected")
    db.execute(
        """INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,action,
           fingerprint,state,created_at,updated_at) VALUES(?,?,?,'pending','thread','message',
           'fixture','submitting',unixepoch(),unixepoch())""",
        (target, view["workspace"]["id"], user),
    )
    db.execute("""CREATE TRIGGER fail_departure BEFORE DELETE ON target_grants
                  BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    error(await worker.post(subject + "/offboard"), 403)
    error(await actor.post(subject + "/offboard"), 503)
    check(
        bool(host.channels) and success(await worker.get("targets"))["items"], "failed retirement rolled back"
    )
    db.execute("DROP TRIGGER fail_departure")
    closed = success(await actor.post(subject + "/offboard"))
    check(closed["departed"] and not closed["enabled"], "permanent departure")
    await wait_disconnected(host)
    check(success(await actor.post(subject + "/offboard")) == closed, "idempotent departure")
    error(await worker.get("targets"), 401)
    error(await actor.patch(subject, json={"enabled": True}), 409)
    error(await actor.patch(subject + "/role", json=ADMIN), 409)
    for table in ("target_grants", "target_passwords"):
        check(not db.execute(f"SELECT 1 FROM {table} WHERE user_id=?", (user,)).fetchone(), "removed access")
    check(
        db.execute("SELECT status FROM targets WHERE id=?", (target,)).fetchone() == ("disabled",),
        "target disabled",
    )
    check(
        db.execute(
            "SELECT state FROM central_operations WHERE target_id=? AND operation_id='pending'", (target,)
        ).fetchone()
        == ("unknown",),
        "unknown receipt",
    )
    check(
        not any(host.calls(m) for m in ("thread/archive", "thread/delete", "turn/interrupt")),
        "native mutation",
    )


async def lifecycle(actor, url, tls, db, owner, host):
    name = "fixture-member"
    initial, password, temporary = [secrets.token_urlsafe(24) for _ in range(3)]
    created = success(await actor.post(USERS, json={"username": name, "password": initial}))
    user = created["id"]
    subject = USERS + "/" + user
    role = subject + "/role"
    reset = subject + "/temporary-password"
    error(await actor.patch(role, json=ADMIN), 409)
    error(await actor.patch(role, json={"platformRole": "owner"}), 422)
    error(await actor.patch(USERS + "/" + str(uuid4()) + "/role", json=MEMBER), 404)
    async with login(url, tls, initial, name) as worker:
        view = await rotate(worker, initial, password)
        check("canOffboard" not in view and "initialPasswordPolicy" not in view, "ordinary profile")
        error(await worker.patch(role, json=ADMIN), 403)
        db.execute("INSERT INTO account_recovery VALUES(?,?,NULL,NULL)", (user, str(uuid4())))
        db.execute(
            "INSERT INTO account_tickets VALUES(?, 'recovery', ?, ?, ?, ?, 9999999999)",
            (str(uuid4()), name, user, owner, str(uuid4())),
        )
        success(await actor.patch(role, json=ADMIN))
        error(await worker.get(USERS), 401)
        for table in ("account_recovery", "account_tickets"):
            check(not db.execute(f"SELECT 1 FROM {table}").fetchone(), "revoked privileges")
    async with login(url, tls, password, name) as elevated:
        success(await actor.patch(role, json=ADMIN))
        success(await elevated.get(USERS))
        check(not success(await elevated.get("targets"))["items"], "no inherited targets")
        success(await elevated.patch(role, json=MEMBER))
        error(await elevated.get(USERS), 401)
    async with login(url, tls, password, name) as worker:
        error(await worker.get(USERS), 403)
        for enabled in (False, False, True, True):
            row = success(await actor.patch(subject, json={"enabled": enabled}))
            check(row["enabled"] == enabled, "state change")
            error(await worker.get("targets"), 401)
            if not enabled:
                error(await actor.post(reset, json={"password": temporary}), 404)
    async with login(url, tls, password, name) as worker:
        for invalid in (name.upper(), password, "short"):
            error(await actor.post(reset, json={"password": invalid}), 422)
        success(await worker.get("targets"))
        success(await actor.post(reset, json={"password": temporary}))
        error(await worker.get("targets"), 401)
    async with login(url, tls, temporary, name) as worker:
        error(await worker.get("targets"), 403)
        view = await rotate(worker, temporary, secrets.token_urlsafe(24))
        await offboard(actor, worker, db, host, subject, user, view)
    actions = db.execute("SELECT action FROM audit WHERE object_id=? ORDER BY id", (user,)).fetchall()
    check(
        [entry[0] for entry in actions]
        == [
            "user.create",
            "platform.promote",
            "platform.demote",
            "user.disabled",
            "user.enabled",
            "account.password.temporary",
            "user.offboard",
        ],
        "one audit per change",
    )


async def cancel_in_browser(url, password):
    process = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_lifecycle_browser.mjs")),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        stage, _ = await asyncio.wait_for(
            process.communicate(json.dumps({"url": url, "password": password}).encode()), timeout=90
        )
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    check(process.returncode == 0, "browser cancellation " + stage.decode().strip())


async def run(root, binary, dist, policy):
    async with AsyncExitStack() as stack:
        hosts = []
        for label in ("owner", "member"):
            host = Fixture(root / label)
            host.loaded.clear()
            host.pending = None
            host.running = False
            hosts.append(await stack.enter_async_context(host.listen()))
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pins.chmod(0o600)
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        if binary:
            config = root / "test.toml"
            config.write_text(
                f"port={port}\nconfig_dir='state'\nssh_known_hosts='known_hosts'\nssh_direct_only=true\ninitial_password_policy='{policy}'\n"
            )
            config.chmod(0o600)
            service = start_rust(root, port, binary)
        else:
            service = start_python(root, port, dist, initial_password_policy=policy)
        with service as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            tls = cert.parent
            async with login(url, tls, initial) as actor:
                admin_password = secrets.token_urlsafe(24)
                await rotate(actor, initial, admin_password)
                owner = await private_profile(actor, policy)
                if policy == "random":
                    await generation(actor, url, tls, db, owner)
                    await cancel_in_browser(url, admin_password)
                    check(
                        db.execute(
                            "SELECT username FROM users WHERE enabled=1 AND departed_at IS NULL ORDER BY username"
                        ).fetchall()
                        == [("admin",), ("extra-admin",)],
                        "cancelled actions",
                    )
                else:
                    owner_target = success(await actor.post(ENROLL, json=hosts[0].enrollment(remember=False)))
                    await lifecycle(actor, url, tls, db, owner, hosts[1])
                    check(bool(hosts[0].channels), "other owner still connected")
                    success(
                        await actor.post(
                            f"targets/{owner_target['targetId']}/disconnect",
                            json={"connectionEpoch": owner_target["connectionEpoch"]},
                        )
                    )
                    await wait_disconnected(hosts[0])
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", policy, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for policy in ("random", "manual"):
        for binary in (None, args.binary.resolve(strict=True)):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist, policy))
    finish()
