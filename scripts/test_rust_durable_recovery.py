"""F07-036/037/038. Inspect durable recovery on synthetic loopback targets, never a user's state."""

import asyncio
from contextlib import AsyncExitStack, closing
import secrets
import sqlite3
from time import time
from uuid import UUID, uuid4

from rust_diff import check
from rust_fixture import login, success
from rust_recovery_fixture import main, targets
from test_rust_accounts import USERS, rotate
from test_rust_recovery_start import workspace
from test_rust_saved import forget, metadata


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


def seed_attempts(db, host):
    # All are earlier than the last true verification. Neither synthetic
    # history nor a saved credential by itself authorizes a connection.
    oldest = time() - 120
    db.executemany(
        """INSERT INTO connection_attempts(target_id,operation_id,created_at,error_code)
        VALUES(?,?,?,'codex_connection_lost')""",
        [(host.target, f"recovery-{uuid4()}", oldest + i * 10) for i in range(5)],
    )
    return oldest + 300


async def budget(root, server, url):
    """Seed durable history offline, then inspect actual deadlines without sleeping for minutes."""
    async with targets(root, 4) as hosts:
        early, later, limited, denied = hosts
        with server() as (initial, cert, db_path), closing(sqlite3.connect(db_path)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                for host in hosts:
                    await enable(db, owner, host)
        with closing(sqlite3.connect(db_path)) as db:
            db.row_factory = sqlite3.Row
            with db:
                for host, step in zip(hosts, (5, 6, 4, 2), strict=True):
                    db.execute(
                        "UPDATE target_recovery SET generation=?,step=?,next_at=? WHERE target_id=?",
                        (str(uuid4()), step, time() - 1 if host is denied else None, host.target),
                    )
                window = seed_attempts(db, limited)
                seed_attempts(db, denied)
            originals = [plan(db, host) for host in hosts]
            before = time()
            with server():
                async with asyncio.timeout(6):
                    while True:
                        rows = [plan(db, host) for host in hosts]
                        if all((r["next_at"] or 0) > before for r in rows) or any(
                            len(h.auth) > 1 for h in hosts
                        ):
                            break
                        await asyncio.sleep(0.04)
                after = time()
                offsets = [round((r["next_at"] or before) - before, 2) for r in rows]
                print(
                    "seeded steps 5/6, rate window and admission refusal, deadline offsets",
                    offsets,
                    flush=True,
                )
                check(all(len(h.auth) == 1 for h in hosts), "dialed before budget release")
                for old, new in zip(originals, rows, strict=True):
                    check(old | dict(next_at=new["next_at"]) == new, "unclaimed step or operation changed")
                for row, base in zip(rows[:2], (120, 300), strict=True):
                    check(
                        before + base <= row["next_at"] <= after + base + 10,
                        "backoff or jitter outside bounds",
                    )
                check(rows[2]["next_at"] == window, "rate window must override shorter backoff")
                check(
                    before + 30 <= rows[3]["next_at"] <= after + 30, "failed admission did not defer by 30s"
                )
                check(len(attempts(db, denied)) == 5, "refused attempt consumed a slot")
            # Reload an existing deadline above 300s. For the three other
            # targets, expire the fixture's five synthetic attempts offline
            # and observe the remaining early intervals (15-5, 30-15, 60-30).
            stages = ((early, 2, 10), (limited, 3, 15), (denied, 4, 30))
            with db:
                db.execute(
                    "UPDATE target_recovery SET next_at=? WHERE target_id=?", (time() + 309, later.target)
                )
                for host, step, _ in stages:
                    db.execute(
                        "UPDATE target_recovery SET step=?,next_at=NULL WHERE target_id=?",
                        (step, host.target),
                    )
                    db.execute(
                        "UPDATE connection_attempts SET created_at=created_at-300 WHERE target_id=? AND operation_id GLOB 'recovery-*'",
                        (host.target,),
                    )
            before_restart = plan(db, later)
            before = time()
            with server():
                async with asyncio.timeout(4):
                    while not all(plan(db, host)["next_at"] for host, _, _ in stages):
                        await asyncio.sleep(0.04)
                after = time()
                for host, step, delay in stages:
                    row = plan(db, host)
                    check(
                        row["step"] == step and before + delay <= row["next_at"] <= after + delay,
                        ("step delay", step),
                    )
                check(plan(db, later) == before_restart, "changed durable deadline at startup")
                check(all(len(h.auth) == 1 for h in hosts), "rescheduled peers dialed prematurely")


async def restart(root, server, url):
    """Use real grace periods. Only the second user's synthetic Web session is expired offline."""
    async with targets(root, 5) as hosts, AsyncExitStack() as clients:
        live, disabled, manual, forgotten, expired = hosts
        with server() as (initial, cert, db_path), closing(sqlite3.connect(db_path)) as db:
            db.row_factory = sqlite3.Row
            owner = await clients.enter_async_context(login(url, cert.parent, initial))
            password = secrets.token_urlsafe(24)
            await rotate(owner, initial, password)
            for host in hosts[:4]:
                await enable(db, owner, host)
            body = dict(
                policy="disabled",
                expectedRevision=plan(db, disabled)["revision"],
                connectionEpoch=disabled.epoch,
            )
            success(await owner.post(disabled.base + "/recovery", json=body))
            success(await owner.post(manual.base + "/disconnect", json={"connectionEpoch": manual.epoch}))
            saved = await metadata(owner, forgotten.base)
            success(await forget(owner, forgotten.base, saved["revision"]))
            initial = secrets.token_urlsafe(24)
            member_password = secrets.token_urlsafe(24)
            success(await owner.post(USERS, json=dict(username="member", password=initial)))
            async with login(url, cert.parent, initial, "member") as member:
                await rotate(member, initial, member_password)
                await enable(db, member, expired)
                retired = member.headers["X-RC-Device"]

        with closing(sqlite3.connect(db_path)) as db:
            db.row_factory = sqlite3.Row
            with db:
                changed = db.execute(
                    "UPDATE web_sessions SET expires_at=? WHERE device_id=?", (time() - 1, retired)
                )
                check(changed.rowcount == 1, "missing synthetic session")
            protected = [plan(db, host) for host in hosts[1:]]
            before = time()
            # A genuine service boot creates a plan for the single eligible
            # target. Stop while it is waiting, without any login or WSS.
            with server():
                async with asyncio.timeout(3):
                    while not (pending := plan(db, live))["next_at"] and len(live.auth) == 1:
                        await asyncio.sleep(0.025)
                check(
                    pending["generation"]
                    and pending["step"] == 0
                    and pending["next_at"]
                    and before + 3 <= pending["next_at"] <= time() + 3.05,
                    "boot did not preserve the first three-second delay",
                )
                check(all(len(h.auth) == 1 for h in hosts), "premature startup authentication")
            check(plan(db, live) == pending, "graceful shutdown changed timer")
            live.block = "initialize"
            with server():
                # No substitute Web login until the original plan reaches its
                # one SSH attempt and is blocked on native verification.
                await live.auth.next()
                await live.wait(1)
                try:
                    row = plan(db, live)
                    history = attempts(db, live)
                    check(
                        len(history) == 1
                        and history[0]["created_at"] >= pending["next_at"]
                        and row
                        == pending | dict(step=1, operation_id=history[0]["operation_id"], next_at=None),
                        "restart did not resume the claimed generation",
                    )
                    await workspace(owner, url, cert)
                    async with login(url, cert.parent, password) as another:
                        await workspace(another, url, cert)
                    check(
                        len(live.auth) == 2 and len(attempts(db, live)) == 1 and plan(db, live) == row,
                        "parallel login/WSS forked the recovery chain",
                    )
                finally:
                    live.block = None
                    await live.release()
                await live.online(owner)
                for host, expected in zip(hosts[1:], protected, strict=True):
                    check(
                        len(host.auth) == 1 and not attempts(db, host) and plan(db, host) == expected,
                        "disabled, disconnected, forgotten or expired target was resumed",
                    )
                async with login(url, cert.parent, member_password, "member") as renewed:
                    await workspace(renewed, url, cert)
                    await expired.auth.next()
                    await expired.online(renewed)
                    check(
                        len(attempts(db, expired)) == 1 and len(expired.auth) == 2, "renewed session forked"
                    )
                check(len(live.auth) == 2, "another owner's login changed the first chain")


if __name__ == "__main__":
    main(__doc__, {"progress": progress, "budget": budget, "restart": restart})
