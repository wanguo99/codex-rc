"""Durable owner intent. Only the runtime owns transports and timers."""

import hashlib
import json
from uuid import uuid4
from random import uniform

from ..domain import Conflict
from ..usage import Usage
from .connection_attempts import latest_attempt

SCOPE = "workspace_id=? AND user_id=? AND target_id=?"


def scope(owner, target):
    return owner.workspace_id, owner.user_id, target


def read(db, owner, target):
    return db.execute("SELECT * FROM target_recovery WHERE " + SCOPE, scope(owner, target)).fetchone()


# Use the same selection when staging and when checking the isolated copy
# before release. Legacy timestamps alone cannot identify the verified account.
IMPORT_CHECK_CANDIDATES = """
        SELECT DISTINCT b.workspace_id,b.user_id,b.target_id FROM approved_bindings b
        JOIN target_grants g USING(workspace_id,user_id,target_id)
        LEFT JOIN target_recovery r USING(workspace_id,user_id,target_id)
        LEFT JOIN target_passwords p USING(workspace_id,user_id,target_id)
        LEFT JOIN target_credentials k USING(workspace_id,user_id,target_id)
        WHERE b.enabled=1 AND g.role='owner'
          AND EXISTS (SELECT 1 FROM connection_attempts a
                      WHERE a.target_id=b.target_id AND a.verified_at IS NOT NULL)
          AND (p.revision IS NOT NULL OR k.kind='dedicated')
          AND NOT COALESCE(r.policy='enabled' AND length(r.binding_digest)=64
              AND r.operation_id=(SELECT operation_id FROM connection_attempts
                  WHERE target_id=b.target_id ORDER BY created_at DESC,rowid DESC LIMIT 1)
              AND ((r.password_revision=p.revision AND r.key_revision IS NULL)
              OR (k.kind='dedicated' AND r.key_revision=k.revision AND r.password_revision IS NULL)),0)"""


def stage_import_checks(db):
    """Only an offline schema upgrade creates this checkpoint in its isolated copy."""
    db.execute("""CREATE TABLE IF NOT EXISTS restore_connection_checks (
        workspace_id TEXT NOT NULL,user_id TEXT NOT NULL,target_id TEXT NOT NULL,
        PRIMARY KEY(workspace_id,user_id,target_id))""")
    db.execute("INSERT OR IGNORE INTO restore_connection_checks " + IMPORT_CHECK_CANDIDATES)


def has_import_checks(db):
    sql = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='restore_connection_checks'"
    return db.execute(sql).fetchone() is not None


def import_pending(db, owner, target):
    if not has_import_checks(db):
        return False
    return bool(
        db.execute("SELECT 1 FROM restore_connection_checks WHERE " + SCOPE, scope(owner, target)).fetchone()
    )


async def digest(entry, binding_id):
    epoch = entry.manager.epoch
    probe = entry.usage.identity_probe()
    identity = await Usage.read_identity(entry.rpc, fresh=True, allow_accountless=True)
    if not identity or epoch != entry.manager.epoch:
        raise Conflict("无法核验 Codex 账号。")
    entry.usage.bind_account(epoch, identity, probe)
    return hashlib.sha256(json.dumps([binding_id, identity]).encode()).hexdigest()


async def configure(runtime, owner, target, body):
    repo = runtime.registry.repo
    enabled = body.policy == "enabled"
    proof = password = key = operation = None
    if enabled:
        entry = runtime.reader(owner, target)
        with repo.db() as db:
            binding = runtime.registry.owned_ssh(db, owner, target)
        proof = await digest(entry, binding["id"])
        if runtime.reader(owner, target) is not entry:
            raise Conflict("连接已变化。")
        operation = entry.operation
    with repo.db(write=True) as db:
        runtime.registry.require_active(db, owner)
        runtime.registry.owned_ssh(db, owner, target)
        row = read(db, owner, target)
        if (row["revision"] if row else 0) != body.expectedRevision or runtime._disconnect_epoch(
            target
        ) != body.connectionEpoch:
            raise Conflict("连接或恢复设置已变化，请刷新。")
        if enabled:
            password, key = runtime.saved_restore_revisions(db, owner, target, mode="explicit")
            if not (password or key) or latest_attempt(db, target)["operation_id"] != operation:
                raise Conflict("请先验证并保存当前 SSH 凭据。")
        db.execute(
            """INSERT OR REPLACE INTO target_recovery
        (workspace_id,user_id,target_id,policy,revision,binding_digest,password_revision,key_revision,operation_id)
        VALUES(?,?,?,?,?,?,?,?,?)""",
            (*scope(owner, target), body.policy, body.expectedRevision + 1, proof, password, key, operation),
        )
    if not enabled:
        current = runtime.active.get(target)
        if target in runtime.recovering or (current and current.automatic and not current.online):
            await runtime.stop(target)
    repo.audit(owner, "target.recovery", body.policy, target)
    return runtime.status(owner, target)


def deadline(now, step, offsets, attempts, jitter=uniform):
    if step < len(offsets):
        delay = offsets[step] - (offsets[step - 1] if step else 0)
    else:
        delay = (120 if step == len(offsets) else 300) + jitter(0, 10)
    return max(now + delay, attempts[-5] + 300 if len(attempts) >= 5 else now)


def prepare(db, owner, target, row, now, offsets, stable):
    generation = row["generation"] if not stable else None
    step = row["step"] if generation else 0
    due = row["next_at"] if generation else None
    if due is None:
        attempts = [
            r[0]
            for r in db.execute(
                """SELECT created_at FROM connection_attempts
        WHERE target_id=? AND operation_id GLOB 'recovery-*' AND created_at>? ORDER BY created_at""",
                (target, now - 300),
            )
        ]
        due = deadline(now, step, offsets, attempts)
    generation = generation or str(uuid4())
    db.execute(
        """UPDATE target_recovery SET generation=?,step=?,next_at=?,start_claimed=? WHERE """ + SCOPE,
        (generation, step, due, 0 if stable else row["start_claimed"], *scope(owner, target)),
    )
    return generation, max(0, due - now)


def update(db, owner, target, fields, *values):
    db.execute(
        "UPDATE target_recovery SET " + fields + " WHERE " + SCOPE + " AND policy='enabled'",
        (*values, *scope(owner, target)),
    )
