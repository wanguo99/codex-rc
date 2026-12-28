"""F07-036. Inspect durable recovery on synthetic loopback targets, never a user's state."""

import asyncio
from contextlib import closing
import secrets
import sqlite3
from time import time
from uuid import UUID, uuid4

from rust_diff import check
from rust_fixture import login, success
from rust_recovery_fixture import main, targets
from test_rust_accounts import rotate
from test_rust_recovery_start import workspace


def plan(db, host):
    row = db.execute(
        """SELECT policy, revision, password_revision, operation_id, generation, step, next_at, start_claimed
        FROM target_recovery WHERE target_id=?""",
        (host.target,),
    ).fetchone()
    return dict(row)


def attempts(db, host):
    return db.execute(
        """SELECT operation_id, created_at, verified_at, error_code FROM connection_attempts
        WHERE target_id=? AND operation_id GLOB 'recovery-*' ORDER BY rowid""",
        (host.target,),
    ).fetchall()


async def enable(db, owner, host):
    await host.enroll(owner)
    host.target = host.base.split("/")[1]
    view = await host.status(owner)
    body = dict(policy="enabled", expectedRevision=view["recoveryRevision"], connectionEpoch=host.epoch)
    enabled = success(await owner.post(host.base + "/recovery", json=body))
    record = plan(db, host)
    check(
        enabled["recoveryPolicy"] == record["policy"] == "enabled"
        and enabled["recoveryRevision"] == record["revision"]
        and record["operation_id"] == view["operationId"]
        and record["password_revision"]
        and record["generation"] is record["next_at"] is None
        and record["step"] == record["start_claimed"] == 0,
        "verified extended policy",
    )


async def loss(db, owner, host):
    before = time()
    await host.lose()
    try:
        await host.wait_for(owner, "connecting", progress="waiting")
    except TimeoutError:
        status = await host.status(owner)
        raise AssertionError(
            ("no durable wait", status["state"], status.get("errorCode"), plan(db, host)["step"])
        ) from None
    row = plan(db, host)
    check(str(UUID(row["generation"])) == row["generation"] and row["next_at"], "persisted schedule")
    return row, row["next_at"] - before


async def progress(root, server, url):
    """Change only independent disposable rows, while real three-second timers are pending."""
    async with targets(root, 4) as hosts:
        healthy, changed, stale, deferred = hosts
        with server() as (initial, cert, db_path), closing(sqlite3.connect(db_path)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                for host in hosts:
                    await enable(db, owner, host)
                healthy.block = "initialize"
                first = await asyncio.gather(*(loss(db, owner, h) for h in hosts))
                for row, delay in first:
                    check(row["step"] == 0 and 2.95 <= delay <= 4.1, ("first recovery delay", delay))
                check(len({row["generation"] for row, _ in first}) == 4, "target-local generations")
                original = first[0][0]
                await workspace(owner, url, cert)
                with db:
                    db.execute(
                        "UPDATE target_recovery SET generation=? WHERE target_id=?",
                        (str(uuid4()), changed.target),
                    )
                    db.execute(
                        "UPDATE target_recovery SET operation_id=? WHERE target_id=?",
                        (str(uuid4()), stale.target),
                    )
                    db.execute(
                        "UPDATE target_recovery SET next_at=next_at+120 WHERE target_id=?", (deferred.target,)
                    )
                blocked = [plan(db, host) for host in hosts[1:]]
                check(
                    time() < original["next_at"] and all(len(h.auth) == 1 for h in hosts), "premature retry"
                )
                await healthy.auth.next()
                await healthy.wait(1)
                try:
                    claimed = plan(db, healthy)
                    pending = attempts(db, healthy)
                    check(len(pending) == 1, "exactly one attempt during handshake")
                    operation, admitted, verified, error = pending[0]
                    check(
                        admitted >= original["next_at"] and verified is error is None,
                        "due unverified attempt",
                    )
                    check(
                        claimed == original | dict(operation_id=operation, step=1, next_at=None),
                        (
                            "claim must be durable before verification",
                            claimed["step"],
                            claimed["next_at"] is None,
                        ),
                    )
                finally:
                    healthy.block = None
                    await healthy.release()
                online = await healthy.online(owner)
                check(
                    online["operationId"] == operation and plan(db, healthy) == claimed,
                    "lost progress on verification",
                )
                second, delay = await loss(db, owner, healthy)
                check(
                    second == claimed | dict(next_at=second["next_at"]) and 1.95 < delay < 3.1,
                    ("rapid second loss must keep generation and wait two seconds", delay),
                )
                await healthy.auth.next()
                result = await healthy.online(owner)
                last = plan(db, healthy)
                history = attempts(db, healthy)
                check(
                    last == claimed | dict(operation_id=result["operationId"], step=2)
                    and len(history) == 2
                    and history[1]["created_at"] >= second["next_at"]
                    and all(row["verified_at"] for row in history)
                    and len(healthy.auth) == 3,
                    "second slot consumed exactly once",
                )
                for host, saved in zip(hosts[1:], blocked, strict=True):
                    check(
                        len(host.auth) == 1 and not attempts(db, host) and plan(db, host) == saved,
                        "stale plan dialed",
                    )
                print("verified extended delays", round(first[0][1], 2), round(delay, 2), flush=True)


if __name__ == "__main__":
    main(__doc__, {"progress": progress})
