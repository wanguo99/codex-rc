"""Check both maintenance entry points on synthetic legacy databases only."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from codex_rc.recovery import inspect_restore, require_released
from codex_rc.server.backup import inspect_database, verify_backup
from codex_rc.server.config import initialize_private_directory
from codex_rc.server.personal import personal_db
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.vault import initialize_vault_key


def observe(root, version, personal):
    source, dest = root / "old", root / "candidate"
    initialize_private_directory(source)
    path = source / "central.sqlite3"
    repo = StateRepository(path)
    admin = repo.bootstrap_admin("fixture-admin", "synthetic-hash")
    initialize_vault_key(TargetRegistry(repo), source)
    with repo.db(write=True) as db:
        repo.upgrade(db, version, allow_upgrade=True)
    repo.add_placeholder(admin["id"], "Fixture", "ssh")
    before = path.read_bytes()
    personal_name = path.name + ".personal.sqlite3"
    module = "codex_rc.portable" if personal else "codex_rc.cli"

    def prepare():
        return subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                module,
                "prepare-upgrade",
                "--data-dir",
                source,
                "--restore-dir",
                dest,
            ],
            capture_output=True,
            timeout=60,
            env={**os.environ, "HOME": str(root)},
        )

    if personal:
        with personal_db(path) as prefs:
            prefs.execute("PRAGMA journal_mode=WAL")
            prefs.execute("INSERT INTO appearance VALUES ('fixture','example','{}')")
            prefs.commit()
            assert (source / (personal_name + "-wal")).stat().st_size
            result = prepare()
    else:
        result = prepare()
    assert path.read_bytes() == before
    assert inspect_database(path)[0] == version
    facts = {"source": version, "personal": personal, "exit": result.returncode}
    if version not in range(21, 25):
        assert result.returncode == 1 and not dest.exists() and not result.stdout
        assert b"21" in result.stderr and b"24" in result.stderr
        return facts
    assert result.returncode == 0, (version, module, result.returncode)
    report = json.loads(result.stdout)
    assert report["sourceSchema"] == version and report["schema"] == SCHEMA_VERSION
    assert verify_backup(source / "backups" / report["backup"], source / "backup-key") == version
    assert report["authorization"] == inspect_restore(dest)["authorization"] == "isolated"
    assert not report["conflicts"] and not any(report["changes"].values())
    staged = dest / path.name
    assert inspect_database(staged) == (SCHEMA_VERSION, True)
    try:
        require_released(staged)
    except ValueError as exc:
        assert "isolated" in str(exc)
    else:
        raise AssertionError("Unexpected authorization")
    assert (dest / personal_name).exists() == report["personalCopied"] == personal
    if personal:
        with closing(sqlite3.connect((dest / personal_name).as_uri() + "?mode=ro", uri=True)) as db:
            assert db.execute("SELECT * FROM appearance").fetchall() == [("fixture", "example", "{}")]
    stage_before = staged.read_bytes()
    assert prepare().returncode == 1
    assert path.read_bytes() == before and staged.read_bytes() == stage_before
    return facts | dict(schema=SCHEMA_VERSION, backupVerified=True, isolated=True, overwriteRefused=True)


if __name__ == "__main__":
    for version in range(20, 26):
        for has_personal in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                print(json.dumps(observe(Path(tmp), version, has_personal), sort_keys=True), flush=True)
