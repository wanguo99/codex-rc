"""Explicit SSH admission overlapping the previous verified connection's loss record."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_intent import IntentHost


async def exercise(root, binary):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with IntentHost(root).listen() as host:
        # A read-only history connection never advertises approval rights.
        # Wait for both handshakes so a failed history setup cannot look like
        # the intentional transport loss exercised below.
        async def connected(generation):
            async def complete():
                return len(host.clients) == 2 and len(host.calls("initialized")) == 2 * generation

            await eventually(complete)
            roles = [p["capabilities"] for p in host.calls("initialize")]
            check(
                roles
                == [{"experimentalApi": True, "requiredHumanApproval": True}, {"experimentalApi": True}]
                * generation
                and host.paths == [host.expected_path] * (2 * generation),
                "wrong native channel roles",
            )

        with start_rust(root, port, binary) as (password, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, password) as actor:
                await rotate(actor, password, secrets.token_urlsafe(24))
                original = success(await actor.post(ENROLL, json=host.enrollment(False)))
                ident = original["targetId"]
                base = "targets/" + ident
                check(original["state"] == "online", "initial verified link")
                await connected(1)
                for ws in list(host.clients):
                    await ws.close()

                async def settled():
                    row = db.execute(
                        "SELECT operation_id,verified_at,error_code FROM connection_attempts WHERE target_id=?",
                        (ident,),
                    ).fetchone()
                    return row if row and row[2] == "codex_connection_lost" and not host.channels else None

                old, verified, lost = await eventually(settled)
                check(verified is not None, "verified predecessor")
                previous = len(host.auth)
                revision = db.execute("SELECT config_revision FROM targets WHERE id=?", (ident,)).fetchone()[
                    0
                ]
                # Reproduce a loss committed *after* the owner submitted credentials
                # but before BEGIN IMMEDIATE. There is no second HTTP submission.
                for error, changed, unverified in [
                    ("manual_disconnect", False, False),
                    ("authorization_changed", False, False),
                    ("codex_account_changed", False, False),
                    (lost, True, False),
                    (lost, False, True),
                    (lost, False, False),
                ]:
                    with db:
                        db.execute(
                            "UPDATE connection_attempts SET error_code=NULL, verified_at=? WHERE operation_id=?",
                            (None if unverified else verified, old),
                        )
                        db.execute("UPDATE targets SET config_revision=? WHERE id=?", (revision, ident))
                    body = host.enrollment(False)["credential"]
                    with db:
                        db.execute("BEGIN IMMEDIATE")
                        db.execute(
                            "UPDATE connection_attempts SET error_code=? WHERE operation_id=?", (error, old)
                        )
                        if changed:
                            db.execute(
                                "UPDATE targets SET config_revision=config_revision+1 WHERE id=?", (ident,)
                            )
                        task = asyncio.create_task(actor.post(base + "/connect", json=body))
                        await asyncio.sleep(0.25)
                        check(not task.done() and len(host.auth) == previous, "admission held before SSH")
                    response = await task
                    if changed or unverified or error != lost:
                        check(
                            response.status_code == 409 and response.json()["code"] == "STALE_SCOPE",
                            ("changed authority", error, changed, unverified, response.status_code),
                        )
                        check(
                            len(host.auth) == previous
                            and db.execute("SELECT COUNT(*) FROM connection_attempts").fetchone() == (1,),
                            "no attempt on changed state",
                        )
                        continue
                    check(response.status_code == 202, ("verified loss admission", response.status_code))
                    started = success(response)

                async def online():
                    view = success(await actor.get(base + "/status"))
                    return view if view["state"] == "online" else None

                current = await eventually(online)
                await connected(2)
                check(
                    current["connectionEpoch"] == started["connectionEpoch"] != original["connectionEpoch"],
                    "one replacement epoch",
                )
                check(
                    db.execute(
                        "SELECT operation_id,error_code,verified_at IS NOT NULL FROM connection_attempts ORDER BY rowid"
                    ).fetchall()
                    == [(old, lost, 1), (body["operationId"], None, 1)],
                    "distinct verified attempts",
                )
                check(
                    len(host.auth) == previous + 1
                    and not db.execute("SELECT 1 FROM central_operations").fetchone(),
                    "one login and no side effect",
                )
    finish()
    print("PASS explicit admission across a late loss, five changed-state rejections")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        asyncio.run(exercise(Path(tmp), args.binary.resolve(strict=True)))
