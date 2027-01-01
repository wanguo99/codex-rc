"""P0-04B. Atomic offboarding on disposable HTTPS, SSH and synthetic App Server fixtures."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import StateRepository
from codex_rc.server.vault import CredentialVault, read_vault_key
from codex_rc.server.web_identity import WebIdentity
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, Fixture, eventually, login, success
from test_rust_accounts import USERS, rotate
from test_rust_intent import IntentHost
from test_rust_lifecycle import error, wait_disconnected
from test_rust_roles import configure, isolated
from test_rust_tickets import issue


class Gate(Fixture):
    def __init__(self, root):
        super().__init__(root)
        self.loaded.clear()
        self.saved = {ACTIVE}
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def rpc(self, ws, method, params):
        if method == "initialize":
            self.entered.set()
            await self.release.wait()
        return await super().rpc(ws, method, params)


class Shared(IntentHost):
    async def resolve(self):
        # Keep the synthetic decline awaiting native confirmation.
        pass


def provision(db, path, client, target):
    # The unmodified Python vault generates the active and candidate keys
    # for both disposable stores. Neither service receives them over HTTP.
    identity = WebIdentity(
        *db.execute(
            """SELECT u.id,u.username,u.platform_role,w.id,s.device_id,s.issued_at
           FROM web_sessions s JOIN users u ON u.id=s.user_id
           JOIN workspaces w ON w.owner_id=u.id WHERE s.device_id=?""",
            (client.headers["X-RC-Device"],),
        ).fetchone()
    )
    vault = CredentialVault(TargetRegistry(StateRepository(path, serving=True)), read_vault_key(path.parent))
    vault.generate(identity, target, 0)
    vault.prepare_rotation(identity, target, 1)
    db.execute(
        "INSERT INTO central_push_subscriptions VALUES(?,?,?,?)",
        (identity.device_id, identity.user_id, str(uuid4()), "synthetic"),
    )
    db.execute(
        """INSERT INTO environment_requests
                SELECT ?, workspace_id,user_id,label,address,port,linux_user,socket_path,unixepoch()
                FROM approved_bindings WHERE target_id=?""",
        (str(uuid4()), target),
    )
    return identity.user_id


def access(db, user, target):
    return [
        db.execute(f"SELECT count(*) FROM {table} WHERE user_id=?", (user,)).fetchone()[0]
        for table in (
            "target_grants",
            "target_passwords",
            "target_credentials",
            "environment_requests",
            "central_push_subscriptions",
            "account_recovery",
        )
    ] + [
        db.execute("SELECT count(*) FROM candidate_credentials WHERE target_id=?", (target,)).fetchone()[0],
        db.execute(
            "SELECT count(*) FROM account_tickets WHERE issuer=? OR subject=?", (user, user)
        ).fetchone()[0],
    ]


def receipts(db, target):
    return dict(db.execute("SELECT operation_id,state FROM central_operations WHERE target_id=?", (target,)))


def accounting(db):
    return (
        db.execute("SELECT * FROM revocations ORDER BY kind,object_id").fetchall(),
        db.execute("""SELECT id,action,object_id,operation_id,outcome FROM audit
                          WHERE action='user.offboard' OR operation_id IS NOT NULL ORDER BY id""").fetchall(),
    )


async def pending(host, client, link):
    base = f"targets/{link['targetId']}/threads/{ACTIVE}"

    def operation():
        return {"operationId": str(uuid4()), "connectionEpoch": link["connectionEpoch"]}

    resume = operation()
    check(success(await client.post(base + "/resume", json=resume))["state"] == "confirmed", "resume")

    async def requests():
        return success(await client.get(base + "/interactions"))["pending"]

    item = (await eventually(requests))[0]
    body = operation() | {"contextVersion": item["contextVersion"], "choice": "decline"}
    result = success(await client.post(f"{base}/interactions/{item['key']}/responses", json=body))
    check(result["state"] == "awaiting_confirmation" and len(host.responses) == 1, "pending decline")
    return {resume["operationId"]: "confirmed", body["operationId"]: "awaiting_confirmation"}


async def scenario(db, path, host, gate, admin, member, peer):
    survivor = success(await admin.post(ENROLL, json=host.enrollment()))
    keep = survivor["targetId"]
    original = host.channels.copy()
    link = success(await member.post(ENROLL, json=host.enrollment()))
    target = link["targetId"]
    check(keep != target and original < host.channels, "distinct transports on shared endpoint")
    await isolated(member, target, keep, link["connectionEpoch"])
    await isolated(admin, keep, target, survivor["connectionEpoch"])
    user = provision(db, path, member, target)
    owner = provision(db, path, admin, keep)
    await configure(member)
    await configure(admin)
    await issue(admin, "unrelated")
    saved = access(db, owner, keep)
    await issue(admin, "leaving", "recovery")
    check(access(db, user, target) == [1] * 8, "worker credentials and grants")
    before = await pending(host, member, link)
    # Insert a submitting record inside the exact departure transaction so
    # the reference service's background recovery cannot claim it first.
    db.execute("""CREATE TRIGGER fixture_submit BEFORE UPDATE OF departed_at ON users
        WHEN OLD.departed_at IS NULL AND NEW.departed_at IS NOT NULL BEGIN
        INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,
        action,fingerprint,state,created_at,updated_at)
        SELECT target_id,workspace_id,user_id,'fixture-submit','thread','message','fixture',
        'submitting',unixepoch(),unixepoch() FROM target_grants WHERE user_id=OLD.id;
        END""")
    # Exercise an actual failed COMMIT after the last audit write, not
    # merely an early statement failure in the departure transaction.
    db.execute("""CREATE TABLE fixture_commit_failure (
                  owner TEXT REFERENCES users(id) DEFERRABLE INITIALLY DEFERRED)""")
    db.execute("""CREATE TRIGGER fixture_failure AFTER INSERT ON audit WHEN NEW.action='user.offboard'
                  BEGIN INSERT INTO fixture_commit_failure VALUES('missing-fixture-owner'); END""")
    endpoint = f"{USERS}/{user}/offboard"
    error(await member.post(endpoint), 403)
    baseline = accounting(db)
    error(await admin.post(endpoint), 503)
    check(accounting(db) == baseline and receipts(db, target) == before, "rollback of audit and operations")
    check(access(db, user, target) == [1] * 8, "rollback of credentials")
    for client in (member, peer):
        await isolated(client, target, keep, link["connectionEpoch"])
    db.execute("DROP TRIGGER fixture_failure")
    db.execute("DROP TABLE fixture_commit_failure")

    enrolling = asyncio.create_task(peer.post(ENROLL, json=gate.enrollment()))
    try:
        await asyncio.wait_for(gate.entered.wait(), 8)
        closed = success(await admin.post(endpoint))
        check(closed["departed"] and not closed["enabled"], "departure committed")
        response = await asyncio.wait_for(enrolling, 4)
        error(response, 403)
        await wait_disconnected(gate)
    finally:
        gate.release.set()
        if not enrolling.done():
            enrolling.cancel()
        await asyncio.gather(enrolling, return_exceptions=True)

    async def only_survivor():
        return original == host.channels and len(host.clients) == 1

    await eventually(only_survivor)
    # Only the surviving Web owner's transport is still on this daemon.
    await Fixture.resolve(host)
    await isolated(admin, keep, target, survivor["connectionEpoch"])
    for client in (member, peer):
        error(await client.get("targets"), 401)
    check(access(db, owner, keep) == saved and access(db, user, target) == [0] * 8, "scoped cleanup")
    check(
        db.execute("SELECT count(*) FROM web_sessions WHERE user_id=?", (user,)).fetchone() == (0,),
        "sessions",
    )
    check(
        db.execute("SELECT count(*) FROM devices WHERE user_id=? AND revoked_at IS NULL", (user,)).fetchone()
        == (0,),
        "devices",
    )
    check(
        db.execute(
            """SELECT b.enabled,t.status FROM approved_bindings b JOIN targets t ON b.target_id=t.id
                     WHERE b.user_id=?""",
            (user,),
        ).fetchall()
        == [(0, "disabled")],
        "no newly published binding",
    )
    expected = {
        op: ("unknown" if state == "awaiting_confirmation" else state) for op, state in before.items()
    }
    expected["fixture-submit"] = "unknown"
    check(receipts(db, target) == expected, "pending sealed, confirmed retained")
    after = accounting(db)
    revoked = {(kind, ident) for kind, ident, _ in after[0]} - {
        (kind, ident) for kind, ident, _ in baseline[0]
    }
    binding = db.execute("SELECT id FROM approved_bindings WHERE target_id=?", (target,)).fetchone()[0]
    check(
        revoked
        == {
            ("user", user),
            ("departure", user),
            ("target", target),
            ("binding", binding),
            ("device", member.headers["X-RC-Device"]),
            ("device", peer.headers["X-RC-Device"]),
        },
        "revocations",
    )
    check(
        sum(
            action == "user.offboard" and subject == user and result == "success"
            for _, action, subject, _, result in after[1]
        )
        == 1,
        "single audit",
    )
    check(success(await admin.post(endpoint)) == closed and accounting(db) == after, "idempotent offboarding")
    check(receipts(db, target) == expected and original == host.channels, "stable closure")
    check(not gate.channels and not host.unexpected and not gate.unexpected, "clean disconnect")
    check(
        len(host.responses) == 1
        and not any(
            host.calls(m) for m in ("turn/start", "turn/interrupt", "thread/archive", "thread/delete")
        ),
        "no native replay or interruption",
    )


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Shared(root / "shared").listen() as host, Gate(root / "pending").listen() as gate:
        host.loaded.clear()
        host.saved = {ACTIVE}
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in (host, gate)))
        pins.chmod(0o600)
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                first, chosen = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
                success(await admin.post(USERS, json={"username": "leaving", "password": first}))
                async with login(url, cert.parent, first, "leaving") as member:
                    await rotate(member, first, chosen)
                    async with login(url, cert.parent, chosen, "leaving") as peer:
                        await scenario(db, path, host, gate, admin, member, peer)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "shared SSH owner isolation, rollback, retry and cancellation",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
