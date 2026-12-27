"""P0-01D. Exercise only fresh private Rust state and compare the CLI to the Python projection."""

import argparse
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import ssl
import subprocess
import tempfile
from time import time
from unittest.mock import patch

import httpx

from codex_rc.audit import export_page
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
    for args in (
        ("--stream", "wrong"),
        ("--after", "1", "--last-event", "wrong"),
        ("--limit", "1001"),
        ("--after", "-1"),
    ):
        cli(binary, "export-audit", "--database", path, *args, success=False)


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
    audit_pages(binary, path)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="rc-audit-", dir="/tmp") as directory:
        root = Path(directory)
        with private_environment(root):
            asyncio.run(probe(binary, root))
    print("PASS F04-002, F23-003, F23-005: workspace ownership, audit retention and private read-only export")


if __name__ == "__main__":
    main()
