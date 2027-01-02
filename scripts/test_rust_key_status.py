"""P6-01 F24-056. Compare explicit offline status with the Python CLI."""

import argparse
from contextlib import closing, contextmanager, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from unittest.mock import patch

from codex_rc.server.repository import StateRepository
from codex_rc.server.session_keys import rotate
from codex_rc.server.vault_rotation import key_status_cli, rotate_vault
from test_registry_vault import RegistryVaultTests


def check(ok, message):
    if not ok:
        raise AssertionError(message)


@contextmanager
def isolated():
    parent = Path(os.environ["TMPDIR"]).resolve(strict=True)
    check(not parent.is_relative_to("/tmp"), "use an isolated scratch directory")
    with tempfile.TemporaryDirectory(dir=parent) as name:
        root = Path(name)
        env = {"PATH": os.defpath}
        for var in ("HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "TMPDIR"):
            (root / var).mkdir(mode=0o700)
            env[var] = str(root / var)
        env.update(TMP=env["TMPDIR"], TEMP=env["TMPDIR"], SQLITE_TMPDIR=env["TMPDIR"])
        with patch.dict(os.environ, env, clear=True), patch.object(tempfile, "tempdir", env["TMPDIR"]):
            yield root


def command(binary, *args, ok=True):
    result = subprocess.run(
        [binary, *args], stdin=subprocess.DEVNULL, capture_output=True, umask=0o077, timeout=20
    )
    check((result.returncode == 0) == ok, "unexpected offline command result")
    output = result.stdout + result.stderr
    check(b"private-fixture" not in output and os.fsencode(os.environ["HOME"]) not in output, "private data")
    if not ok:
        check(not result.stdout, "partial result on failure")
        return None
    check(not result.stderr, "unexpected diagnostics")
    return json.loads(result.stdout)


def reference(path):
    with redirect_stdout(StringIO()) as output:
        check(key_status_cli(["--database", str(path)]) == 0, "reference status")
    return json.loads(output.getvalue())


def compare(binary, path):
    expected = reference(path)
    before = path.stat().st_mtime_ns, path.read_bytes(), set(path.parent.iterdir())
    actual = command(binary, "key-status", "--database", path)
    check(actual == expected, "key status differs from Python")
    check(before == (path.stat().st_mtime_ns, path.read_bytes(), set(path.parent.iterdir())), "status wrote")
    return actual


def rotation(binary):
    # The same synthetic registry as the mainline batch/cutover test. No SSH.
    fixture = RegistryVaultTests()
    try:
        fixture.setUp()
        root, repo = fixture.root, fixture.repo
        (root / "session-key").write_bytes(os.urandom(32))
        (root / "session-key").chmod(0o600)
        _, target = fixture.link(fixture.alice)
        vault = fixture.vault()
        vault.generate(fixture.alice, target, 0)
        vault.prepare_rotation(fixture.alice, target, 1)
        with repo.db(write=True) as db:
            prepared = vault.prepare_password(db, fixture.alice, target, "private-fixture")
            vault.commit_password(db, fixture.alice, target, prepared)
        check(compare(binary, repo.path)["remaining"] == 0, "idle vault")
        rotate_vault(repo.path, 1, batch_size=1, one_batch=True)
        check(compare(binary, repo.path)["remaining"] == 2, "first batch")
        with repo.db(write=True) as db:
            db.execute("UPDATE vault_manifest SET decrypt_until=0")
        check(compare(binary, repo.path)["decryptUntil"] == 0, "expired window")
        rotate_vault(repo.path, 1, batch_size=1, one_batch=True, renew=True)
        check(compare(binary, repo.path)["remaining"] == 1, "renewed window")
        rotate_vault(repo.path, 1)
        rotate(repo.path, 1)
        result = compare(binary, repo.path)
        check(result["vaultVersion"] == result["webSessionVersion"] == 2, "completed rotations")
    finally:
        fixture.doCleanups()


def exercise(binary, root):
    command(binary, "key-status", ok=False)
    path = root / "private-fixture.sqlite3"
    args = ("key-status", "--database", path)
    command(binary, *args, ok=False)
    check(not path.exists(), "missing database created")
    for version in (1, 15, 16, 18, 21, 24, 25):
        with closing(sqlite3.connect(path)) as db, db:
            path.chmod(0o600)
            StateRepository.upgrade(db, version, allow_upgrade=True)
        compare(binary, path)
    command(binary, *args, "--data-dir", root, ok=False)
    command(binary, "--check", *args, ok=False)
    path.chmod(0o644)
    command(binary, *args, ok=False)
    path.chmod(0o600)
    alias = path.with_suffix(".alias")
    alias.symlink_to(path)
    command(binary, "key-status", "--database", alias, ok=False)
    alias.unlink()
    original = path.read_bytes()
    for sql in (
        "PRAGMA application_id=0",
        "PRAGMA user_version=26",
        "DELETE FROM vault_manifest",
        "UPDATE vault_manifest SET pending=7,decrypt_until=0",
        "UPDATE vault_manifest SET active='private-fixture'",
        "DROP TABLE candidate_credentials",
        "DROP TABLE web_auth_key",
    ):
        path.write_bytes(original)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(sql)
        command(binary, *args, ok=False)
    rotation(binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    with isolated() as root:
        exercise(parser.parse_args().binary.resolve(strict=True), root)
    print("F24-056 offline status and rotation checks passed")
