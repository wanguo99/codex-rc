"""Create and inspect the one fixed synthetic workload accepted by the rehearsal."""

from contextlib import closing
from math import isfinite
import os
import sqlite3
from time import time

import asyncssh

from codex_rc.platform import host
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import StateRepository
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.trusted_hosts import RemoteOnlySSHHosts, canonical_host_key
from codex_rc.server.vault import CredentialVault, read_vault_key

from .native import DB, PERSONAL, SCHEMA, native_lock, read, require, writer

HASH = "synthetic-transfer-only"
OLD = "synthetic-old-browser"
NEW = "synthetic-new-browser"
SECRET = "synthetic-ssh-password"
LOCAL = "Transfer loopback"
REMOTE = "Transfer remote"


def populate(state):
    with StateRepository.inspect(state / DB) as db:
        require(
            db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA
            and [tuple(r) for r in db.execute("SELECT username,platform_role FROM users")]
            == [("transfer-admin", "admin")],
            "unexpected setup image",
        )
    repo = StateRepository(state / DB)
    owner, member, _ = [
        repo.create_user("transfer-" + name, HASH)["id"] for name in ("owner", "member", "later")
    ]
    device = repo.issue(owner, HASH, OLD, time() + 3600)
    identity = repo.identity(OLD)
    require(identity.device_id == device and repo.active_device(owner, device), "inactive source browser")
    registry = TargetRegistry(repo)
    key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
    loopback = ApprovedSSHBinding("127.0.0.1", 22, "fixture", "/fixture/local.sock", key)
    remote = ApprovedSSHBinding("192.0.2.18", 22, "fixture", "/fixture/remote.sock", key)
    target = registry.claim(identity, registry.approve(owner, LOCAL, loopback))
    approval = registry.approve(owner, REMOTE, remote)
    revoked = registry.claim(identity, approval)
    vault = CredentialVault(registry, read_vault_key(state))
    vault.generate(identity, target, 0)
    vault.prepare_rotation(identity, target, 1)
    vault.generate(identity, revoked, 0)
    with repo.db(write=True) as db:
        saved = vault.prepare_password(db, identity, target, SECRET)
        vault.commit_password(db, identity, target, saved)
        created = time()
        db.execute(
            """INSERT INTO central_operations
               (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                created_at,updated_at,account_scope,actor_device,origin_epoch,executor_id)
               VALUES (?,?,?,'fixture-operation','fixture-thread','interaction','fixture-fingerprint',
                       'awaiting_confirmation',?,?,'fixture-account',?,'fixture-epoch','fixture-executor')""",
            (target, identity.workspace_id, owner, created, created, identity.device_id),
        )
        db.execute(
            "INSERT INTO central_push_subscriptions VALUES (?,?,'fixture-push','{}')",
            (identity.device_id, owner),
        )
    with closing(sqlite3.connect(state / PERSONAL)) as db, db:
        db.execute(
            "INSERT INTO reading VALUES (?,'fixture-account','fixture-thread',0,17,'fixture')", (target,)
        )
    return registry, member, approval


def rotate(cli, state):
    path = state / DB
    args = ("--database", path, "--from-version", "1")
    original = read(state / "vault-key", 32)
    with writer(state):
        cli.call("rotate-vault", *args, reject=True)
        cli.call("rotate-web-sessions", *args, reject=True)
    partial = cli.call("rotate-vault", *args, "--batch-size", "1", "--one-batch")
    require(partial == {"version": 1, "remaining": 3, "complete": False}, "rotation did not pause")
    cli.call("backup", "--database", path, reject=True)
    if os.name == "nt":
        with host.open_private_read(state / "vault-key"):
            cli.call("rotate-vault", *args, reject=True)
        cli.call("backup", "--database", path, reject=True)
    result = cli.call("rotate-vault", *args)
    require(
        result == {"version": 2, "remaining": 0, "complete": True}
        and read(state / "vault-key", 32) != original
        and not (state / "vault-key.next-2").exists(),
        "credential rotation failed",
    )


def create(cli, state):
    cli.initialize(state)
    registry, member, approval = populate(state)
    rotate(cli, state)
    # Rust serializes concurrent snapshot writers with an explicit lock.
    # Demonstrate exclusion and successful retry against the same installation.
    with native_lock(state / "rust-backup.lock"):
        cli.call("backup", "--database", state / DB, reject=True)
    with (
        writer(state),
        closing(sqlite3.connect(state / DB)) as central,
        closing(sqlite3.connect(state / PERSONAL)) as personal,
    ):
        for db in (central, personal):
            require(db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal", "WAL unavailable")
        central.execute("UPDATE targets SET label='uncommitted'")
        personal.execute("UPDATE reading SET revision=99")
        require(central.in_transaction and personal.in_transaction, "missing concurrent transactions")
        initial = cli.backup(state)
        require(central.in_transaction and personal.in_transaction, "online writes interrupted")
        central.rollback()
        personal.rollback()
    registry.revoke(approval)
    registry.repo.set_enabled(member, False)
    with registry.repo.db(write=True) as db:
        db.execute("UPDATE central_operations SET state='unknown',updated_at=?", (time(),))
    final = cli.backup(state)
    require(initial != final, "snapshot replaced")
    require(check_image(initial) == check_image(final, revoked=True), "snapshot identities differ")
    return initial, final


def rows(db, sql):
    return [tuple(row) for row in db.execute(sql)]


def ledger(directory):
    with StateRepository.inspect(directory / DB) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        entries = rows(db, "SELECT kind,object_id,revoked FROM revocations")
    result = {(kind, ident): at for kind, ident, at in entries}
    require(
        len(result) == len(entries)
        and all(type(at) in (int, float) and isfinite(at) and at > 0 for at in result.values()),
        "invalid revocation history",
    )
    return result


def check_chronology(initial, final, times):
    """Compare the source publication times with the two authenticated images."""

    def history(directory):
        with StateRepository.inspect(directory / DB) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            (entry,) = rows(
                db,
                """SELECT s.issued_at, s.expires_at, o.created_at, o.updated_at
                   FROM web_sessions s JOIN central_operations o
                   ON s.user_id=o.user_id AND s.device_id=o.actor_device""",
            )
        require(all(isfinite(t) and t > 0 for t in entry), "invalid source history")
        return entry

    online, stopped = history(initial), history(final)
    issued, expires, created, updated = online
    first, last = (int(times[key]) / 1_000_000_000 for key in ("initial", "final"))
    require(
        online[:3] == stopped[:3]
        and issued <= created == updated <= first < stopped[3] <= last < expires
        and not ledger(initial)
        and all(int(first) <= t <= int(last) for t in ledger(final).values()),
        "publication times disagree with sealed operation or revocation history",
    )


def check_image(directory, *, revoked=False, restored=False, later=False):
    """Derive identities from the verified databases, never from packet-supplied paths."""
    with StateRepository.inspect(directory / DB) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        people = rows(db, "SELECT username,id,enabled,platform_role FROM users ORDER BY username")
        require(
            [(name, enabled, role) for name, _, enabled, role in people]
            == [
                ("transfer-admin", 1, "admin"),
                ("transfer-later", int(not later), "user"),
                ("transfer-member", int(not revoked), "user"),
                ("transfer-owner", 1, "user"),
            ],
            "unexpected synthetic identities",
        )
        owner = people[-1][1]
        targets = rows(
            db,
            """SELECT t.id,t.label,t.status,b.id,b.user_id,b.address,b.enabled
               FROM targets t JOIN approved_bindings b ON b.target_id=t.id AND b.workspace_id=t.workspace_id
               ORDER BY t.label""",
        )
        require(len(targets) == 2, "missing synthetic binding")
        local, remote = targets
        require(
            local[1:3] == (LOCAL, "unconfigured")
            and local[4:] == (owner, "127.0.0.1", 1)
            and remote[1:3] == (REMOTE, "disabled" if revoked else "unconfigured")
            and remote[4:] == (owner, "192.0.2.18", int(not revoked)),
            "binding or target authorization mismatch",
        )
        require(
            rows(db, "SELECT active,pending FROM vault_manifest") == [(2, None)]
            and rows(db, "SELECT target_id,key_version FROM target_passwords") == [(local[0], 2)]
            and rows(db, "SELECT target_id,key_version FROM target_credentials ORDER BY target_id")
            == sorted([(local[0], 2)] + ([] if restored and revoked else [(remote[0], 2)])),
            "lost or unrotated credentials",
        )
        (revision,) = db.execute("SELECT revision FROM target_passwords").fetchone()
        devices = rows(db, "SELECT id,user_id,revoked_at IS NOT NULL FROM devices")
        require(len(devices) == 1 and devices[0][1:] == (owner, int(restored)), "device mismatch")
        require(
            rows(db, "SELECT digest,user_id,device_id FROM web_sessions")
            == ([] if restored else [(OLD, owner, devices[0][0])]),
            "unexpected browser authority",
        )
        if restored:
            for table in ("central_push_subscriptions", "candidate_credentials"):
                require(not db.execute(f"SELECT 1 FROM {table}").fetchone(), "restored pending authority")
        else:
            require(
                rows(db, "SELECT device_id,user_id,endpoint_digest FROM central_push_subscriptions")
                == [(devices[0][0], owner, "fixture-push")]
                and rows(db, "SELECT target_id,key_version FROM candidate_credentials") == [(local[0], 2)],
                "missing pending authority in the source snapshot",
            )
            require(
                not db.execute("SELECT 1 FROM sqlite_schema WHERE name='restore_checkpoint'").fetchone(),
                "unexpected authority checkpoint",
            )
        operation = rows(
            db,
            """SELECT target_id,user_id,actor_device,operation_id,thread_id,action,account_scope,
                      fingerprint,origin_epoch,executor_id,state FROM central_operations""",
        )
        require(
            operation
            == [
                (
                    local[0],
                    owner,
                    devices[0][0],
                    "fixture-operation",
                    "fixture-thread",
                    "interaction",
                    "fixture-account",
                    "fixture-fingerprint",
                    "fixture-epoch",
                    "fixture-executor",
                    "unknown" if restored or revoked else "awaiting_confirmation",
                )
            ],
            "unresolved native operation changed or replayed",
        )
        if restored and revoked:
            require(
                rows(db, "SELECT target_id,user_id FROM target_grants") == [(local[0], owner)],
                "revoked grant survived",
            )
        entries = set(rows(db, "SELECT kind,object_id FROM revocations"))
        if restored:
            require(("device", devices[0][0]) in entries, "device revocation missing")
        if later:
            require(("user", people[1][1]) in entries, "fallback revocation missing")
        if revoked:
            required = {("user", people[2][1]), ("binding", remote[3]), ("target", remote[0])}
            require(required <= entries, "revocation ledger missing")
            require(restored or entries == required, "unexpected source revocation")
    with closing(sqlite3.connect((directory / PERSONAL).as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        require(
            rows(db, "SELECT * FROM reading")
            == [(local[0], "fixture-account", "fixture-thread", 0, 17, "fixture")],
            "personal snapshot mismatch",
        )
    return tuple(row[1] for row in people), local[0], remote[0], revision, devices[0][0]


def fresh_login(state, identity):
    people, local, remote, revision, old = identity
    repo = StateRepository(state / DB)
    require(repo.identity(OLD) is None and not repo.active_device(people[-1], old), "old login restored")
    device = repo.issue(people[-1], HASH, NEW, time() + 600)
    owner = repo.identity(NEW)
    require(
        device != old
        and owner.device_id == device
        and repo.active_device(people[-1], device)
        and repo.identity(OLD) is None
        and not repo.active_device(people[-1], old),
        "fresh login reused old authority",
    )
    registry = TargetRegistry(repo)
    binding = registry.resolve(owner, local)
    policy = RemoteOnlySSHHosts(
        {(binding.address, binding.port): canonical_host_key(binding.host_public_key)},
        {},
        local_addresses=lambda: frozenset({"127.0.0.1"}),
        local_public_key=lambda: None,
    )
    require(not policy.allows(binding), "loopback trusted on receiving host")
    try:
        registry.resolve(owner, remote)
    except KeyError:
        pass
    else:
        raise ValueError("revoked binding usable")
    vault = CredentialVault(registry, read_vault_key(state))
    require(vault.load_password(owner, local, revision).secret == SECRET, "rotated password unavailable")
    vault.load_for_connection(owner, local, 1, None)
    repo.revoke(people[-1], device)
    require(
        repo.identity(NEW) is None
        and not repo.active_device(people[-1], device)
        and ("device", device) in ledger(state),
        "fresh device revocation failed",
    )
    repo.set_enabled(people[1], False)
    return device
