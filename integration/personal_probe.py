"""Use only the offline fixture and private namespace supplied by personal_lab.py."""

from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import time

from codex_rc.server import appearance, plan_history, thread_store, question_dismissals
from codex_rc.server.repository import StateRepository
from test_rust_import_personal import populate, rows, THREAD, verify
from test_rust_key_status import isolated
from test_rust_python_import import DB, PERSONAL, ZERO, inspect_restore, reconcile_cli, run_import, untouched

PROGRAM = Path("/rc/service")


def snapshot(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        return rows(db)


def verify_user(dest, data, expected, scope_revision):
    # Also read through Python's stored representation, including after rollback.
    assert snapshot(dest / PERSONAL) == expected
    with closing(sqlite3.connect((dest / PERSONAL).as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        for owner, view in data.views:
            assert appearance.read_appearance(db, dest / DB, owner) == view
    with StateRepository.inspect(dest / DB) as db:
        owner = data.views[0][0]
        saved = data.service.stored(db, owner, data.scope.target, data.scope.account)
        assert saved == (scope_revision, data.prefs)
        sessions = db.execute("SELECT count(*) FROM web_sessions").fetchone()[0]
    assert plan_history._load(dest / DB, data.cipher, data.scope, THREAD) == (data.plan, 1700000000000)
    assert thread_store._load_terminals(dest / DB, data.scope, [THREAD]) == {THREAD: [data.terminal]}
    assert question_dismissals._load(dest / DB, data.scope, THREAD) == [data.marker]
    return sessions


def complete(root, source, dest, data):
    originals = snapshot(source / PERSONAL)
    backup = Path(shutil.copytree(source, root / "copy"))
    with untouched(source), untouched(backup):
        info = run_import(PROGRAM, source, dest)
        assert info["sourceSchema"] == info["schema"] == 25 and info["personalCopied"]
        assert info["authorization"] == "isolated" and info["changes"] == ZERO
        assert not info["conflicts"] and inspect_restore(dest) == {"authorization": "isolated"}
        verify(dest, data, originals, revision=6)
        assert reconcile_cli(PROGRAM, source, dest) == dict(
            authorization="isolated", changes=ZERO, conflicts=[]
        )
        assert reconcile_cli(PROGRAM, source, dest, apply=True) == dict(
            authorization="released", changes=ZERO, conflicts=[]
        )
        assert inspect_restore(dest) == dict(authorization="released")
        imported = verify_user(dest, data, originals, 6)
        restored = Path(shutil.copytree(backup, root / "old"))
        original = verify_user(restored, data, originals, 6)
        assert (imported, original) == (0, 2)
    return dict(rows={k: len(v) for k, v in originals.items()}, sessions=[original, imported], revision=6)


def interrupt(source, dest):
    before = set(source.parent.iterdir())
    with untouched(source):
        with subprocess.Popen(
            [PROGRAM, "import-python", "--data-dir", source, "--restore-dir", dest],
            cwd=source.parent,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as proc:
            try:
                limit = time.monotonic() + 10
                scratch = set()
                while proc.poll() is None and time.monotonic() < limit:
                    scratch = set(source.parent.iterdir()) - before - {dest}
                    if scratch:
                        proc.kill()
                        break
                assert proc.wait(timeout=5) == -signal.SIGKILL and scratch and not dest.exists()
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        extra = set(source.parent.iterdir()) - before
        assert all(p.is_dir() and p.stat().st_mode & 0o077 == 0 for p in extra)
        # An unclean exit may leave a private staging directory. Never open it as the result.
        report = run_import(PROGRAM, source, dest)
        assert report["authorization"] == "isolated" and inspect_restore(dest) == dict(
            authorization="isolated"
        )
    return dict(stagingLeft=len(extra), freshDestinationIsolated=True)


def scenario(name):
    with isolated() as root:
        source, dest = root / "original", root / "candidate"
        data = populate(source)
        if name == "copy":
            return complete(root, source, dest, data)
        if name == "interrupt":
            return interrupt(source, dest)
        if name == "missing":
            (source / DB).unlink()
        elif name == "corrupt":
            (source / PERSONAL).write_bytes(b"broken")
        elif name == "future":
            with closing(sqlite3.connect(source / DB)) as db:
                db.execute("PRAGMA user_version=99")
                db.commit()
        elif name == "occupied":
            dest.mkdir(mode=0o700)
            (dest / "keep").write_bytes(b"existing")
        elif name == "readonly":
            root.chmod(0o500)
        else:
            raise ValueError("Unknown case")
        try:
            run_import(PROGRAM, source, dest, reject=True)
        finally:
            if name == "readonly":
                root.chmod(0o700)
        return {"refused": True}


if __name__ == "__main__":
    os.umask(0o077)
    assert __debug__ and os.geteuid() and Path.cwd() == Path("/lab") and os.environ["TMPDIR"] == "/r"
    print(json.dumps(scenario(sys.argv[1]), sort_keys=True))
