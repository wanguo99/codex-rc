"""Quarantine recovered RC stores until checked against authoritative current state."""

from __future__ import annotations

import argparse
from contextlib import closing, ExitStack
import hmac
import json
from pathlib import Path
import sqlite3
from time import time

from .server.config import private_file, read_key, validate_private_dir
from .instance import instance_locks

TABLE = "restore_checkpoint"


def marker(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        row = db.execute("SELECT checkpoint,state FROM restore_checkpoint WHERE id=1").fetchone()
        if not row:
            raise ValueError("Invalid recovery checkpoint.")
        return tuple(row)
    return None


def quarantine(db, checkpoint):
    db.execute("""CREATE TABLE IF NOT EXISTS restore_checkpoint (
               id INTEGER PRIMARY KEY CHECK(id=1),checkpoint TEXT NOT NULL,state TEXT NOT NULL
               CHECK(state IN ('isolated','released')))""")
    db.execute("INSERT OR REPLACE INTO restore_checkpoint VALUES (1,?,'isolated')", (checkpoint,))


def require_released(path):
    if path is None or not path.exists():
        return
    private_file(path)
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)) as db:
        record = marker(db)
    if record and record[1] != "released":
        raise ValueError("Recovered data is isolated. Check current authorization with reconcile-restore.")


def connect(path, mode):
    private_file(path)
    db = sqlite3.connect(path.absolute().as_uri() + "?mode=" + mode, uri=True, timeout=3)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def rows(db, sql, params=()):
    return [tuple(r) for r in db.execute(sql, params)]


def layout(directory):
    validate_private_dir(directory)
    return directory / "central.sqlite3"


def inspect_restore(directory):
    with closing(connect(layout(directory), "ro")) as db:
        record = marker(db)
        if not record:
            raise ValueError("Expected a staged recovery with a quarantine checkpoint.")
    return {"authorization": record[1]}


def compare_history(src, dst, conflicts):
    from .server.device_recovery import IMPORT_CHECK_CANDIDATES, has_import_checks
    from .server.repository import BASE_SCHEMA_VERSION, SCHEMA_VERSION

    source_version, staged_version = (db.execute("PRAGMA user_version").fetchone()[0] for db in (src, dst))
    if not all(BASE_SCHEMA_VERSION <= v <= SCHEMA_VERSION for v in (source_version, staged_version)):
        raise ValueError("Unsupported Codex RC recovery schema.")
    # An old snapshot must not re-enable a stopped device or replay an
    # already claimed start. Require the same owner intent and attempt ledger.
    recovery_sql = "SELECT * FROM target_recovery ORDER BY workspace_id,user_id,target_id"
    if source_version >= 23 > staged_version or (rows(src, recovery_sql) if source_version >= 23 else []) != (
        rows(dst, recovery_sql) if staged_version >= 23 else []
    ):
        conflicts.append("target_recovery")
    attempts = "SELECT target_id,operation_id,created_at,verified_at,error_code FROM connection_attempts ORDER BY target_id,rowid"
    if rows(src, attempts) != rows(dst, attempts):
        conflicts.append("connection_attempts")

    def recorded_checks(db):
        if not has_import_checks(db):
            return []
        return rows(db, "SELECT workspace_id,user_id,target_id FROM restore_connection_checks ORDER BY 1,2,3")

    # Only the upgraded copy has the full recovery schema on legacy imports.
    # A same-version restore must preserve exactly the remaining checks.
    if source_version < staged_version == SCHEMA_VERSION:
        expected = rows(dst, IMPORT_CHECK_CANDIDATES + " ORDER BY 1,2,3")
    else:
        expected = recorded_checks(src)
    if recorded_checks(dst) != expected:
        conflicts.append("restore_connection_checks")

    if source_version >= 22 > staged_version:
        conflicts.append("operation_schema")
    for table, sort in (
        ("socket_policy", "id"),
        ("web_auth_key", "id"),
        ("vault_manifest", "id"),
        ("native_interaction_claims", "fingerprint"),
    ):
        sql = f"SELECT * FROM {table} ORDER BY {sort}"
        if rows(src, sql) != rows(dst, sql):
            conflicts.append(table)
    operations = """SELECT target_id,operation_id,workspace_id,user_id,thread_id,action,fingerprint,
                            created_at,reviewed_at,account_scope,actor_device,origin_epoch,{},{}
                     FROM central_operations ORDER BY target_id,operation_id"""
    # Staging deliberately converts unresolved delivery to unknown. Accept
    # that conversion only on the source side, preserving the operation ID
    # and full authorization scope and detecting a changed final outcome.
    source_state = "CASE WHEN state IN ('submitting','awaiting_confirmation') THEN 'unknown' ELSE state END"
    executor = "executor_id" if source_version >= 22 else "NULL"
    staged_executor = "executor_id" if staged_version >= 22 else "NULL"
    if rows(src, operations.format(executor, source_state)) != rows(
        dst, operations.format(staged_executor, "state")
    ):
        conflicts.append("central_operations")
    # A previously skipped member may have no operation row. Comparing the
    # distinct ledgers also protects its ID and decision across recovery.
    for table, sort in (
        ("central_batches", "target_id,batch_id"),
        ("central_batch_members", "target_id,batch_id,position"),
    ):
        sql = f"SELECT * FROM {table} ORDER BY {sort}"
        source = rows(src, sql) if source_version >= 22 else []
        staged = rows(dst, sql) if staged_version >= 22 else []
        if source != staged:
            conflicts.append(table)
    for table, order in (
        ("local_legacy_operations", "user_id,operation_id"),
        ("local_legacy_sources", "source_key"),
    ):

        def recorded(db):
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                return rows(db, f"SELECT * FROM {table} ORDER BY {order}")
            return []

        if recorded(src) != recorded(dst):
            conflicts.append(table)
    if dst.execute("SELECT 1 FROM web_sessions LIMIT 1").fetchone():
        conflicts.append("restored_devices_active")


def reconcile_users(src, dst, counts, conflicts, apply):
    blocked_users = set()
    for u in dst.execute("SELECT * FROM users").fetchall():
        now = src.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
        if now and now["enabled"]:
            if u["enabled"] and any(
                u[k] != now[k] for k in ("username", "password_hash", "platform_role", "must_change_password")
            ):
                conflicts.append("account_credentials_or_role")
            continue
        blocked_users.add(u["id"])
        departed = not now or now["departed_at"] is not None
        if not u["enabled"] and (not departed or u["departed_at"] is not None):
            continue
        if u["platform_role"] == "admin":
            conflicts.append("administrator_succession")
            continue
        counts["departedUsers" if departed else "disabledUsers"] += 1
        if apply:
            dst.execute(
                "UPDATE users SET enabled=0,password_hash=?,departed_at=? WHERE id=?",
                (
                    "!restore-closed",
                    (now["departed_at"] if now else time()) if departed else None,
                    u["id"],
                ),
            )
            dst.execute("DELETE FROM environment_requests WHERE user_id=?", (u["id"],))
    for request in dst.execute("SELECT * FROM environment_requests").fetchall():
        query = "SELECT * FROM environment_requests WHERE id=?"
        if rows(src, query, (request["id"],)) != [tuple(request)] or request["user_id"] in blocked_users:
            if apply:
                dst.execute("DELETE FROM environment_requests WHERE id=?", (request["id"],))
    return blocked_users


def reconcile_targets(src, dst, blocked_users, counts, apply):
    blocked_targets = set()
    for b in dst.execute("SELECT * FROM approved_bindings WHERE enabled=1").fetchall():
        present = src.execute(
            "SELECT * FROM approved_bindings WHERE id=? AND enabled=1", (b["id"],)
        ).fetchone()
        valid = b["user_id"] not in blocked_users and present and tuple(present) == tuple(b)
        if valid:
            claim = "SELECT socket_id FROM socket_claims WHERE binding_id=?"
            valid = rows(src, claim, (b["id"],)) == rows(dst, claim, (b["id"],))
        if valid and b["target_id"]:
            for table in ("target_credentials", "target_passwords"):
                sql = f"SELECT * FROM {table} WHERE target_id=?"
                if rows(src, sql, (b["target_id"],)) != rows(dst, sql, (b["target_id"],)):
                    valid = False
        if not valid:
            counts["revokedBindings"] += 1
            if b["target_id"]:
                blocked_targets.add(b["target_id"])
            if apply:
                dst.execute("UPDATE approved_bindings SET enabled=0 WHERE id=?", (b["id"],))
    for t in dst.execute("SELECT id,workspace_id FROM targets WHERE status!='disabled'").fetchall():
        if not src.execute(
            "SELECT 1 FROM targets WHERE id=? AND workspace_id=? AND status!='disabled'", tuple(t)
        ).fetchone():
            blocked_targets.add(t["id"])
    counts["disabledTargets"] = len(blocked_targets)
    if apply:
        for target in blocked_targets:
            dst.execute("UPDATE targets SET status='disabled' WHERE id=?", (target,))
            dst.execute("DELETE FROM target_credentials WHERE target_id=?", (target,))
            dst.execute("DELETE FROM target_passwords WHERE target_id=?", (target,))
    for g in dst.execute("SELECT workspace_id,target_id,user_id,role FROM target_grants").fetchall():
        if (
            g["user_id"] in blocked_users
            or g["target_id"] in blocked_targets
            or not src.execute(
                "SELECT 1 FROM target_grants WHERE workspace_id=? AND target_id=? AND user_id=? AND role=?",
                tuple(g),
            ).fetchone()
        ):
            counts["removedGrants"] += 1
            if apply:
                params = tuple(g)[:3]
                for table in ("target_passwords", "target_credentials", "target_grants"):
                    dst.execute(
                        f"DELETE FROM {table} WHERE workspace_id=? AND target_id=? AND user_id=?", params
                    )


def reconcile(directory, current_database, *, apply=False):
    staged_database = layout(directory)
    all_files = [staged_database, current_database]
    if len({(p.stat().st_dev, p.stat().st_ino) for p in all_files}) != len(all_files):
        raise ValueError("Reconciliation requires distinct source and restored databases.")
    conflicts = []
    if not hmac.compare_digest(
        read_key(staged_database.parent / "session-key"), read_key(current_database.parent / "session-key")
    ):
        raise ValueError("Current and staged Codex RC identities differ.")
    counts = {
        "disabledUsers": 0,
        "departedUsers": 0,
        "disabledTargets": 0,
        "revokedBindings": 0,
        "removedGrants": 0,
    }
    with ExitStack() as stack:
        lock_paths = all_files if apply else [staged_database]
        stack.enter_context(instance_locks(*lock_paths))
        status = inspect_restore(directory)
        src = stack.enter_context(closing(connect(current_database, "rw" if apply else "ro")))
        # Hold the source authorization watermark through publication; never commit source changes.
        src.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
        source_marker = marker(src)
        if source_marker and source_marker[1] != "released":
            raise ValueError("An isolated recovery cannot be the current authority.")
        if src.execute("PRAGMA user_version").fetchone()[0] < 18:
            raise ValueError("Current authorization requires the v18 revocation ledger.")
        dst = stack.enter_context(closing(connect(staged_database, "rw" if apply else "ro")))
        if apply:
            if dst.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise ValueError("Cannot enable atomic recovery journaling.")
            dst.execute("PRAGMA synchronous=FULL")
        dst.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
        compare_history(src, dst, conflicts)
        blocked_users = reconcile_users(src, dst, counts, conflicts, apply)
        reconcile_targets(src, dst, blocked_users, counts, apply)
        if apply and conflicts:
            dst.rollback()
            dst.execute("BEGIN IMMEDIATE")
            dst.execute("UPDATE restore_checkpoint SET state='isolated' WHERE id=1")
            dst.commit()
            status["authorization"] = "isolated"
        if apply and not conflicts:
            for row in src.execute("SELECT kind,object_id,revoked FROM revocations"):
                dst.execute(
                    "INSERT INTO revocations VALUES(?,?,?) ON CONFLICT(kind,object_id) DO UPDATE SET revoked=MAX(revoked,excluded.revoked)",
                    tuple(row),
                )
            dst.execute("UPDATE restore_checkpoint SET state='released' WHERE id=1")
            dst.commit()
            status["authorization"] = "released"
    return status | {"conflicts": sorted(set(conflicts)), "changes": counts}


def recovery_cli(argv):
    from .server.config import state_directory
    from .config_file import configuration_environment

    parser = argparse.ArgumentParser(prog="codex-rc reconcile-restore")
    parser.add_argument("-c", "--config", type=Path)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--restore-dir", required=True, type=Path)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    directory = args.restore_dir.absolute()
    if args.inspect:
        if args.apply:
            parser.error("--inspect only reads the staged checkpoint.")
        result = inspect_restore(directory)
    else:
        with configuration_environment(args.config, data_dir=args.data_dir):
            result = reconcile(directory, state_directory() / "central.sqlite3", apply=args.apply)
    print(json.dumps(result, separators=(",", ":")))
    return 1 if result.get("conflicts") else 0
