"""P0-01D and P0-02D. Exercise only fresh private Rust state and compare the CLI to the Python projection."""

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import ssl
import subprocess
import tempfile
from threading import Event
from time import time
from unittest.mock import patch

import httpx

from codex_rc.audit import _ACTIONS, _OUTCOMES, export_page
from rust_diff import API, check, free_port, private_environment, rotate, start_rust

DAYS = "CODEX_RC_AUDIT_DAYS"
CAPACITY = "CODEX_RC_AUDIT_CAPACITY"


async def workspaces(port, initial, cert, path):
    url = f"https://127.0.0.1:{port}"
    async with httpx.AsyncClient(
        base_url=url,
        headers={"Origin": url},
        trust_env=False,
        verify=ssl.create_default_context(cafile=str(cert)),
    ) as client:
        await rotate(client, initial, secrets.token_urlsafe(24))
        session = API + "auth/session"
        owner = (await client.get(session)).json()
        user = owner["user"]["id"]
        workspace = owner["workspace"]["id"]
        # Seed another membership to catch lookups that omit the owner join.
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("UPDATE workspaces SET label='fixture-primary' WHERE id=?", (workspace,))
                db.execute(
                    "INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at) VALUES('other','other','fixture','user',1,?)",
                    (time(),),
                )
                db.execute("INSERT INTO workspaces VALUES('foreign','other','fixture-foreign')")
                db.execute("INSERT INTO memberships VALUES('foreign',?,'owner')", (user,))
            forged = {"X-User-Id": "other", "X-RC-User": "other", "X-RC-Workspace": "foreign"}
            current = (await client.get(session, headers=forged)).json()
            check(current["user"] == owner["user"], "user cannot be replaced by request headers")
            check(
                current["workspace"] == {"id": workspace, "label": "fixture-primary"},
                "stored workspace label",
            )
            wrong = await client.get(session, headers={"X-RC-Device": "another-device"})
            check(wrong.status_code == 401, "device mismatch")
            duplicate = await client.get(
                session,
                headers=[("X-RC-Device", "another-device"), ("X-RC-Device", owner["deviceId"])],
            )
            check(duplicate.status_code == 401 and "workspace" not in duplicate.json(), "ambiguous device")
            with db:
                db.execute("DELETE FROM memberships WHERE workspace_id=? AND user_id=?", (workspace, user))
            anonymous = (await client.get(session, headers=forged)).json()
            check(not anonymous["authenticated"] and "workspace" not in anonymous, "membership removed")
            check((await client.get(API + "targets")).status_code == 401, "foreign membership denied")
            with db:
                db.execute("INSERT INTO memberships VALUES(?,?,'owner')", (workspace, user))


def cli(binary, *args, success=True):
    result = subprocess.run([binary, *args], timeout=10, capture_output=True)
    check((result.returncode == 0) == success, "unexpected CLI status")
    check(b"fixture-" not in result.stdout + result.stderr, "private value exposed")
    if not success:
        check(not result.stdout, "partial output on refusal")
    return result


def compare_page(binary, path, **options):
    args = ["export-audit", "--database", path]
    for key, value in options.items():
        args.extend(["--" + key.replace("_", "-"), str(value)])
    before = path.stat().st_mtime_ns, path.read_bytes()
    output = cli(binary, *args)
    check((path.stat().st_mtime_ns, path.read_bytes()) == before, "CLI modified private state")
    page = json.loads(output.stdout)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        check(page == export_page(db, **options), "Python/Rust page differs")
    return page


def audit_pages(binary, path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""INSERT INTO audit(created_at,action,outcome,user_id,device_id,object_id,operation_id)
            VALUES ('fixture-time','fixture-action','fixture-outcome','fixture-id','fixture-id','fixture-id','fixture-id')""")
    page = compare_page(binary, path)
    check(page == compare_page(binary, path), "repeatable event IDs and pseudonyms")
    item = page["items"][-1]
    check(item["action"] == item["outcome"] == "other" and item["at"] is None, "legacy field masking")
    check(len({item[k] for k in ("actor", "device", "object", "operation")}) == 4, "pseudonym domains")
    first = compare_page(binary, path, limit=1)
    check(first["hasMore"], "expected another audit event")
    rest = compare_page(
        binary,
        path,
        stream=first["stream"],
        after=first["nextAfter"],
        last_event=first["items"][0]["eventId"],
    )
    check(first["items"] + rest["items"] == page["items"], "pagination")
    checkpoint = first["nextAfter"]
    anchor = first["items"][0]["eventId"]
    # A restore can replace the event at a previously issued sequence number.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE audit SET event_key=? WHERE seq=?", (secrets.token_hex(16), checkpoint))
    reject_checkpoint(binary, path, first["stream"], checkpoint, anchor)
    reject_checkpoint(binary, path, secrets.token_hex(16), checkpoint, anchor)
    reject_checkpoint(binary, path, first["stream"], page["nextAfter"] + 1, anchor)
    for args in (
        ("--stream", "wrong"),
        ("--after", "1", "--last-event", "wrong"),
        ("--limit", "0"),
        ("--limit", "1001"),
        ("--after", "9223372036854775808"),
        ("--after", "-1"),
    ):
        cli(binary, "export-audit", "--database", path, *args, success=False)
    return first


def reject_checkpoint(binary, path, stream, sequence, anchor):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        try:
            export_page(db, after=sequence, stream=stream, last_event=anchor)
        except ValueError:
            pass
        else:
            raise AssertionError("reference unexpectedly accepted an invalid checkpoint")
    cli(
        binary,
        "export-audit",
        "--database",
        path,
        "--after",
        str(sequence),
        "--stream",
        stream,
        "--last-event",
        anchor,
        success=False,
    )


def audit_categories(binary, path):
    # Exercise the entire Python allowlist and non-text legacy fields.
    with closing(sqlite3.connect(path)) as db, db:
        outcomes = sorted(_OUTCOMES)
        rows = [(name, outcomes[i % len(outcomes)]) for i, name in enumerate(sorted(_ACTIONS))]
        rows += [("thread.login", "fixture-/private/path"), (b"login", b"success")]
        db.executemany(
            """INSERT INTO audit(created_at,action,outcome,user_id,object_id)
                VALUES(unixepoch(),?,?,'fixture-id','')""",
            rows,
        )
    page = compare_page(binary, path, limit=1000)
    items = page["items"][-len(rows) :]
    actor = items[0]["actor"]
    check(actor and all(e["actor"] == actor and e["object"] is None for e in items), "stable field aliases")
    check(items[-2]["action"] == items[-1]["outcome"] == "other", "legacy allowlist")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE audit_stream SET redaction_key=randomblob(32)")
    check(compare_page(binary, path, limit=1000)["items"][-1]["actor"] != actor, "per-store key")


def audit_pagination(binary, path):
    first = compare_page(binary, path, limit=1000)
    start = first["nextAfter"]
    insert = "INSERT INTO audit(created_at,action,outcome) VALUES(unixepoch(),'login','success')"
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany(insert, [()] * 5)
    seen = []
    cursor = start
    for index in range(3):
        if index == 1:
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(insert)
        page = compare_page(binary, path, after=cursor, limit=2, stream=first["stream"])
        check(len(page["items"]) == 2 and page["hasMore"] == (index < 2), "exact page boundary")
        seen.extend(event["sequence"] for event in page["items"])
        cursor = page["nextAfter"]
    check(seen == list(range(start + 1, start + 7)), "no duplicate or missing sequences")
    empty = compare_page(binary, path, after=cursor)
    check(not empty["items"] and not empty["hasMore"] and empty["nextAfter"] == cursor, "empty page")


def unsafe_paths(binary, path):
    def refuse(candidate):
        cli(binary, "export-audit", "--database", candidate, success=False)

    cli(binary, "export-audit", success=False)
    directory = path.parent
    for entry, mode in [(path, 0o644), (directory, 0o755)]:
        original = entry.stat().st_mode & 0o777
        entry.chmod(mode)
        try:
            refuse(path)
        finally:
            entry.chmod(original)
    unmarked = directory.parent / "unmarked"
    unmarked.mkdir(mode=0o700)
    copy = unmarked / path.name
    copy.write_bytes(path.read_bytes())
    copy.chmod(0o600)
    refuse(copy)
    backup = path.with_suffix(".backup")
    path.rename(backup)
    try:
        refuse(path)
        check(not path.exists(), "missing database was recreated")
        path.symlink_to(backup)
        refuse(path)
    finally:
        backup.replace(path)


def audit_risk(binary, path, purged):
    # Preserve actual schema 25 constraints and operation-audit triggers.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        ws, user = db.execute("SELECT id, owner_id FROM workspaces WHERE label='fixture-primary'").fetchone()
        db.executemany(
            """INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
               VALUES(?,?,'fixture-private','ssh','unconfigured',unixepoch())""",
            [("fixture-target", ws), ("fixture-other", ws)],
        )
        db.executemany(
            """INSERT INTO central_operations(
               target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
               created_at,updated_at,reviewed_at)
               VALUES(?,?,?,?,'fixture-thread','archive','fixture-payload',?,unixepoch(),unixepoch(),?)""",
            (
                (
                    "fixture-target" if i < 8999 else "fixture-other",
                    ws,
                    user,
                    f"fixture-operation-{i}",
                    "unknown" if i < 2 else "confirmed",
                    1 if i == 1 else None,
                )
                for i in range(9000)
            ),
        )
        db.execute(
            """INSERT INTO central_batches VALUES('fixture-target','batch',?,?,'device',
                         'scope','epoch','executor','archive','fixture-digest',2,1)""",
            (ws, user),
        )
        db.execute("""INSERT INTO central_batch_members VALUES('fixture-target','batch',0,
                         'fixture-thread','fixture-operation-0','fixture-digest','admitted',1)""")
        db.executemany(
            "INSERT INTO native_interaction_claims VALUES(?,?,'fixture-operation',1)",
            ((f"fixture-claim-{i}", "central" if i % 2 else "local") for i in range(17999)),
        )
    page = compare_page(binary, path)
    check(page["purgedThrough"] > purged and len(page["items"]) == 100, "capacity advances watermark")
    cursor = 0
    retained = []
    for index in range(4):
        part = compare_page(binary, path, after=cursor, limit=25)
        check(part["hasMore"] == (index < 3), "full pages after pruning")
        retained.extend(part["items"])
        cursor = part["nextAfter"]
    check(retained == page["items"], "all retained events after pruning")
    info = page["diagnostics"]
    check(info["unknownOperations"] == 1, "pruning does not release unknown operations")
    check(not info["operationNearCapacity"], "different targets and admitted members do not duplicate slots")
    check(info["sharedClaims"] == 17999 and not info["sharedNearCapacity"], "below shared threshold")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE audit SET created_at=0 WHERE seq IN (SELECT seq FROM audit ORDER BY seq LIMIT 12)")
        db.execute("INSERT INTO audit(created_at,action,outcome) VALUES(unixepoch(),'login','success')")
    page = compare_page(binary, path)
    info = page["diagnostics"]
    check(info["auditEvents"] == 89 and not info["auditNearCapacity"], "age threshold on next write")
    check(page["items"][0]["sequence"] == page["purgedThrough"] + 1, "age watermark")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("INSERT INTO audit(created_at,action,outcome) VALUES(unixepoch(),'login','success')")
        db.execute("INSERT INTO native_interaction_claims VALUES('fixture-last','central','fixture-last',1)")
        db.execute("""INSERT INTO central_batch_members VALUES('fixture-target','batch',1,
                         'fixture-next','fixture-next','fixture-digest','pending',1)""")
    for decision in ("pending", "rejected", "skipped"):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE central_batch_members SET decision=? WHERE position=1", (decision,))
        info = compare_page(binary, path)["diagnostics"]
        check(info["auditEvents"] == 90 and info["auditNearCapacity"], "audit 90 percent")
        check(info["sharedClaims"] == 18000 and info["sharedNearCapacity"], "shared at threshold")
        check(info["operationNearCapacity"], "reserved slot reaches operation threshold")


def concurrent_reviews(binary, path):
    # Each commit flips the unknown count together with a matching last audit row.
    done = Event()
    ready = Event()

    def writer():
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            n = 0
            while not done.wait(0.001):
                with db:
                    db.execute(
                        "UPDATE central_operations SET reviewed_at=? WHERE operation_id='fixture-operation-0'",
                        (1 if n % 2 else None,),
                    )
                    db.execute(
                        "INSERT INTO audit(created_at,action,outcome) VALUES(unixepoch(),'operation.review',?)",
                        ("confirmed" if n % 2 else "unknown",),
                    )
                ready.set()
                n += 1

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(writer)
        try:
            check(ready.wait(5), "review writer started")
            checkpoints = []
            for _ in range(4):
                page = json.loads(cli(binary, "export-audit", "--database", path).stdout)
                expected = int(page["items"][-1]["outcome"] == "unknown")
                info = page["diagnostics"]
                check(
                    info["unknownOperations"] == expected and info["auditEvents"] == len(page["items"]),
                    "snapshot",
                )
                checkpoints.append(page["nextAfter"])
            check(checkpoints[-1] > checkpoints[0], "writer committed between exports")
        finally:
            done.set()
            future.result()


def audit_legacy(binary, path, config):
    # Synthetic Rust-only fixture. No historical Python database is opened or converted.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TABLE central_batch_members")
        db.execute("DROP TABLE central_batches")
    cli(binary, "export-audit", "--database", path, success=False)
    for version in (14, 15, 21, 22, 26):
        with closing(sqlite3.connect(path)) as db:
            db.execute(f"PRAGMA user_version={version}")
        if 15 <= version < 22:
            info = compare_page(binary, path)["diagnostics"]
            check(not info["operationNearCapacity"], "legacy target usage without batch slots")
            cli(binary, "--check", "-c", config, success=False)
        else:
            cli(binary, "export-audit", "--database", path, success=False)
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version=21")
        db.execute("PRAGMA application_id=0")
    cli(binary, "export-audit", "--database", path, success=False)


async def probe(binary, root):
    port = free_port()
    check(port not in (6201, 6202, 7002), "test listener")
    pins = root / "known_hosts"
    pins.touch(mode=0o600)
    with start_rust(root, port, binary) as (initial, cert, path):
        await workspaces(port, initial, cert, path)
        page = compare_page(binary, path)
        check(
            page["diagnostics"]["retentionDays"] == 30 and page["diagnostics"]["capacity"] == 10000,
            "defaults",
        )
    first = audit_pages(binary, path)
    audit_categories(binary, path)
    audit_pagination(binary, path)
    unsafe_paths(binary, path)
    # Invalid settings fail before store initialization. --check never applies a policy.
    before = path.stat().st_mtime_ns, path.read_bytes()
    for key, values in ((DAYS, ("0", "3651", "")), (CAPACITY, ("99", "1000001", "fixture-invalid"))):
        for value in values:
            with patch.dict(os.environ, {key: value}):
                result = cli(binary, "--check", "-c", root / "test.toml", success=False)
                check(key.encode() in result.stderr, "policy error should identify the setting")
    with patch.dict(os.environ, {DAYS: "1", CAPACITY: "100"}):
        cli(binary, "--check", "-c", root / "test.toml")
    check(before == (path.stat().st_mtime_ns, path.read_bytes()), "preflight wrote state")
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany(
            "INSERT INTO audit(created_at,action,outcome) VALUES(?,'login','success')", [(time(),)] * 102
        )
        db.execute(
            "INSERT INTO audit(created_at,action,outcome) VALUES(?,'login','success')", (time() - 2 * 86400,)
        )
    for days, capacity in ((3650, 1000000), (1, 100)):
        with patch.dict(os.environ, {DAYS: str(days), CAPACITY: str(capacity)}):
            with start_rust(root, port, binary):
                data = compare_page(binary, path)
                info = data["diagnostics"]
                check((info["retentionDays"], info["capacity"]) == (days, capacity), "persisted policy")
    check(data["retentionGap"] and info["auditEvents"] == 99, "startup age and capacity pruning")
    resumed = compare_page(
        binary,
        path,
        after=first["nextAfter"],
        stream=first["stream"],
        last_event=first["items"][0]["eventId"],
    )
    check(resumed["retentionGap"] and resumed["purgedThrough"] > first["nextAfter"], "purged anchor")
    check(resumed["items"] == data["items"], "restart at the first retained event")
    check(data["purgedThrough"] > data["items"][-1]["sequence"], "late expired event purged on startup")
    audit_risk(binary, path, data["purgedThrough"])
    concurrent_reviews(binary, path)
    audit_legacy(binary, path, root / "test.toml")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="rc-audit-", dir="/tmp") as directory:
        root = Path(directory)
        with private_environment(root):
            asyncio.run(probe(binary, root))
    print("PASS F04-002, F23-003–009: workspace, audit retention, checkpoints, pagination, privacy, risk")


if __name__ == "__main__":
    main()
