"""P6-02 F24-042. Online WAL images, private restore and Python format 1."""

import argparse
from contextlib import closing
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3

from codex_rc.server.backup import verify_backup
from codex_rc.server.repository import SCHEMA_VERSION
from test_rust_admin_cli import INIT, USER, invoke
from test_rust_backup_keys import COMPANION, DB, ENVELOPE, MANIFEST, PERSONAL, RECOVERY, verify
from test_rust_key_status import check, command, isolated

MARKER = "rust-preview-v1"


def fingerprint(path):
    with path.open("rb") as stream:
        digest = sha256()
        while chunk := stream.read(65536):
            digest.update(chunk)
        return digest.hexdigest()


def inventory(directory):
    return {p.name: (fingerprint(p), p.stat().st_mtime_ns) for p in directory.iterdir()}


def archives(state):
    parent = state / "backups"
    return set(parent.iterdir()) if parent.exists() else set()


def backup(binary, state, *, ok=True):
    before = archives(state)
    command(binary, "backup", "--database", state / DB, ok=ok)
    after = archives(state)
    if not ok:
        check(after == before, "failed backup changed archive inventory")
        return None
    check(before < after and len(after - before) == 1, "expected one new archive")
    (archive,) = after - before
    check(archive.name.startswith("central-") and archive.is_dir(), "publication name")
    check({p.name for p in archive.iterdir()} == {DB, MANIFEST, ENVELOPE, COMPANION, PERSONAL}, "files")
    for directory in (archive, archive.parent):
        check(directory.stat().st_mode & 0o777 == 0o700, "directory privacy")
    for path in [*archive.iterdir(), state / RECOVERY]:
        check(path.is_file() and path.stat().st_mode & 0o777 == 0o600, "file privacy")
        check(path.stat().st_nlink == 1 and not path.is_symlink(), "unexpected link")
    manifest = json.loads((archive / MANIFEST).read_bytes())
    files = {name: fingerprint(archive / name) for name in (DB, ENVELOPE)}
    check(manifest == dict(format=1, schema=SCHEMA_VERSION, files=files), "format 1 mismatch")
    companion = json.loads((archive / COMPANION).read_bytes())
    check(companion["manifestSha256"] == fingerprint(archive / MANIFEST), "wrong primary archive")
    check(companion["personalSha256"] == fingerprint(archive / PERSONAL), "wrong personal image")
    check(companion["marker"] == (state / MARKER).read_text(), "wrong Rust profile")
    return archive


def rehearse(binary, archive, key=None, *, ok=True):
    args = ["verify-backup", "--backup-dir", archive]
    if key is not None:
        args += ["--recovery-key", key]
    before = inventory(archive)
    scratch = Path(os.environ["TMPDIR"])
    initial = set(scratch.iterdir())
    report = command(binary, *args, ok=ok)
    if ok:
        check(report["restoreVerified"] is True and report["schema"] == SCHEMA_VERSION, "restore")
        check(
            report["personalSchema"] == json.loads((archive / COMPANION).read_bytes())["personalSchema"],
            "personal version",
        )
    check(inventory(archive) == before, "rehearsal wrote into snapshot")
    check(set(scratch.iterdir()) == initial, "rehearsal leaked private scratch")


def read(path, sql):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        check(db.execute("PRAGMA journal_mode").fetchone() == ("delete",), "WAL-dependent image")
        return db.execute(sql).fetchone()


def online(binary, state):
    invoke(binary, [INIT, "--data-dir", state], prompts=[(USER, "fixture")], policy="random", ok=True)
    check(not (state / RECOVERY).exists(), "implicit recovery key")
    with (
        (state / "rust-server.lock").open("rb") as instance,
        closing(sqlite3.connect(state / DB)) as live,
        closing(sqlite3.connect(state / PERSONAL)) as personal,
    ):
        fcntl.flock(instance, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for db in (live, personal):
            check(db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",), "WAL fixture")
            db.execute("PRAGMA wal_autocheckpoint=0")
        live.executescript(
            "CREATE TABLE sample(data BLOB); INSERT INTO sample VALUES(zeroblob(2097152));"
            "UPDATE users SET username='private-fixture';"
        )
        personal.executescript("INSERT INTO reading VALUES('t','s','th',0,17,NULL);")
        live.execute("UPDATE users SET username='uncommitted'")
        personal.execute("UPDATE reading SET revision=18")
        check(live.in_transaction and personal.in_transaction, "fixture must keep both writers open")
        first = backup(binary, state)
        check(read(first / DB, "SELECT username FROM users") == ("private-fixture",), "central WAL")
        check(read(first / DB, "SELECT length(data) FROM sample") == (2097152,), "incomplete pages")
        check(read(first / PERSONAL, "SELECT revision FROM reading") == (17,), "personal WAL")
        live.commit()
        personal.commit()
        check(live.execute("SELECT username FROM users").fetchone() == ("uncommitted",), "live writer")
        key = state / RECOVERY
        original = key.read_bytes()
        check(len(original) == 32, "recovery key")
        before = inventory(first)
        check(verify_backup(first, key) == SCHEMA_VERSION, "Python restore of Rust archive")
        check(inventory(first) == before, "Python opened a non-standalone archive")
        verify(binary, first, key)
        rehearse(binary, first)
        second = backup(binary, state)
        check(read(second / PERSONAL, "SELECT revision FROM reading") == (18,), "later commit missing")
        check(key.read_bytes() == original, "recovery key replaced")
        check((second / ENVELOPE).read_bytes() != (first / ENVELOPE).read_bytes(), "reused envelope")
        with (state / "rust-backup.lock").open("rb") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            backup(binary, state, ok=False)
        live.executescript("UPDATE vault_manifest SET pending=active+1,decrypt_until=1")
        backup(binary, state, ok=False)
        check(live.execute("SELECT pending FROM vault_manifest").fetchone() == (2,), "changed rotation")
        live.executescript("UPDATE vault_manifest SET pending=NULL,decrypt_until=NULL")
    return first, second


def reject_tampering(binary, root, state, first, second):
    key = state / RECOVERY
    saved = inventory(first)
    for name in (DB, ENVELOPE, MANIFEST, PERSONAL, COMPANION):
        file = first / name
        original = file.read_bytes()
        shutil.copyfile(second / name, file)
        rehearse(binary, first, key, ok=False)
        file.write_bytes(original)
    personal = first / PERSONAL
    companion = first / COMPANION
    original, record = personal.read_bytes(), companion.read_bytes()
    shutil.copyfile(second / PERSONAL, personal)
    companion.write_text(json.dumps(json.loads(record) | {"personalSha256": fingerprint(personal)}))
    rehearse(binary, first, key, ok=False)
    personal.write_bytes(original)
    companion.write_bytes(record)
    personal.chmod(0o640)
    rehearse(binary, first, key, ok=False)
    personal.chmod(0o600)
    extra = first / "unknown"
    extra.write_bytes(b"unrelated")
    rehearse(binary, first, key, ok=False)
    extra.unlink()
    check(all(fingerprint(first / name) == digest for name, (digest, _) in saved.items()), "fixture")
    external = root / "external-key"
    key.rename(external)
    backup(binary, state, ok=False)
    check(not key.exists(), "missing recovery key regenerated")
    rehearse(binary, first, ok=False)
    rehearse(binary, first, external)
    external.chmod(0o644)
    rehearse(binary, first, external, ok=False)
    external.chmod(0o600)
    external.rename(key)
    for name in ("session-key", "vault-key", MARKER, DB, PERSONAL):
        file = state / name
        original = file.read_bytes()
        file.write_bytes(os.urandom(32))
        backup(binary, state, ok=False)
        file.write_bytes(original)
    alias = root / "alias"
    alias.symlink_to(state, target_is_directory=True)
    backup(binary, alias, ok=False)
    command(binary, "backup", "--database", state / PERSONAL, ok=False)
    command(binary, "backup", "--database", state / DB, "--data-dir", state, ok=False)
    state.rename(root / "offline")
    # No active profile or default key location is available to this copy.
    portable = root / "portable"
    shutil.copytree(root / "offline" / "backups" / first.name, portable)
    rehearse(binary, portable, root / "offline" / RECOVERY)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with isolated() as root:
        state = root / "rust"
        first, second = online(binary, state)
        reject_tampering(binary, root, state, first, second)
    print("F24-042 private online snapshot and restoration checks passed")
