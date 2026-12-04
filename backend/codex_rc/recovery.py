"""Quarantine recovered RC stores until checked against authoritative current state."""

from __future__ import annotations

import argparse
from contextlib import closing, ExitStack
import hmac
import json
from pathlib import Path
import sqlite3
from time import time

from .central.config import private_file, read_key, validate_private_dir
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
    combined = (directory / "manifest.json").is_file()
    central = (directory / "central" if combined else directory) / "central.sqlite3"
    local = directory / "local/remember-sessions.sqlite3" if combined else None
    return central, local


def inspect_restore(directory):
    central, local = layout(directory)
    results = []
    for path in (central, local):
        if path:
            with closing(connect(path, "ro")) as db:
                record = marker(db)
                if not record:
                    raise ValueError("Expected a staged recovery with a quarantine checkpoint.")
                results.append(record)
    if len(set(results)) != 1:
        raise ValueError("Recovery stores have different checkpoints.")
    return {"mode": "combined" if local else "central", "authorization": results[0][1]}


def compare_history(src, dst, local_source, conflicts):
    if local_source:
        original = local_source
        for label, table, cols in (
            (
                "local_credentials",
                "rc_metadata",
                "value FROM rc_metadata WHERE key='credential_generation'",
            ),
            ("local_operations", "operations", "id,fingerprint,state FROM operations ORDER BY id"),
        ):
            if rows(original, "SELECT " + cols) != rows(
                dst, "SELECT " + cols.replace("FROM " + table, "FROM local." + table)
            ):
                conflicts.append(label)
    for table, sort in (
        ("socket_policy", "id"),
        ("web_auth_key", "id"),
        ("vault_manifest", "id"),
        ("native_interaction_claims", "fingerprint"),
    ):
        sql = f"SELECT * FROM {table} ORDER BY {sort}"
        if rows(src, sql) != rows(dst, sql):
            conflicts.append(table)
    ops = "SELECT target_id,operation_id,fingerprint,state,reviewed_at FROM central_operations ORDER BY target_id,operation_id"
    if rows(src, ops) != rows(dst, ops):
        conflicts.append("central_operations")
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
    if dst.execute("SELECT 1 FROM web_sessions LIMIT 1").fetchone() or (
        local_source and dst.execute("SELECT 1 FROM local.devices WHERE revoked=0 LIMIT 1").fetchone()
    ):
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


def reconcile(
    directory,
    current_central,
    *,
    current_local=None,
    current_owner=None,
    local_token=None,
    local_account=None,
    apply=False,
):
    central, local = layout(directory)
    if bool(local) != bool(current_local):
        raise ValueError("Supply an authoritative configuration for the same deployment mode.")
    paths = [(central, current_central)]
    if local:
        paths.append((local, current_local))
    all_files = [p for pair in paths for p in pair]
    if len({(p.stat().st_dev, p.stat().st_ino) for p in all_files}) != len(all_files):
        raise ValueError("Reconciliation requires distinct source and restored databases.")
    conflicts = []
    if not hmac.compare_digest(
        read_key(central.parent / "session-key"), read_key(current_central.parent / "session-key")
    ):
        raise ValueError("Current and staged Central identities differ.")
    if local:
        manifest = json.loads((directory / "manifest.json").read_bytes())
        if manifest["localAuth"] == "password":
            saved_account = local.parent / "web-account.json"
            if local_account is None:
                conflicts.append("local_credentials")
            else:
                private_file(local_account)
                private_file(saved_account)
                if not hmac.compare_digest(saved_account.read_bytes(), local_account.read_bytes()):
                    conflicts.append("local_credentials")
        elif local_account is not None:
            conflicts.append("local_credentials")
        if manifest["localOwner"] != current_owner or not hmac.compare_digest(
            (local.parent / "access-token").read_bytes(), local_token.encode()
        ):
            conflicts.append("local_identity")
    counts = {
        "disabledUsers": 0,
        "departedUsers": 0,
        "disabledTargets": 0,
        "revokedBindings": 0,
        "removedGrants": 0,
    }
    with ExitStack() as stack:
        lock_paths = all_files if apply else [p[0] for p in paths]
        stack.enter_context(instance_locks(*lock_paths))
        status = inspect_restore(directory)
        sources = {}
        for path in sorted([p[1] for p in paths]):
            db = stack.enter_context(closing(connect(path, "rw" if apply else "ro")))
            # Hold both authorization watermarks through publication. Never commit source changes.
            db.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
            source_marker = marker(db)
            if source_marker and source_marker[1] != "released":
                raise ValueError("An isolated recovery cannot be the current authority.")
            sources[path] = db
        src = sources[current_central]
        if src.execute("PRAGMA user_version").fetchone()[0] < 18:
            raise ValueError("Current authorization requires the v18 revocation ledger.")
        dst = stack.enter_context(closing(connect(central, "rw" if apply else "ro")))
        if local:
            private_file(local)
            dst.execute(
                "ATTACH DATABASE ? AS local",
                (local.absolute().as_uri() + ("?mode=rw" if apply else "?mode=ro"),),
            )
        if apply:
            # Rollback journals on the same filesystem make the two-store release atomic.
            if local and central.stat().st_dev != local.stat().st_dev:
                raise ValueError("Stage combined databases on one filesystem.")
            for schema in ("main", "local") if local else ("main",):
                if dst.execute(f"PRAGMA {schema}.journal_mode=DELETE").fetchone()[0] != "delete":
                    raise ValueError("Cannot enable atomic recovery journaling.")
                dst.execute(f"PRAGMA {schema}.synchronous=FULL")
        dst.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
        compare_history(src, dst, sources.get(current_local), conflicts)
        blocked_users = reconcile_users(src, dst, counts, conflicts, apply)
        reconcile_targets(src, dst, blocked_users, counts, apply)
        if apply and conflicts:
            dst.rollback()
            dst.execute("BEGIN IMMEDIATE")
            for schema in ("main", "local") if local else ("main",):
                dst.execute(f"UPDATE {schema}.restore_checkpoint SET state='isolated' WHERE id=1")
            dst.commit()
            status["authorization"] = "isolated"
        if apply and not conflicts:
            for row in src.execute("SELECT kind,object_id,revoked FROM revocations"):
                dst.execute(
                    "INSERT INTO revocations VALUES(?,?,?) ON CONFLICT(kind,object_id) DO UPDATE SET revoked=MAX(revoked,excluded.revoked)",
                    tuple(row),
                )
            for schema in ("main", "local") if local else ("main",):
                dst.execute(f"UPDATE {schema}.restore_checkpoint SET state='released' WHERE id=1")
            dst.commit()
            status["authorization"] = "released"
    return status | {"conflicts": sorted(set(conflicts)), "changes": counts}


def recovery_cli(argv):
    from .central.config import central_directory
    from .combined import CombinedProfile, load_profiles

    parser = argparse.ArgumentParser(prog="codex-rc reconcile-restore")
    parser.add_argument("--restore-dir", required=True, type=Path)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--current-profile", type=Path, help="Trusted current combined profile.")
    args = parser.parse_args(argv)
    directory = args.restore_dir.absolute()
    if args.inspect:
        if args.apply or args.current_profile:
            parser.error("--inspect only reads the staged checkpoint.")
        result = inspect_restore(directory)
    elif layout(directory)[1]:
        if not args.current_profile:
            parser.error("Supply the trusted current combined profile.")
        profile = CombinedProfile.read(args.current_profile)
        local, central = load_profiles(profile.local, profile.central)
        result = reconcile(
            directory,
            central.database,
            current_local=local.session_db,
            current_owner=str(profile.owner) if profile.owner else None,
            local_token=local.token,
            local_account=local.local_account_path if local.auth_mode == "password" else None,
            apply=args.apply,
        )
    else:
        if args.current_profile:
            parser.error("Use CODEX_RC_CENTRAL_DIR for the current standalone authority.")
        result = reconcile(directory, central_directory() / "central.sqlite3", apply=args.apply)
    print(json.dumps(result, separators=(",", ":")))
    return 1 if result.get("conflicts") else 0
