"""P0-03B. Simulated audit failures in disposable, private authorization state."""

import argparse
import asyncio
from contextlib import closing, contextmanager
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
from uuid import uuid4

from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import StateRepository
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import USERS, rotate
from test_rust_intent import IntentHost


@contextmanager
def failing_audit(db):
    db.execute("""CREATE TRIGGER test_audit_failure BEFORE INSERT ON audit
               WHEN NEW.action IN ('target.remove','binding.revoke','user.create','user.disabled')
               BEGIN SELECT abs(-9223372036854775808); END""")
    try:
        yield
    finally:
        db.execute("DROP TRIGGER test_audit_failure")


def events(db, action, ident):
    return db.execute(
        "SELECT user_id,device_id FROM audit WHERE action=? AND object_id=?", (action, ident)
    ).fetchall()


def revoke(binary, path, approval, expected):
    if binary:
        result = subprocess.run(
            [binary, "--data-dir", path.parent, "revoke-target", approval],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=12,
        )
        check((result.returncode == 0) == expected, "revocation result")
        check(approval.encode() not in result.stdout + result.stderr, "identifier in console")
    else:
        # Compare the primary transaction directly, not a second wrapper-level audit call.
        try:
            TargetRegistry(StateRepository(path)).revoke(approval)
        except (sqlite3.OperationalError, KeyError):
            check(not expected, "reference revocation failed")
        else:
            check(expected, "reference revocation allowed")


def binding(db, target):
    return db.execute(
        """SELECT b.id,b.enabled,t.status FROM approved_bindings b JOIN targets t
                       ON t.id=b.target_id WHERE t.id=?""",
        (target,),
    ).fetchone()


async def verify_web(actor, db, host, url, cert, actor_id):
    member = {"username": "ordinary", "password": secrets.token_urlsafe(24)}
    with failing_audit(db):
        check((await actor.post(USERS, json=member)).status_code == 503, "creation failure")
        check(not db.execute("SELECT 1 FROM users WHERE username='ordinary'").fetchone(), "creation rollback")
    person = success(await actor.post(USERS, json=member))
    subject = USERS + "/" + person["id"]
    async with login(url, cert.parent, member["password"], "ordinary") as worker:
        await rotate(worker, member["password"], secrets.token_urlsafe(24))
        target = success(await worker.post(ENROLL, json=host.enrollment(remember=False)))["targetId"]
        web = "targets/" + target
        prior = binding(db, target)
        with failing_audit(db):
            check(
                (await actor.patch(subject, json={"enabled": False})).status_code == 503, "disable rollback"
            )
            check((await worker.delete(web)).status_code == 503, "delete rollback")
            check(binding(db, target) == prior and host.channels, "live approval")
            check(success(await worker.get(web + "/status"))["state"] == "online", "still online")
            success(await worker.get(web + "/threads"))
            check(not events(db, "target.remove", target), "unexpected deletion")
        success(await worker.delete(web))
        check((await worker.get(web + "/threads")).status_code == 404, "target retained")
        async with asyncio.timeout(5):
            while host.channels:
                await asyncio.sleep(0.05)
        check(
            events(db, "target.remove", target) == [(person["id"], worker.headers["X-RC-Device"])],
            "remove audit",
        )
        for _ in range(2):
            success(await actor.patch(subject, json={"enabled": False}))
        check((await worker.get("workspaces")).status_code == 401, "old device retained")
    for action in ("user.create", "user.disabled"):
        check(events(db, action, person["id"]) == [(actor_id, actor.headers["X-RC-Device"])], "account audit")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    a, b = IntentHost(root / "ssh-a"), IntentHost(root / "ssh-b")
    async with a.listen(), b.listen():
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in [a, b]))
        pins.chmod(0o600)

        def start():
            return start_rust(root, port, binary) if binary else start_python(root, port, dist)

        password = secrets.token_urlsafe(24)
        with start() as (first, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            async with login(url, cert.parent, first) as actor:
                view = await rotate(actor, first, password)
                await verify_web(actor, db, a, url, cert, view["user"]["id"])
                target = success(await actor.post(ENROLL, json=b.enrollment(remember=False)))["targetId"]
                prior = binding(db, target)
                approval = prior[0]
                if binary:
                    revoke(binary, path, approval, False)
                    check(binding(db, target) == prior and b.channels, "offline only")
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            revoke(binary, path, str(uuid4()), False)
            with failing_audit(db):
                revoke(binary, path, approval, False)
                check(
                    binding(db, target) == prior and not events(db, "binding.revoke", approval),
                    "approval rollback",
                )
            for _ in range(2):
                revoke(binary, path, approval, True)
            check(binding(db, target) == (approval, 0, "disabled"), "revoke both")
            check(events(db, "binding.revoke", approval) == [(None, None)], "one local audit")
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "relationships")
        with start() as (_, cert, _):
            async with login(url, cert.parent, password) as actor:
                res = await actor.get("targets/" + target + "/status")
                check(res.status_code == 404 and not b.channels, "revoked target remains offline")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "account, SSH approval and target audit transactions",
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
