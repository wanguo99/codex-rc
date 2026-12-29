"""F24-055. Race offline reconcile-restore CLIs on stopped, synthetic copies only."""

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
from select import select
import shutil
import socket
import subprocess
from time import monotonic, sleep, time

from codex_rc.recovery import inspect_restore, reconcile
from codex_rc.server.repository import StateRepository
from test_rust_restore_reconciliation import DB, call, check, inventory, isolated, pair

CONTENDERS = 4
RACES = ("race", "target-only-race")
CONFLICTS = {
    "credentials": ["account_credentials_or_role"],
    "history": ["connection_attempts"],
    "conflict": ["account_credentials_or_role", "connection_attempts"],
}
ZERO = dict(disabledUsers=0, departedUsers=0, disabledTargets=0, revokedBindings=0, removedGrants=0)
CLEAN = dict(authorization="isolated", conflicts=[], changes=ZERO)


def files(directory):
    # Include keys, personal state, installation markers and the original backup.
    return {p.relative_to(directory): inventory(p) for p in [directory, *directory.rglob("*")] if p.is_dir()}


def rows(db):
    result = {}
    for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table'"):
        check(name.isidentifier(), "unexpected fixture table")
        result[name] = [tuple(row) for row in db.execute(f'SELECT * FROM "{name}" ORDER BY rowid')]
    return result


def snapshot(target):
    with StateRepository.inspect(target / DB) as db:
        check(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "damaged recovery")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "broken recovery references")
        return rows(db)


def generation(path):
    # In DELETE journal mode the SQLite header's change counter advances at commit.
    with path.open("rb") as stream:
        header = stream.read(28)
    check(
        header.startswith(b"SQLite format 3\0") and header[18:20] == b"\x01\x01", "expected rollback journal"
    )
    return int.from_bytes(header[24:28], "big")


def watermarks(source, target):
    latest = {}
    for directory in (source, target):
        with StateRepository.inspect(directory / DB) as db:
            for kind, key, stamp in db.execute("SELECT kind, object_id, revoked FROM revocations"):
                latest[kind, key] = max(stamp, latest.get((kind, key), stamp))
    return latest


def check_release(target, reference, user, departed, existing, started):
    expected, actual = snapshot(reference), snapshot(target)
    # The two transactions independently execute unixepoch() triggers. Match
    # ledger entries by identity, with exact values for copied watermarks.
    earlier, later = [
        {(kind, key): stamp for kind, key, stamp in state.pop("revocations")} for state in (expected, actual)
    ]
    check(actual == expected, "released rows differ from Python reconciliation")
    check(existing.keys() <= earlier.keys() == later.keys(), "incomplete revocation ledger")
    for key, stamp in earlier.items():
        if key in existing:
            check(stamp >= existing[key], "reference watermark moved backwards")
            check(later[key] == existing[key], "release overwrote an existing maximum watermark")
        if key[0] in ("user", "binding", "target"):
            # Rust can retain the authority's timestamp where the Python
            # transaction fires a new local trigger during user disablement.
            check(
                later[key] == existing.get(key) or started <= later[key] <= int(time()),
                "unexpected revocation timestamp",
            )
        else:
            check(stamp == later[key] == existing[key], "copied revocation changed")
    check(existing["user", user] == later["user", user] == 100.125, "wrong authority watermark")
    check(earlier["user", user] > 100.125, "reference did not exercise the local disable trigger")
    check(later["device", "first"] == 150.25 and later["device", "second"] == 200.5, "lost maximum watermark")
    check(inspect_restore(target) == {"authorization": "released"}, "checkpoint not released")
    with StateRepository.inspect(target / DB) as db:
        member = db.execute("SELECT enabled,password_hash FROM users WHERE id=?", (user,)).fetchone()
        check(tuple(member) == (0, "!restore-closed"), "disabled member restored")
        if departed:
            row = db.execute("SELECT enabled,departed_at FROM users WHERE id=?", (departed,)).fetchone()
            check(tuple(row) == (0, 700.375), "lost departure")
        check(
            db.execute("SELECT status FROM targets WHERE config_revision=17").fetchone()[0] == "disabled",
            "withdrawn target still active",
        )
        check(
            db.execute("SELECT enabled FROM approved_bindings WHERE id='binding'").fetchone()[0] == 0,
            "withdrawn binding still active",
        )
        check(
            not db.execute("SELECT 1 FROM target_grants WHERE user_id=?", (user,)).fetchone(), "stale grant"
        )
        for table in (
            "socket_claims",
            "target_passwords",
            "target_credentials",
            "environment_requests",
            "web_sessions",
        ):
            check(not actual[table], "residual access after release")


def stop(child):
    if child.poll() is None:
        child.kill()
    child.wait()


def unique(pairs):
    value = dict(pairs)
    check(len(value) == len(pairs), "duplicate field in release receipt")
    return value


def race(binary, source, target, expected, *, target_only):
    path = target / DB
    journal = target / (DB + "-journal")
    # With distinct, byte-identical authorities, the destination is the only
    # shared lock. A source-side lock alone cannot serialize these calls.
    sources = [source] * CONTENDERS
    if target_only:
        for index in range(1, CONTENDERS):
            sources[index] = shutil.copytree(source, source.parent / f"authority-{index}")
    originals = {p: files(p) for p in set(sources)}
    children = []
    winners = 0
    with ExitStack() as cleanup:
        # A shared SQLite read transaction permits the writer's journal but
        # prevents COMMIT until all contenders have been started.
        with StateRepository.inspect(path) as reader:
            check(reader.execute("PRAGMA journal_mode").fetchone()[0] == "delete", "unexpected journal mode")
            before = rows(reader)
            check(before["restore_checkpoint"][0][2] == "isolated" and not journal.exists(), "not isolated")
            for current in sources:
                args = [
                    binary,
                    "reconcile-restore",
                    "--data-dir",
                    current,
                    "--restore-dir",
                    target,
                    "--apply",
                ]
                child = cleanup.enter_context(
                    subprocess.Popen(
                        args,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        umask=0o077,
                    )
                )
                cleanup.callback(stop, child)
                children.append(child)
            deadline = monotonic() + 6
            while True:
                codes = [child.poll() for child in children]
                check(None in codes and 0 not in codes, "premature release or no writer")
                if journal.exists() and journal.stat().st_size and 1 in codes:
                    break
                check(monotonic() < deadline, "no concurrent writer and refusal observed")
                sleep(0.002)
            ready, _, _ = select([child.stdout for child in children], [], [], 0)
            check(not any(pipe.peek(1) for pipe in ready), "receipt visible before commit")
            check(rows(reader) == before, "partial authorization visible before commit")
        deadline = monotonic() + 30
        for child in children:
            try:
                output, error = child.communicate(timeout=max(0.1, deadline - monotonic()))
            except subprocess.TimeoutExpired:
                raise AssertionError("concurrent apply did not terminate") from None
            for secret in (b"private-fixture", b"synthetic-hash", os.fsencode(target.parent)):
                check(secret not in output + error, "private recovery data disclosed")
            if child.returncode == 0:
                winners += 1
                check(not error and len(output.splitlines()) == 1, "ambiguous success receipt")
                report = json.loads(output, object_pairs_hook=unique)
                check(
                    report == expected and all(type(n) is int for n in report["changes"].values()),
                    "winner used stale authorization",
                )
            else:
                check(
                    child.returncode == 1 and not output and error.strip(),
                    "loser returned a receipt or crashed",
                )
    check(winners == 1, "expected exactly one successful apply")
    check(not journal.exists(), "unfinished release journal")
    check(
        all(files(p) == recorded for p, recorded in originals.items()), "concurrent apply changed authority"
    )


def exercise(binary, root, case, native):
    source, target, repo, user, departed = pair(
        binary,
        root,
        case,
        25 if native else 24,
        native=native,
        upgrade=not native,
    )
    before, staged = files(source), files(target)
    check(call(binary, source, target) == CLEAN, "initial preview not clean")
    check((files(source), files(target)) == (before, staged), "preview wrote state")
    check(inspect_restore(target) == {"authorization": "isolated"}, "preview released recovery")

    # Commit new authority state after the only preview of the tested pair.
    repo.set_enabled(user, False)
    with repo.db(write=True) as db:
        db.execute("UPDATE revocations SET revoked=100.125 WHERE kind='user' AND object_id=?", (user,))
        db.execute("UPDATE revocations SET revoked=150.25 WHERE object_id IN ('first','second')")
        db.execute("UPDATE environment_requests SET label='changed' WHERE id='edited'")
        if case in RACES:
            db.execute("UPDATE users SET enabled=0,departed_at=700.375 WHERE id=?", (departed,))
            db.execute("INSERT INTO revocations VALUES('departure',?,700.375)", (departed,))
        if case in ("credentials", "conflict"):
            db.execute("UPDATE users SET password_hash='changed' WHERE platform_role='admin'")
        if case in ("history", "conflict"):
            db.execute("""INSERT INTO connection_attempts SELECT target_id,'stop',1,NULL,'manual_disconnect'
                           FROM approved_bindings""")

    authority = files(source)
    # Only the two separate copies are passed to the Python apply oracle.
    current = shutil.copytree(source, root / "reference-current")
    reference = shutil.copytree(target, root / "reference-recovery")
    expected = reconcile(reference, current / DB, apply=True)
    conflicts = CONFLICTS.get(case, [])
    changes = dict.fromkeys(ZERO, 1) | {"departedUsers": int(case in RACES)}
    check(
        expected
        == dict(authorization="isolated" if conflicts else "released", conflicts=conflicts, changes=changes),
        "invalid Python reference",
    )

    existing = watermarks(source, target)
    counter = generation(target / DB)
    started = int(time())
    if case in RACES:
        race(binary, source, target, expected, target_only=case == "target-only-race")
    else:
        check(
            call(binary, source, target, apply=True) == expected, "apply did not check the latest authority"
        )
    check(files(source) == authority, "apply wrote to the authority")
    if conflicts:
        check(inspect_restore(target) == {"authorization": "isolated"}, "conflict released recovery")
        check(files(target) == staged, "conflict partially applied revocations")
        check(snapshot(target) == snapshot(reference), "conflict rollback differs from Python")
    else:
        check(generation(target / DB) == (counter + 1) % (1 << 32), "release was not one SQLite commit")
        final = files(target)
        final[Path(".")].pop(DB)
        staged[Path(".")].pop(DB)
        check(final == staged, "release changed files outside the central database")
        check_release(target, reference, user, departed if case in RACES else None, existing, started)
        check(reconcile(target, source / DB) == CLEAN | {"authorization": "released"}, "residual differences")
        released = files(target)
        call(binary, source, target, apply=True, error=True)
        check(files(target) == released, "repeated apply changed the released copy")
    check(files(source) == authority, "authority changed after verification")


def run(binary):
    for native in (False, True):
        for case in (*RACES, "disabled", *CONFLICTS):
            with isolated() as root:
                exercise(binary, root, case, native)
            print("PASS F24-055", "Rust 25" if native else "Python 24 upgraded to 25", case, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    os.umask(0o077)
    check(
        os.getuid() == os.geteuid() != 0 and {name for _, name in socket.if_nameindex()} == {"lo"},
        "use an isolated non-root network namespace",
    )
    run(binary)
