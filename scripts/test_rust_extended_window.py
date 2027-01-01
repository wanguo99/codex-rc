"""F07-037. Seven real extended attempts per backend (about ten minutes each).

Use separate processes with no binary for Python and --candidate-only for Rust
to compare both clocks concurrently. No deadline, clock or attempt is seeded.
"""

from contextlib import closing
import secrets
import sqlite3
from time import time

from rust_diff import check
from rust_fixture import login
from rust_recovery_fixture import main, targets
from test_rust_accounts import rotate
from test_rust_connection_retire import stopped
from test_rust_durable_recovery import attempts, enable, loss, plan


async def window(root, server, url):
    async with targets(root, 1) as (host,):
        with (
            server() as (initial, cert, db_path),
            closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db,
        ):
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                await enable(db, owner, host)
                generation = None
                first = None
                offsets = []
                for step, base in enumerate((3, 2, 10, 15, 30, 120, 300)):
                    pending, delay = await loss(db, owner, host)
                    generation = generation or pending["generation"]
                    check(
                        pending["generation"] == generation
                        and pending["step"] == step
                        and len(attempts(db, host)) == step,
                        "one active plan, no early step",
                    )
                    if step == 5:
                        check(pending["next_at"] == first + 300, "must wait for the rolling window")
                    else:
                        check(
                            base <= delay < base + (12 if step == 6 else 2),
                            ("deadline outside step", step, delay),
                        )
                    print("waiting", step + 1, round(delay, 2), flush=True)
                    await host.auth.next(timeout=max(0, pending["next_at"] - time()) + 8)
                    result = await host.online(owner)
                    history = attempts(db, host)
                    current = history[-1]
                    first = first or current["created_at"]
                    offsets.append(round(current["created_at"] - first, 2))
                    check(
                        pending["next_at"] <= current["created_at"] < pending["next_at"] + 5
                        and current["verified_at"]
                        and current["error_code"] is None
                        and len(history) == step + 1
                        and len(host.auth) == step + 2
                        and sum(r["created_at"] > current["created_at"] - 300 for r in history) <= 5,
                        ("one attempt per permitted deadline", offsets),
                    )
                    check(
                        plan(db, host)
                        == pending | dict(operation_id=result["operationId"], step=step + 1, next_at=None),
                        "single claim and same generation",
                    )
                    print("admitted offsets from first attempt", offsets, flush=True)
                await stopped(owner, host.base, host.epoch)


if __name__ == "__main__":
    main(__doc__, {"window": window})
