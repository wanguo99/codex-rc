"""F07-033/034/035. Extended recovery authorization and retirement on disposable hosts."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import CheckFailed, check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success, workbench
from test_rust_accounts import rotate
from test_rust_connection_retire import stopped
from test_rust_connection_stop import loss
from test_rust_credential_setup import Host as DedicatedHost
from test_rust_device_switch import closed
from test_rust_manual_stop import settled
from test_rust_online import OnlineHost
from test_rust_recovery_policy import STALE, audits, body, durable, post, state
from test_rust_saved import fail_audit
from test_rust_saved_selection import generated


class IdentityHost(OnlineHost):
    unknown = False

    async def rpc(self, ws, method, params):
        if self.unknown and method == "account/read":
            check(params == {"refreshToken": False}, "refresh must remain disabled")
            return {"account": {"type": "unknown"}}
        return await super().rpc(ws, method, params)


def plan(db, target):
    return db.execute(
        "SELECT generation,step,next_at,start_claimed FROM target_recovery WHERE target_id=?",
        (target,),
    ).fetchone()


async def configure(owner, status, policy):
    response = await post(owner, status["targetId"], body(status, policy))
    check(response.status_code == 200, ("change policy", policy, response.status_code))
    result = success(response)
    check(
        result["recoveryPolicy"] == policy and result["recoveryRevision"] == status["recoveryRevision"] + 1,
        "policy accepted once",
    )
    return result


async def authorize(owner, host, db, ready, credential):
    target = ready["targetId"]
    before = len(host.calls("account/read"))
    result = await configure(owner, ready, "enabled")
    check(
        result["state"] == "online" and result["connectionEpoch"] == ready["connectionEpoch"],
        "same healthy epoch",
    )
    check(
        len(host.calls("account/read")) > before
        and host.calls("account/read")[-1] == {"refreshToken": False},
        "fresh native identity",
    )
    row = db.execute(
        """SELECT b.id,r.binding_digest,r.password_revision,r.key_revision,r.operation_id,
                    p.revision,k.revision FROM target_recovery r
                    JOIN approved_bindings b ON b.target_id=r.target_id
                    LEFT JOIN target_passwords p ON p.target_id=r.target_id
                    LEFT JOIN target_credentials k ON k.target_id=r.target_id
                    WHERE r.target_id=?""",
        (target,),
    ).fetchone()
    binding, digest, password, key, operation, stored, revision = row
    expected = hashlib.sha256(json.dumps([binding, [host.account, "team"]]).encode()).hexdigest()
    check(
        digest == expected and operation == ready["operationId"],
        "bound to verified native identity and operation",
    )
    check(
        (password, key) == (stored, revision)
        and bool(password) == (credential == "password")
        and bool(key) == (credential == "key"),
        "exactly one verified credential revision",
    )
    return result


async def unknown(owner, host, db):
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = ready["targetId"]
    original = durable(db, target)
    host.unknown = True
    try:
        denied = await post(owner, target, body(ready, "enabled"))
        check(
            denied.status_code == 409 and denied.json()["detail"] == "无法核验 Codex 账号。",
            ("unverifiable account", denied.status_code, denied.json().get("code")),
        )
    finally:
        host.unknown = False
    check(not audits(db, target) and durable(db, target) == original, "failed read cannot enable")
    await stopped(owner, "targets/" + target, ready["connectionEpoch"])


async def proofs(owner, host, db):
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = ready["targetId"]
    host.block = "account/read"
    task = asyncio.create_task(post(owner, target, body(ready, "enabled")))
    try:
        await host.wait(1)
        changed = await asyncio.wait_for(configure(owner, ready, "legacy"), 2)
    finally:
        host.block = None
        if host.held:
            await host.release()
        stale = await task
    check(
        stale.status_code == 409 and stale.json()["detail"] == STALE and len(audits(db, target)) == 1,
        "a newer revision wins during native identity read",
    )
    current = await authorize(owner, host, db, changed, "password")
    await stopped(owner, "targets/" + target, current["connectionEpoch"])


async def temporary(owner, host, db):
    ready = success(await owner.post(ENROLL, json=host.enrollment(False)))
    target = ready["targetId"]
    before = durable(db, target)
    denied = await post(owner, target, body(ready, "enabled"))
    check(
        denied.status_code == 409
        and denied.json()["detail"] == "请先验证并保存当前 SSH 凭据。"
        and not audits(db, target)
        and before == durable(db, target),
        ("temporary password is not an authorization", denied.status_code, denied.json().get("code")),
    )
    await stopped(owner, "targets/" + target, ready["connectionEpoch"])


async def changed(owner, host, db):
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = ready["targetId"]
    initial = durable(db, target)
    before = db.execute("SELECT updated_at FROM target_passwords WHERE target_id=?", (target,)).fetchone()[0]
    with db:
        db.execute("UPDATE target_passwords SET updated_at=unixepoch()+60 WHERE target_id=?", (target,))
    try:
        stale = await post(owner, target, body(ready, "enabled"))
        check(
            stale.status_code == 409 and not audits(db, target) and durable(db, target) == initial,
            ("newer unverified credential is not an authorization", stale.status_code),
        )
    finally:
        with db:
            db.execute("UPDATE target_passwords SET updated_at=? WHERE target_id=?", (before, target))

    await stopped(owner, "targets/" + target, ready["connectionEpoch"])


async def replaced(owner, host, db):
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = ready["targetId"]
    initial = durable(db, target)
    # The native read started under the old operation. Insert a synthetic
    # replacement before the reply, without dispatching any SSH command.
    host.block = "account/read"
    task = asyncio.create_task(post(owner, target, body(ready, "enabled")))
    try:
        await host.wait(1)
        with db:
            db.execute(
                """INSERT INTO connection_attempts(target_id,operation_id,created_at)
                         VALUES (?,?,unixepoch()+1)""",
                (target, str(uuid4())),
            )
    finally:
        host.block = None
        if host.held:
            await host.release()
        response = await task
    check(
        response.status_code == 409
        and durable(db, target) == initial
        and not audits(db, target)
        and len(host.auth) == 1,
        "changed operation refused after fresh identity read",
    )


async def dedicated(owner, host, db):
    base, ready = await generated(owner, host, db, False)
    result = await authorize(owner, host, db, ready, "key")
    await stopped(owner, base, result["connectionEpoch"])


async def default(owner, host, db):
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = ready["targetId"]
    extended = await authorize(owner, host, db, ready, "password")
    await loss(owner, host, extended)
    pending = await state(owner, target)
    generation, _, next_at, _ = plan(db, target)
    check(generation and next_at, "durable deadline")
    # Simulate an already claimed one-off launch. No command is issued.
    with db:
        db.execute("UPDATE target_recovery SET start_claimed=1 WHERE target_id=?", (target,))
    updated = await configure(owner, pending, "legacy")
    check(
        updated["connectionEpoch"] is None
        and updated.get("progress") is None
        and plan(db, target) == (None, 0, None, 0),
        "legacy drops the extended timer and one-off launch",
    )
    await asyncio.sleep(3.5)
    check(
        len(host.auth) == 1 and (await state(owner, target))["recoveryPolicy"] == "legacy",
        "abandoned deadline did not dial",
    )
    base = "targets/" + target
    success(await owner.post(base + "/reconnect", json=dict(operationId=str(uuid4()))))
    live = await settled(owner, base, "online")
    check(live["recoveryPolicy"] == "legacy", "manual reconnect obeys new intent")
    await loss(owner, host, live)
    restored = await settled(owner, base, "online")
    check(
        len(host.auth) == 3
        and restored["connectionEpoch"] != live["connectionEpoch"]
        and restored["operationId"].startswith("recovery-")
        and plan(db, target)[0] is None,
        "new loss uses short recovery without old extended state",
    )
    await stopped(owner, base, restored["connectionEpoch"])


async def changed_during_read(owner, host, db):
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = ready["targetId"]
    before = durable(db, target)
    host.block = "account/read"
    task = asyncio.create_task(post(owner, target, body(ready, "enabled")))
    try:
        await host.wait(1)
        # A synthetic change during the read is still earlier than verification.
        # Relying only on a final eligibility check would accept the new metadata.
        with db:
            db.execute("UPDATE target_passwords SET updated_at=updated_at-1 WHERE target_id=?", (target,))
    finally:
        host.block = None
        if host.held:
            await host.release()
        result = await task
    check(
        result.status_code == 409 and not audits(db, target) and durable(db, target) == before,
        "changed credential metadata during identity check",
    )
    await stopped(owner, "targets/" + target, ready["connectionEpoch"])


async def rollback(owner, host, db):
    # The candidate commits the change and its audit in one transaction.
    # Cancelling the pending timer is only safe after that commit.
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = ready["targetId"]
    base = "targets/" + target
    extended = await authorize(owner, host, db, ready, "password")
    await loss(owner, host, extended)
    pending = await state(owner, target)
    before = durable(db, target), plan(db, target), audits(db, target)
    with fail_audit(db, "target.recovery"):
        rejected = await post(owner, target, body(pending, "disabled"))
        check(rejected.status_code == 503, "rejected policy audit")
    after = await state(owner, target)
    check(
        before == (durable(db, target), plan(db, target), audits(db, target))
        and after["connectionEpoch"] == pending["connectionEpoch"]
        and after["progress"] == "waiting",
        "rollback retains timer, grant and audit",
    )
    restored = await settled(owner, base, "online")
    check(len(host.auth) == 2 and restored["recoveryPolicy"] == "enabled", "original retry still runs")
    await stopped(owner, base, restored["connectionEpoch"])


async def automatic(owner, host, db):
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    extended = await authorize(owner, host, db, ready, "password")
    target = ready["targetId"]
    await loss(owner, host, extended)
    pending = await state(owner, target)
    host.block = "initialize"
    try:
        async with asyncio.timeout(6):
            while not host.held:
                await asyncio.sleep(0.02)
        status = await state(owner, target)
        check(
            status["progress"] == "checking"
            and status["operationId"].startswith("recovery-")
            and status["connectionEpoch"] != pending["connectionEpoch"],
            "automatic verification epoch",
        )
        stale = await post(owner, target, body(pending, "disabled"))
        check(stale.status_code == 409 and stale.json()["detail"] == STALE, "expired waiting epoch")
        updated = await configure(owner, status, "disabled")
        check(
            updated["connectionEpoch"] is None and updated["state"] not in ("connecting", "online"),
            "disabled stops in-flight automatic verification",
        )
        await closed(host)
    finally:
        host.block = None
        host.held.clear()
    check(
        plan(db, target) == (None, 0, None, 0) and len(host.auth) == 2, "stopped transport and no retry state"
    )


async def disabled(owner, host, db):
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    updated = await configure(owner, ready, "disabled")
    check(
        updated["connectionEpoch"] == ready["connectionEpoch"]
        and updated["state"] == "online"
        and host.channels,
        "disabled leaves healthy SSH alive",
    )
    (primary,) = host.sockets - host.history
    await primary.close()
    await closed(host)
    check(
        durable(db, ready["targetId"]) == ("disabled", updated["recoveryRevision"]),
        "disabled policy persisted",
    )
    return ready["targetId"], updated["recoveryRevision"]


async def new_session(url, tls, password, host, target):
    async with login(url, tls, password) as actor:
        async with workbench(actor, url, tls, actor.headers["X-RC-Device"]) as ws:
            await ws.send(json.dumps({"type": "workbench.ping", "sequence": 1}))
            async with asyncio.timeout(5):
                while json.loads(await ws.recv())["type"] != "workbench.pong":
                    pass
            await asyncio.sleep(3.5)
        current = await state(actor, target)
        check(
            current["recoveryPolicy"] == "disabled"
            and current["state"] not in ("online", "connecting")
            and len(host.auth) == 1
            and not host.channels,
            "disabled across login and WSS",
        )


async def run(root, binary, dist, cases, report):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)

    def server():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with AsyncExitStack() as stack:
        hosts = {}
        for case in cases:
            cls = DedicatedHost if case is dedicated else IdentityHost
            hosts[case] = await stack.enter_async_context(cls(root / case.__name__).listen())
            hosts[case].loaded.clear()
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts.values()))
        pins.chmod(0o600)
        with (
            server() as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
        ):
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, password)
                for case, host in hosts.items():
                    try:
                        await case(owner, host, db)
                        report(case)
                    except (CheckFailed, TimeoutError) as error:
                        report(case, error)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "valid references")
        check(
            not any(h.responses or h.unexpected or h.calls("thread/resume") for h in hosts.values()),
            "no native writes",
        )


async def restart(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)

    def server():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with OnlineHost(root).listen() as host:
        with (
            server() as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db,
        ):
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, password)
                target, revision = await disabled(owner, host, db)
            await new_session(url, cert.parent, password, host, target)
        with server() as (_, cert, _):
            await new_session(url, cert.parent, password, host, target)
            async with login(url, cert.parent, password) as actor:
                base = "targets/" + target
                success(await actor.post(base + "/reconnect", json=dict(operationId=str(uuid4()))))
                live = await settled(actor, base, "online")
                check(
                    live["recoveryPolicy"] == "disabled"
                    and live["recoveryRevision"] == revision
                    and len(host.auth) == 2,
                    "explicit reconnect remains available and does not enable recovery",
                )
                await stopped(actor, base, live["connectionEpoch"])
        check(
            not host.responses and not host.unexpected and not host.calls("thread/resume"), "no native writes"
        )


if __name__ == "__main__":
    groups = {
        "identity": (temporary, unknown, dedicated, changed),
        "timer": (proofs, replaced, default, automatic),
        "restart": (),
        "atomic": (changed_during_read, rollback),
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--case", choices=groups)
    args = parser.parse_args()
    dist = args.dist.resolve(strict=True)
    failures = []
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        backend = "Rust" if binary else "Python"

        def report(case, error=None):
            if error is None:
                print("PASS", backend, case.__name__, flush=True)
            else:
                failures.append(case.__name__)
                print("DIFF", backend, case.__name__, str(error) or "timeout", flush=True)

        for name, cases in groups.items():
            if args.case and args.case != name:
                continue
            if name == "atomic" and not binary:
                continue
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                if cases:
                    asyncio.run(run(Path(tmp), binary, dist, cases, report))
                else:
                    try:
                        asyncio.run(restart(Path(tmp), binary, dist))
                        report(restart)
                    except (CheckFailed, TimeoutError) as error:
                        report(restart, error)
    finish()
    check(not failures, "extended recovery differences")
