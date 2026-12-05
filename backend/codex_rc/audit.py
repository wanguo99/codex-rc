"""Bounded, deployment-owner audit export for Local and Central private stores."""

import argparse
from contextlib import closing
from dataclasses import dataclass
import hmac
import json
import os
from pathlib import Path
import sqlite3
import stat


@dataclass(frozen=True)
class AuditPolicy:
    days: int = 30
    capacity: int = 10000

    def __post_init__(self):
        if not 1 <= self.days <= 3650 or not 100 <= self.capacity <= 1000000:
            raise ValueError("Audit retention must be 1–3650 days and capacity 100–1000000 events.")

    @classmethod
    def from_env(cls):
        return cls(
            int(os.environ.get("CODEX_RC_AUDIT_DAYS", "30")),
            int(os.environ.get("CODEX_RC_AUDIT_CAPACITY", "10000")),
        )


def prune_sql(clock):
    return f"""DELETE FROM audit WHERE {clock} < unixepoch() - (SELECT days * 86400 FROM audit_stream)
        OR seq <= (SELECT high - capacity FROM audit_stream)"""


def migration(clock):
    return (
        """CREATE TABLE audit_stream (id INTEGER PRIMARY KEY CHECK(id=1),stream TEXT NOT NULL,
            redaction_key BLOB NOT NULL,high INTEGER NOT NULL,purged INTEGER NOT NULL,
            days INTEGER NOT NULL,capacity INTEGER NOT NULL)""",
        """INSERT INTO audit_stream SELECT 1,lower(hex(randomblob(16))),randomblob(32),COALESCE(MAX(id),0),0,30,10000 FROM audit""",
        "ALTER TABLE audit ADD COLUMN seq INTEGER",
        "ALTER TABLE audit ADD COLUMN event_key TEXT",
        "UPDATE audit SET seq=id,event_key=lower(hex(randomblob(16)))",
        "CREATE UNIQUE INDEX audit_sequence ON audit(seq)",
        f"CREATE INDEX audit_expiry ON audit({clock})",
        f"""CREATE TRIGGER audit_append AFTER INSERT ON audit BEGIN
            UPDATE audit_stream SET high=high+1;
            UPDATE audit SET seq=(SELECT high FROM audit_stream),event_key=lower(hex(randomblob(16))) WHERE id=NEW.id;
            {prune_sql(clock)};
        END""",
        """CREATE TRIGGER audit_purge AFTER DELETE ON audit BEGIN
            UPDATE audit_stream SET purged=MAX(purged,OLD.seq);
        END""",
    )


def configure(db, clock, policy):
    db.execute("UPDATE audit_stream SET days=?,capacity=? WHERE id=1", (policy.days, policy.capacity))
    db.execute(prune_sql(clock))


# Unknown legacy fields have no trusted schema. Export only known categories and pseudonymous identifiers.
_OPERATIONS = set(
    "resume message interrupt interaction create rename archive unarchive delete settings permissions queue_add queue_update queue_delete queue_reorder queue_start".split()
)
_LOCAL_OPERATIONS = (
    _OPERATIONS
    | {"answer", "operation"}
    | {"queue." + verb for verb in ("add", "update", "delete", "reorder", "start")}
)
_ACTIONS = (
    _OPERATIONS
    | {"thread." + name for name in _OPERATIONS}
    | set(
        "login logout ssh.login user.create user.enabled user.disabled password.change password.forget device.revoke "
        "account.register account.recovery.configure account.recovery.reset account.password.temporary "
        "account.invite.issue account.invite.revoke account.invite.consume "
        "account.recovery.issue account.recovery.revoke account.recovery.consume "
        "identity.confirm pairing.create push.subscribe target.claim target.connect target.disconnect target.rename "
        "target.remove target.local_add target.local_legacy_review environment.request environment.cancel environment.enroll credential.prepare credential.cancel "
        "credential.rotate web_sessions.rotate vault.rotate.begin vault.rotate.extend vault.rotate.finish operation.review socket_policy.activate binding.revoke answer operation "
        "queue.add queue.update queue.delete queue.reorder queue.start".split()
    )
)
_OUTCOMES = set(
    "success rejected confirmed unknown awaiting_confirmation submitting ownership_changed accepted".split()
)


def export_page(db, mode, *, after=0, limit=100, stream=None, last_event=None):
    if mode not in {"central", "local"} or not 0 <= after <= 2**63 - 1 or not 1 <= limit <= 1000:
        raise ValueError("Invalid audit mode, event sequence or page size.")
    info = db.execute("SELECT * FROM audit_stream WHERE id=1").fetchone()
    if stream is not None and stream != info["stream"] or after > info["high"]:
        raise ValueError("Audit checkpoint belongs to another store or a newer recovery point.")
    gap = after < info["purged"]
    if last_event:
        anchor = db.execute("SELECT event_key FROM audit WHERE seq=?", (after,)).fetchone()
        if anchor is None:
            if after > info["purged"]:
                raise ValueError("Audit checkpoint is unavailable.")
            gap = True
        elif anchor[0] != last_event:
            raise ValueError("Audit checkpoint changed after recovery.")
    if mode == "central":
        fields = "created_at AS at,user_id AS actor,device_id AS device,object_id AS object,operation_id AS operation"
        unresolved = db.execute(
            "SELECT COUNT(*) FROM central_operations WHERE state='unknown' AND reviewed_at IS NULL"
        ).fetchone()[0]
        operations_capacity = 10000
        peak = db.execute(
            "SELECT COALESCE(MAX(n),0) FROM (SELECT count(*) AS n FROM central_operations GROUP BY target_id)"
        ).fetchone()[0]
        shared = db.execute("SELECT COUNT(*) FROM native_interaction_claims").fetchone()[0]
    else:
        fields = "at,NULL AS actor,device,object,NULL AS operation"
        unresolved = db.execute("SELECT COUNT(*) FROM operations WHERE state='unknown'").fetchone()[0]
        operations_capacity = 20000
        peak = db.execute("SELECT COUNT(*) FROM operations").fetchone()[0]
        shared = 0
    events = db.execute(
        "SELECT seq,event_key,action,outcome," + fields + " FROM audit WHERE seq>? ORDER BY seq LIMIT ?",
        (after, limit + 1),
    ).fetchall()

    def pseudonym(kind, value):
        if not value:
            return None
        return hmac.digest(info["redaction_key"], (kind + ":" + str(value)).encode(), "sha256").hex()[:32]

    items = []
    for row in events[:limit]:
        action = row["action"] if row["action"] in _ACTIONS else "other"
        operation = (
            row["object"]
            if mode == "local"
            and row["outcome"] in {"submitting", "awaiting_confirmation", "unknown", "confirmed", "rejected"}
            and action in _LOCAL_OPERATIONS
            else row["operation"]
        )
        items.append(
            {
                "sequence": row["seq"],
                "eventId": row["event_key"],
                "at": row["at"] if isinstance(row["at"], (float, int)) else None,
                "action": action,
                "outcome": row["outcome"] if row["outcome"] in _OUTCOMES else "other",
                "actor": pseudonym("actor", row["actor"]),
                "device": pseudonym("device", row["device"]),
                "object": pseudonym("object", row["object"]),
                "operation": pseudonym("operation", operation),
            }
        )
    count = db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
    return {
        "stream": info["stream"],
        "items": items,
        "nextAfter": items[-1]["sequence"] if items else after,
        "hasMore": len(events) > limit,
        "retentionGap": gap,
        "purgedThrough": info["purged"],
        "diagnostics": {
            "auditEvents": count,
            "retentionDays": info["days"],
            "capacity": info["capacity"],
            "auditNearCapacity": count * 10 >= info["capacity"] * 9,
            "unknownOperations": unresolved,
            "operationNearCapacity": peak * 10 >= operations_capacity * 9,
            "sharedClaims": shared,
            "sharedNearCapacity": shared >= 18000,
        },
    }


def audit_cli(argv):
    parser = argparse.ArgumentParser(prog="codex-rc export-audit")
    parser.add_argument("--mode", choices=["local", "central"], required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--after", type=int, default=0)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--stream")
    parser.add_argument("--last-event")
    args = parser.parse_args(argv)
    path = args.database.expanduser().absolute()
    for entry, expected in ((path.parent, stat.S_ISDIR), (path, stat.S_ISREG)):
        st = entry.lstat()
        if not expected(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError(
                "Audit export requires a private database and directory owned by the current user."
            )
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        page = export_page(
            db, args.mode, after=args.after, limit=args.limit, stream=args.stream, last_event=args.last_event
        )
    print(json.dumps(page, separators=(",", ":")))
    return 0
