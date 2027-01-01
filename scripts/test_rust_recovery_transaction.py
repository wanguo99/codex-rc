"""F07-036. Verify rollback on either half of retry admission in disposable SQLite profiles."""

import asyncio
from contextlib import closing
import secrets
import sqlite3
from time import time

from rust_diff import check
from rust_fixture import login
from rust_recovery_fixture import main, targets
from test_rust_accounts import rotate
from test_rust_durable_recovery import attempts, enable, loss, plan
from test_rust_recovery_start import workspace


async def rollback(root, server, url):
    async with targets(root, 2) as hosts:
        with server() as (initial, cert, db_path), closing(sqlite3.connect(db_path)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                for host in hosts:
                    await enable(db, owner, host)
                first, second = hosts
                pending = await asyncio.gather(*(loss(db, owner, host) for host in hosts))
                check(all(row["step"] == 0 for row, _ in pending), "unspent first steps")
                # The two backends perform the statements in opposite orders.
                # Fail either statement without changing the protected rows.
                db.executescript(f"""
                    CREATE TRIGGER deny_retry BEFORE INSERT ON connection_attempts
                    WHEN new.target_id='{first.target}' AND new.operation_id GLOB 'recovery-*'
                    BEGIN SELECT RAISE(ABORT, 'simulated record failure'); END;
                    CREATE TRIGGER deny_step BEFORE UPDATE OF step ON target_recovery
                    WHEN new.target_id='{second.target}' AND new.step>old.step
                    BEGIN SELECT RAISE(ABORT, 'simulated step failure'); END;
                """)
                await asyncio.sleep(max(row["next_at"] for row, _ in pending) + 0.7 - time())
                for host, (row, _) in zip(hosts, pending, strict=True):
                    check((await host.status(owner))["state"] not in ("connecting", "online"), "wait ended")
                    check(
                        len(host.auth) == 1 and not attempts(db, host) and plan(db, host) == row,
                        "no transport, partial record or spent step after rollback",
                    )
                db.executescript("DROP TRIGGER deny_retry; DROP TRIGGER deny_step;")
                await workspace(owner, url, cert)
                for host, (row, _) in zip(hosts, pending, strict=True):
                    await host.auth.next()
                    ready = await host.online(owner)
                    check(
                        len(host.auth) == 2
                        and len(attempts(db, host)) == 1
                        and plan(db, host)
                        == row | dict(operation_id=ready["operationId"], step=1, next_at=None),
                        "exactly one claim after retry",
                    )
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "recovery references")


if __name__ == "__main__":
    main(__doc__, {"rollback": rollback})
