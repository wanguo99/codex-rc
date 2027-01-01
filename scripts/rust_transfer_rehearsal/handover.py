"""Exercise release and rollback exclusively on disposable Rust images."""

from contextlib import closing
import sqlite3

from codex_rc.platform import host, write_new_private_file
from codex_rc.recovery import require_released
from codex_rc.server.repository import StateRepository

from .fixture import NEW, OLD, check_chronology, check_image, fresh_login, ledger
from .native import DB, FILES, KEY, MARKER, PERSONAL, fingerprint, read, require, writer


def changes(count):
    return dict(disabledUsers=count, departedUsers=0, disabledTargets=1, revokedBindings=1, removedGrants=1)


def assert_isolated(cli, staged):
    cli.inspect(staged, "isolated")
    try:
        require_released(staged / DB)
    except ValueError:
        return
    raise ValueError("staged copy admitted")


def materialize_authority(root, final, final_stage, staged):
    # The final backup is the stopped source. Use its exact, verified DB bytes,
    # never a staged DB with its quarantine checkpoint removed or modified.
    authority = root / "authority"
    host.ensure_private_directory(authority)
    for name in (MARKER, "session-key", "vault-key", KEY):
        data = read(final_stage / name, 128)
        require(data == read(staged / name, 128), "snapshot installation mismatch")
        write_new_private_file(authority / name, data)
    for name in (DB, PERSONAL):
        write_new_private_file(authority / name, read(final / name, 8 << 20))
    return authority


def negative_controls(cli, root, authority, staged):
    initial = fingerprint(staged / DB)
    cli.reconcile(root / "no-authority", staged, apply=True, reject=True)
    for active in (authority, staged):
        with writer(active):
            cli.reconcile(authority, staged, apply=True, reject=True)
    require(fingerprint(staged / DB) == initial, "rejected reconciliation wrote staged state")
    assert_isolated(cli, staged)

    conflict = root / "conflicting-authority"
    host.ensure_private_directory(conflict)
    for name in (DB, PERSONAL, MARKER, KEY, "session-key", "vault-key"):
        write_new_private_file(conflict / name, read(authority / name, 8 << 20))
    with closing(sqlite3.connect(conflict / DB)) as db, db:
        db.execute("UPDATE central_operations SET state='confirmed'")
    report = cli.reconcile(conflict, staged, apply=True, conflict=True)
    require(
        report == dict(authorization="isolated", conflicts=["central_operations"], changes=changes(1)),
        "resolved operation did not block release",
    )
    assert_isolated(cli, staged)
    check_image(staged, restored=True)


def release(cli, authority, staged, identity, *, fallback=False):
    revoked, isolated = ledger(authority), ledger(staged)
    before = fingerprint(staged / DB)
    source = fingerprint(authority / DB)
    counts = changes(2 if fallback else 1)
    preview = cli.reconcile(authority, staged)
    require(
        preview == dict(authorization="isolated", conflicts=[], changes=counts)
        and before == fingerprint(staged / DB)
        and ledger(staged) == isolated
        and ledger(authority) == revoked,
        "incorrect or mutating authorization preview",
    )
    assert_isolated(cli, staged)
    result = cli.reconcile(authority, staged, apply=True)
    require(
        result == dict(authorization="released", conflicts=[], changes=counts)
        and source == fingerprint(authority / DB),
        "failed to apply the exact preview",
    )
    cli.inspect(staged, "released")
    require_released(staged / DB)
    merged = ledger(staged)
    for key in revoked.keys() | isolated.keys():
        # Applying a disable can itself create a newer ledger entry. Device
        # revocations are already complete before reconciliation starts.
        latest = max(revoked.get(key, 0), isolated.get(key, 0))
        require(
            merged.get(key, 0) >= latest and (key[0] != "device" or merged[key] == latest),
            "revocation timestamp regressed",
        )
    require(
        check_image(staged, revoked=True, restored=True, later=fallback) == identity,
        "identity changed during release",
    )


def exercise(cli, root, initial, final, key, times):
    personal = cli.verify(initial, key)
    require(personal == cli.verify(final, key), "personal schema mismatch")
    identity = check_image(initial)
    require(identity == check_image(final, revoked=True), "unrelated final snapshot")
    check_chronology(initial, final, times)
    staged, final_stage, fallback = root / "staged", root / "final-stage", root / "fallback"
    cli.restore(initial, key, staged)
    cli.restore(final, key, final_stage)
    assert_isolated(cli, staged)
    require(check_image(staged, restored=True) == identity, "incomplete initial restore")
    authority = materialize_authority(root, final, final_stage, staged)
    negative_controls(cli, root, authority, staged)
    release(cli, authority, staged, identity)
    with writer(staged):
        revoked_device = fresh_login(staged, identity)
        cli.reconcile(authority, staged, apply=True, reject=True)
    cli.restore(initial, key, fallback)
    release(cli, staged, fallback, identity, fallback=True)
    with writer(fallback):
        repo = StateRepository(fallback / DB)
        require(
            repo.identity(OLD) is None
            and repo.identity(NEW) is None
            and not repo.active_device(identity[0][-1], identity[-1])
            and not repo.active_device(identity[0][-1], revoked_device)
            and ("device", revoked_device) in ledger(fallback),
            "fallback restored a revoked browser",
        )

    tampered = root / "tampered"
    host.ensure_private_directory(tampered)
    for name in FILES:
        value = read(initial / name, 8 << 20)
        if name == PERSONAL:
            value = value[:-1] + bytes([value[-1] ^ 1])
        write_new_private_file(tampered / name, value)
    denied = root / "never-published"
    cli.restore(tampered, key, denied, reject=True)
    require(not denied.exists(), "tampered personal copy published")
    before = fingerprint(staged / DB)
    cli.restore(initial, key, staged, reject=True)
    require(fingerprint(staged / DB) == before, "existing recovery overwritten")
    return personal
