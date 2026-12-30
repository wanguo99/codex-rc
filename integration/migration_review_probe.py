"""Offline 007 synthetic copies only. No socket, release of a checkpoint or service startup."""

import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
from time import monotonic

PROGRAM = Path("/rc/service")
CASES = ("check21", "check22", "check23", "missing", "readonly", "interrupted")


def rejected(*args):
    result = subprocess.run(
        [PROGRAM, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=30, umask=0o077
    )
    assert result.returncode == 1 and not result.stdout and result.stderr
    return result.returncode


def restore(source, archive, target, data):
    """Recover the verified central image. This format does not contain the personal store."""
    from codex_rc.server.backup import verify_backup
    from test_rust_python_import import DB, PERSONAL, RECOVERY, ledger, recovered, untouched
    from test_rust_stage_restore import check_target, stage

    with untouched(source):
        assert verify_backup(archive, source / RECOVERY) == 24
        assert ledger(archive / DB) == ledger(source / DB)
        report = stage(PROGRAM, archive, target, "--upgrade", "--recovery-key", source / RECOVERY)
        assert report == dict(
            format=1,
            restoreVerified=True,
            sourceSchema=24,
            schema=25,
            dryRun=False,
            personalCopied=False,
            authorization="isolated",
        )
        check_target(PROGRAM, target, 25)
        recovered(source, target, data)
        assert not (target / PERSONAL).exists()
    return dict(
        backupSchema=report["sourceSchema"],
        restoredSchema=report["schema"],
        restoredAuthorization=report["authorization"],
        restoredPersonal=report["personalCopied"],
        restoredReceipts=len(ledger(target / DB)[0]),
    )


def missing_material(root, source, data):
    from codex_rc.server.backup import backup_state
    from test_rust_python_import import DB, MANIFEST, ENVELOPE, RECOVERY, untouched

    original = backup_state(source)
    bundle = root / "copies"
    bundle.mkdir(mode=0o700)
    target = root / "candidate"
    refusals = {}
    with untouched(source):
        for name, member in (
            ("directory", None),
            ("database", DB),
            ("manifest", MANIFEST),
            ("envelope", ENVELOPE),
        ):
            copy = bundle / name
            if member:
                shutil.copytree(original, copy)
                (copy / member).unlink()
            with untouched(root):
                refusals[name] = rejected(
                    "stage-restore",
                    "--backup-dir",
                    copy,
                    "--recovery-key",
                    source / RECOVERY,
                    "--restore-dir",
                    target,
                    "--upgrade",
                )
                assert not os.path.lexists(target)
        # Only the complete, independently retained bundle may publish to this same name.
        valid = shutil.copytree(original, bundle / "complete")
        with untouched(bundle):
            outcome = restore(source, valid, target, data)
    return dict(outcome, refusals=refusals, publishedOnFailure=False)


def stop_in_stage(args, parent, target):
    """Stop this one synthetic child only once a post-backup stage actually exists."""
    with subprocess.Popen(
        [PROGRAM, *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        umask=0o077,
    ) as child:
        try:
            deadline = monotonic() + 10
            observed = []
            while child.poll() is None and monotonic() < deadline:
                observed = list(parent.glob(".rc-upgrade-*"))
                if observed:
                    child.kill()
                    break
            output, _ = child.communicate(timeout=5)
            assert child.returncode == -signal.SIGKILL and not output
            assert len(observed) == 1 and not os.path.lexists(target)
            assert list(parent.iterdir()) == observed
            assert observed[0].is_dir() and observed[0].stat().st_mode & 0o777 == 0o700
            return child.returncode
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


def prepare_failure(root, source, data, name):
    from codex_rc.server.backup import verify_backup
    from offline_checks import personal
    from test_rust_prepare_upgrade import prepare
    from test_rust_python_import import (
        DB,
        PERSONAL,
        RECOVERY,
        ZERO,
        inspect_restore,
        inventory,
        recovered,
        untouched,
    )

    before = inventory(source)
    parent = root / "destination"
    parent.mkdir(mode=0o700)
    target = parent / "candidate"
    args = ("prepare-upgrade", "--data-dir", source, "--restore-dir", target)
    if name == "readonly":
        parent.chmod(0o500)
        try:
            code = rejected(*args)
            assert not list(parent.iterdir())
        finally:
            parent.chmod(0o700)
    else:
        code = stop_in_stage(args, parent, target)
    assert not os.path.lexists(target)
    residue = {p: inventory(p) for p in parent.iterdir()}
    archives = source / "backups"
    (first,) = archives.iterdir()
    assert {p.name for p in source.iterdir()} == {p.name for p in before if p.name} | {RECOVERY, "backups"}
    state = inventory(source)
    assert all(state[p] == v for p, v in before.items() if p.name)
    outcome = restore(source, first, root / "recovered", data)
    # A fresh preparation of the same offline input is independent of the prior snapshot.
    with untouched(first):
        retry = prepare(PROGRAM, source, target)
        second = archives / retry["backup"]
        assert first != second and set(archives.iterdir()) == {first, second}
        assert verify_backup(second, source / RECOVERY) == 24
        assert retry == dict(
            schema=25,
            sourceSchema=24,
            backup=second.name,
            personalCopied=True,
            authorization="isolated",
            conflicts=[],
            changes=ZERO,
        )
        assert inspect_restore(target) == {"authorization": "isolated"}
        assert personal(target / PERSONAL) == personal(source / PERSONAL) and personal(target / PERSONAL)
        recovered(source, target, data)
    assert set(parent.iterdir()) == set(residue) | {target}
    assert all(inventory(p) == v for p, v in residue.items())
    after = inventory(source)
    assert all(after[p] == v for p, v in before.items() if p.name)
    assert after[Path(RECOVERY)] == state[Path(RECOVERY)] and (target / DB).exists()
    return dict(
        outcome,
        failedExit=code,
        publishedOnFailure=False,
        privateStagesLeft=len(residue),
        originalFilesUnchanged=True,
        verifiedBackups=2,
        retryAuthorization=retry["authorization"],
        retrySchema=retry["schema"],
        retryPersonal=retry["personalCopied"],
    )


def probe(name):
    if not (
        __debug__
        and os.geteuid()
        and name in CASES
        and Path.cwd() == Path("/lab")
        and Path(__file__).resolve() == Path("/lab/migration_review_probe.py")
        and os.environ["HOME"] == os.environ["TMPDIR"] == "/r"
        and {device for _, device in socket.if_nameindex()} == {"lo"}
    ):
        raise ValueError("Use the private offline runner")
    sys.path[:0] = ["/lab/backend", "/lab/tests", "/lab/scripts"]
    from fixture_tls import certificate
    from offline_checks import refuse
    from test_rust_key_status import isolated
    from test_rust_python_import import MARKER, populate, untouched

    with isolated() as root:
        original = root / "frozen"
        version = int(name[-2:]) if name.startswith("check") else 24
        data = populate(original, version, personal=version >= 22, vault=version >= 23)
        if name.startswith("check"):
            certificate(original)
        assert not (original / MARKER).exists()
        with untouched(original):
            source = shutil.copytree(original, root / "working")
            if name.startswith("check"):
                with untouched(source):
                    result = dict(refuse(source), copyUnchanged=True)
            elif name == "missing":
                result = missing_material(root, source, data)
            else:
                result = prepare_failure(root, source, data, name)
    print(json.dumps(dict(result, case=name, sourceSchema=version, frozenUnchanged=True), sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    probe(sys.argv[1])
