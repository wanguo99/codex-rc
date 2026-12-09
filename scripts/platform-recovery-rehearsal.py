"""Transfer synthetic RC snapshots between native CI hosts and verify handover."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import platform
import tempfile
from time import time
from unittest.mock import patch

import asyncssh

from codex_rc import portable
from codex_rc.central.backup import backup_central, inspect_database, stage_restore, verify_backup
from codex_rc.central.config import initialize_private_directory
from codex_rc.central.registry import TargetRegistry
from codex_rc.central.repository import CentralRepository, SCHEMA_VERSION
from codex_rc.central.session_keys import rotate
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.central.trusted_hosts import RemoteOnlySSHHosts, canonical_host_key
from codex_rc.central.vault import CredentialVault, initialize_vault_key, read_vault_key
from codex_rc.central.vault_rotation import rotate_vault
from codex_rc.instance import instance_locks
from codex_rc.platform import host, write_new_private_file
from codex_rc.recovery import inspect_restore, reconcile, require_released

SNAPSHOT_FILES = ("central.sqlite3", "key-envelope", "manifest.json")
HASH = "fixture-hash"
OLD_DIGEST = "fixture-expired-session"
LIVE_DIGEST = "fixture-new-session"


@contextmanager
def refused(error):
    try:
        yield
    except error:
        return
    raise AssertionError("The rejected operation unexpectedly succeeded")


def encode(path):
    return base64.b64encode(path.read_bytes()).decode("ascii")


def decode(value):
    return base64.b64decode(value, validate=True)


def private_copy_snapshot(root, name, value):
    assert set(value) == set(SNAPSHOT_FILES)
    directory = root / name
    host.ensure_private_directory(directory)
    for entry in SNAPSHOT_FILES:
        write_new_private_file(directory / entry, decode(value[entry]))
    return directory


def connect_fixture(repo, admin):
    registry = TargetRegistry(repo)
    owner = repo.identity(OLD_DIGEST)
    key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
    local = ApprovedSSHBinding("127.0.0.1", 22, "fixture", "/fixture/control.sock", key)
    remote = ApprovedSSHBinding("192.0.2.18", 22, "fixture", "/fixture/remote.sock", key)
    local_id = registry.claim(owner, registry.approve(admin, "Fixture loopback", local))
    approval = registry.approve(admin, "Fixture remote", remote)
    revoked = registry.claim(owner, approval)
    vault = CredentialVault(registry, initialize_vault_key(registry, repo.path.parent))
    with repo.db(write=True) as conn:
        saved = vault.prepare_password(conn, owner, local_id, "fixture-ssh-credential")
        vault.commit_password(conn, owner, local_id, saved)
        conn.execute(
            """INSERT INTO central_operations
               (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                created_at,updated_at,account_scope,actor_device,origin_epoch)
               VALUES (?,?,?,'fixture-operation','fixture-thread','message','fingerprint',
                       'awaiting_confirmation',?,?,?,?,?)""",
            (
                local_id,
                owner.workspace_id,
                owner.user_id,
                time(),
                time(),
                "fixture-account",
                owner.device_id,
                "fixture-epoch",
            ),
        )
    return registry, approval, local_id, revoked, saved.revision


def check_restartable_rotation(database):
    active = database.parent / "vault-key"
    if platform.system() == "Windows":
        # A real Windows open handle without delete sharing prevents replacement.
        blocked = host.open_private_read(active)
    else:
        blocked = patch.object(host, "replace_private_file", side_effect=OSError("fixture file held"))
    with blocked, refused(OSError):
        rotate_vault(database, 1)
    with refused(ValueError):
        backup_central(database.parent)
    assert rotate_vault(database, 1) == {"version": 2, "remaining": 0, "complete": True}


def make_source(root):
    source = root / "source"
    initialize_private_directory(source)
    repo = CentralRepository(source / "central.sqlite3")
    with repo.db(write=True) as conn:
        repo.upgrade(conn, SCHEMA_VERSION)
    admin = repo.bootstrap_admin("fixture-admin", HASH)["id"]
    member = repo.create_user("fixture-member", HASH)["id"]
    later_member = repo.create_user("fixture-later-member", HASH)["id"]
    repo.issue(admin, HASH, OLD_DIGEST, time() + 600)
    registry, approval, local, revoked, revision = connect_fixture(repo, admin)
    check_restartable_rotation(repo.path)
    recovery_key = source / "backup-key"
    with instance_locks(repo.path):
        with refused(ValueError):
            rotate(repo.path, 1)
        with refused(ValueError):
            rotate_vault(repo.path, 2)
        with refused(ValueError):
            with instance_locks(repo.path):
                raise AssertionError("Concurrent writer was admitted")
        with repo.db(write=True) as conn:
            conn.execute("UPDATE targets SET label='Uncommitted label' WHERE id=?", (local,))
            # Both online backups may need to publish the first recovery key.
            with ThreadPoolExecutor(max_workers=2) as executor:
                initial, sibling = tuple(executor.map(backup_central, (source, source)))
            assert initial != sibling
        assert verify_backup(initial, recovery_key) == SCHEMA_VERSION
        assert verify_backup(sibling, recovery_key) == SCHEMA_VERSION
        with CentralRepository.inspect(initial / repo.path.name) as conn:
            assert (
                conn.execute("SELECT label FROM targets WHERE id=?", (local,)).fetchone()[0]
                == "Fixture loopback"
            )

    # Mutations between the online snapshot and the final read-only handover.
    registry.revoke(approval)
    repo.set_enabled(member, False)
    final = backup_central(source)
    assert verify_backup(final, recovery_key) == SCHEMA_VERSION
    return {
        "fixture": "codex-rc-maintenance-v1",
        "origin": platform.system(),
        "admin": admin,
        "member": member,
        "laterMember": later_member,
        "loopback": local,
        "revoked": revoked,
        "credentialRevision": revision,
        "recoveryKey": encode(recovery_key),
        "initial": {name: encode(initial / name) for name in SNAPSHOT_FILES},
        "final": {name: encode(final / name) for name in SNAPSHOT_FILES},
    }


def consume_source(root, payload, allow_same_host):
    assert payload["fixture"] == "codex-rc-maintenance-v1"
    assert allow_same_host or payload["origin"] != platform.system()
    initial = private_copy_snapshot(root, "online", payload["initial"])
    final = private_copy_snapshot(root, "final", payload["final"])
    recovery = root / "fixture-recovery"
    write_new_private_file(recovery, decode(payload["recoveryKey"]))
    assert verify_backup(initial, recovery) == verify_backup(final, recovery) == SCHEMA_VERSION
    isolated = root / "isolated"
    stage_restore(initial, isolated, recovery)
    database = isolated / "central.sqlite3"
    assert inspect_restore(isolated)["authorization"] == "isolated"
    with refused(ValueError):
        require_released(database)
    authority = root / "authority"
    host.ensure_private_directory(authority)
    source_db = authority / database.name
    with refused(FileNotFoundError):
        reconcile(isolated, source_db, apply=True)
    write_new_private_file(source_db, (final / database.name).read_bytes())
    write_new_private_file(authority / "session-key", (isolated / "session-key").read_bytes())
    assert inspect_database(source_db) == (SCHEMA_VERSION, True)
    with instance_locks(source_db):
        preview = reconcile(isolated, source_db)
        assert preview["authorization"] == "isolated" and preview["conflicts"] == []
        assert preview["changes"]["disabledUsers"] == 1
        assert preview["changes"]["revokedBindings"] == 1
        with refused(ValueError):
            reconcile(isolated, source_db, apply=True)

    # A real terminal resolution after the original snapshot causes a conflict.
    source = CentralRepository(source_db)
    with source.db(write=True) as conn:
        conn.execute("UPDATE central_operations SET state='confirmed'")
    report = reconcile(isolated, source_db, apply=True)
    assert report["authorization"] == "isolated" and report["conflicts"] == ["central_operations"]
    with source.db(write=True) as conn:
        conn.execute("UPDATE central_operations SET state='unknown'")
    report = reconcile(isolated, source_db, apply=True)
    assert report["authorization"] == "released" and report["conflicts"] == []

    with instance_locks(database):
        require_released(database)
        dest = CentralRepository(database)
        assert dest.identity(OLD_DIGEST) is None
        dest.issue(payload["admin"], HASH, LIVE_DIGEST, time() + 600)
        user = dest.identity(LIVE_DIGEST)
        registry = TargetRegistry(dest)
        binding = registry.resolve(user, payload["loopback"])
        remote_only = RemoteOnlySSHHosts(
            {(binding.address, binding.port): canonical_host_key(binding.host_public_key)},
            {},
            local_addresses=lambda: frozenset({"127.0.0.1"}),
            local_public_key=lambda: None,
        )
        assert not remote_only.allows(binding)
        assert vault_matches(registry, user, payload)
        with dest.db() as conn:
            assert (
                conn.execute("SELECT enabled FROM users WHERE id=?", (payload["member"],)).fetchone()[0] == 0
            )
            assert (
                conn.execute("SELECT status FROM targets WHERE id=?", (payload["revoked"],)).fetchone()[0]
                == "disabled"
            )
            assert conn.execute("SELECT state FROM central_operations").fetchone()[0] == "unknown"
        with refused(ValueError):
            reconcile(isolated, source_db, apply=True)

    fallback = root / "fallback"
    stage_restore(initial, fallback, recovery)
    dest.set_enabled(payload["laterMember"], False)
    assert reconcile(fallback, database, apply=True)["authorization"] == "released"
    with CentralRepository.inspect(fallback / database.name) as conn:
        assert conn.execute("SELECT state FROM central_operations").fetchone()[0] == "unknown"
        assert (
            conn.execute("SELECT enabled FROM users WHERE id=?", (payload["laterMember"],)).fetchone()[0] == 0
        )
        assert (
            conn.execute("SELECT status FROM targets WHERE id=?", (payload["revoked"],)).fetchone()[0]
            == "disabled"
        )

    tampered = private_copy_snapshot(root, "tampered", payload["initial"])
    manifest = tampered / "manifest.json"
    document = json.loads(manifest.read_text(encoding="utf-8"))
    document["files"]["central.sqlite3"] = "0" * 64
    manifest.write_text(json.dumps(document), encoding="utf-8")
    with refused(ValueError):
        stage_restore(tampered, root / "tampered-destination", recovery)
    assert not (root / "tampered-destination").exists()
    with refused(FileExistsError):
        stage_restore(initial, isolated, recovery)
    with redirect_stdout(io.StringIO()) as output:
        assert portable.main(["reconcile-restore", "--inspect", "--restore-dir", str(isolated)]) == 0
    assert json.loads(output.getvalue())["authorization"] == "released"
    print(
        json.dumps(
            {
                "source": payload["origin"],
                "destination": platform.system(),
                "schema": SCHEMA_VERSION,
                "verifiedSnapshot": hashlib.sha256((final / database.name).read_bytes()).hexdigest(),
                "checks": [
                    "online-committed-snapshot",
                    "file-in-use-rotation-retry",
                    "offline-handover",
                    "source-required",
                    "active-writer-excluded",
                    "old-device-revoked",
                    "target-revoked",
                    "native-operation-not-replayed",
                    "loopback-rechecked",
                    "fallback-reconciled",
                ],
            },
            sort_keys=True,
        )
    )


def vault_matches(registry, user, payload):
    vault = CredentialVault(registry, read_vault_key(registry.repo.path.parent))
    secret = vault.load_password(user, payload["loopback"], payload["credentialRevision"])
    return secret.secret == "fixture-ssh-credential"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("source", "destination"))
    parser.add_argument("packet", nargs="?", type=Path)
    parser.add_argument("--allow-same-host", action="store_true", help="Run a local rehearsal")
    args = parser.parse_args()
    base = None
    if platform.system() == "Windows":
        base = host.default_state_directory().parent.parent / "codex-rc-tests"
        host.ensure_private_directory(base, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="codex-rc-recovery-", dir=base) as temporary:
        root = Path(temporary) / "state"
        host.ensure_private_directory(root)
        if args.action == "source":
            print(json.dumps(make_source(root), separators=(",", ":")))
        else:
            consume_source(root, json.loads(args.packet.read_text(encoding="utf-8")), args.allow_same_host)


if __name__ == "__main__":
    main()
