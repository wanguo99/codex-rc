"""F07-038/039. A Web session pause or orderly service stop isn't a new SSH outage."""

import asyncio
from contextlib import closing
import secrets
import sqlite3
from time import time
from uuid import uuid4

from rust_diff import check
from rust_fixture import eventually, login
from rust_recovery_fixture import main, targets
from test_rust_accounts import rotate
from test_rust_credential_setup import online
from test_rust_device_switch import closed, expire
from test_rust_durable_recovery import attempts, enable, plan
from test_rust_lifecycle import wait_disconnected
from test_rust_recovery_start import workspace
from test_rust_start_claim import Endpoint, no_replay, pins
from test_rust_vault import record


async def expired(root, server, url):
    async with targets(root, 2) as hosts:
        active, changed = hosts
        with server() as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            password = secrets.token_urlsafe(24)
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, password)
                for host in hosts:
                    await enable(db, owner, host)
                granted = [plan(db, host) for host in hosts]
                expire(db, owner)
                await asyncio.gather(*(closed(host) for host in hosts))

                async def retired():
                    return all(
                        db.execute(
                            "SELECT error_code FROM connection_attempts WHERE target_id=? AND operation_id=?",
                            (host.target, grant["operation_id"]),
                        ).fetchone()[0]
                        == "authorization_changed"
                        for host, grant in zip(hosts, granted, strict=True)
                    )

                await eventually(retired)
                check([plan(db, h) for h in hosts] == granted, "owner session pause retains grant")
                with db:
                    db.execute(
                        "UPDATE target_passwords SET updated_at=unixepoch()+60 WHERE target_id=?",
                        (changed.target,),
                    )
                await asyncio.sleep(3.3)
                check(all(len(h.auth) == 1 and not attempts(db, h) for h in hosts), "no owner, no dial")
            async with login(url, cert.parent, password) as renewed:
                await workspace(renewed, url, cert)
                await active.auth.next()
                result = await active.online(renewed)
                check(
                    len(active.auth) == 2
                    and len(attempts(db, active)) == 1
                    and plan(db, active)["operation_id"] == result["operationId"]
                    and len(changed.auth) == 1
                    and not attempts(db, changed),
                    "new owner login restores once and only the same verified credential",
                )


async def stable_stop(root, server, url):
    host = Endpoint(root / "target")
    async with host.serve():
        pins(root, [host])
        with server() as (initial, cert, path):
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                await host.enroll(owner, path)
                await host.interrupt(owner, "start")
                host.release_command.set()
                await online(owner, host.base)
                await asyncio.sleep(36)
                status = (await owner.get(host.base + "/status")).json()
                check(status["state"] == "online" and status["operationId"] == host.operation, "stable link")
        await wait_disconnected(host)
        host.case = "unavailable"
        host.paths.clear()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            claim = record(db, "target_recovery", host.target)
            check(claim["start_claimed"] and claim["generation"] == host.claims[0][0], "shutdown kept claim")
            with server():
                await no_replay(db, host)
        host.validate()


async def rejected_admission(root, server, url):
    # A healthy shutdown leaves error_code NULL. A failed attempt must never
    # charge the preceding verified operation or take away its grant.
    async with targets(root, 2) as hosts:
        with server() as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                for host in hosts:
                    await enable(db, owner, host)
        with closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            db.executescript(f"""
                CREATE TRIGGER deny_retry BEFORE INSERT ON connection_attempts
                WHEN new.target_id='{hosts[0].target}' AND new.operation_id GLOB 'recovery-*'
                BEGIN SELECT RAISE(ABORT, 'record failure'); END;
                CREATE TRIGGER deny_step BEFORE UPDATE OF step ON target_recovery
                WHEN new.target_id='{hosts[1].target}' AND new.step>old.step
                BEGIN SELECT RAISE(ABORT, 'step failure'); END;
            """)
            original = [tuple(r) for r in db.execute("SELECT * FROM connection_attempts ORDER BY rowid")]
            with server():

                async def prepared():
                    return all(plan(db, h)["next_at"] for h in hosts)

                await eventually(prepared)
                pending = [plan(db, h) for h in hosts]
                await asyncio.sleep(max(row["next_at"] for row in pending) + 0.6 - time())
                check(
                    [tuple(r) for r in db.execute("SELECT * FROM connection_attempts ORDER BY rowid")]
                    == original,
                    "failed admission overwrote the last verified operation",
                )
                check(
                    [plan(db, h) for h in hosts] == pending and all(len(h.auth) == 1 for h in hosts),
                    "failed attempt cleared pending plan",
                )
                db.executescript("DROP TRIGGER deny_retry; DROP TRIGGER deny_step;")
            with server():
                for host, row in zip(hosts, pending, strict=True):
                    await host.auth.next()

                    async def verified():
                        return len(attempts(db, host)) == 1 and attempts(db, host)[0]["verified_at"]

                    await eventually(verified)
                    check(
                        plan(db, host)["generation"] == row["generation"] and plan(db, host)["step"] == 1,
                        "one retry after rollback",
                    )


async def default_limit(root, server, url):
    async with targets(root, 1) as (host,):
        with server() as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                await host.enroll(owner)
                host.target = host.base.split("/")[1]
                # The first due time is blocked, the second would be available.
                oldest = time() - 295.8
                with db:
                    db.executemany(
                        "INSERT INTO connection_attempts(target_id,operation_id,created_at,error_code) VALUES(?,?,?,'codex_connection_lost')",
                        [(host.target, "recovery-" + str(uuid4()), oldest + i * 10) for i in range(5)],
                    )
                await host.lose()
                await host.wait_for(owner, "connecting", progress="waiting")
                await asyncio.sleep(6)
                check(
                    len(host.auth) == 1
                    and len(attempts(db, host)) == 5
                    and (await host.status(owner))["state"] != "connecting",
                    "default round must stop on admission refusal",
                )
                await host.explicit(owner)


if __name__ == "__main__":
    main(
        __doc__,
        {
            "expired": expired,
            "stable-stop": stable_stop,
            "rollback": rejected_admission,
            "default-limit": default_limit,
        },
    )
