"""Check 001 Python directory refusal and private upgrade failures without starting a service."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

BATCH = "82df2e9cf94b42e9a5402b0995879a91"
CASES = {"check24": 24, "check25": 25, "prepare24": 24}
PROGRAM = Path("/rc/service")
REASONS = {
    b"Error: First setup requires an interactive terminal": "not-installed",
    b"Error: Offline upgrade failed SQLite validation": "sqlite",
    b"Error: Database integrity check failed": "integrity",
}


def refuse(source, destination=None):
    args = ["--data-dir", source, "--check"]
    allowed = {"not-installed"}
    if destination is not None:
        args = ["prepare-upgrade", "--data-dir", source, "--restore-dir", destination]
        allowed = {"sqlite", "integrity"}
    proc = subprocess.run(
        [PROGRAM, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=30, umask=0o077
    )
    reason = REASONS.get(proc.stderr.strip())
    if proc.returncode != 1 or proc.stdout or reason not in allowed:
        raise ValueError("Unexpected offline result", proc.returncode, len(proc.stdout), reason)
    return dict(refusalExit=proc.returncode, reason=reason, stdoutBytes=len(proc.stdout))


def check_copy(root, original, version, data):
    from test_rust_python_import import run_import, untouched, validate

    source = shutil.copytree(original, root / "copy")
    target = root / "isolated"
    with untouched(source):
        result = refuse(source)
    # Prove this same input is acceptable to the explicit importer. No release or service startup.
    with untouched(source):
        report = run_import(PROGRAM, source, target)
        validate(source, target, version, data, report)
    return dict(
        result,
        copyUnchanged=True,
        controlAuthorization=report["authorization"],
        controlSchema=report["schema"],
    )


def personal(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        return conn.execute("SELECT * FROM appearance").fetchall()


def damage(path):
    # Truncate a real copy, leaving its format header intact. Confirm SQLite detects corruption.
    assert personal(path)
    with path.open("r+b") as stream:
        stream.truncate(path.stat().st_size // 2)
    try:
        personal(path)
    except sqlite3.DatabaseError as exc:
        if exc.sqlite_errorcode == sqlite3.SQLITE_CORRUPT:
            return
        raise
    raise ValueError("Truncated personal store still readable")


def prepare_copy(root, original):
    from codex_rc.server.backup import inspect_database, verify_backup
    from test_rust_prepare_upgrade import prepare
    from test_rust_python_import import (
        DB,
        ENVELOPE,
        MANIFEST,
        PERSONAL,
        RECOVERY,
        ZERO,
        inspect_restore,
        inventory,
        ledger,
        untouched,
    )

    baseline = inventory(original)
    control = shutil.copytree(original, root / "good")
    broken = shutil.copytree(original, root / "damaged")
    damage(broken / PERSONAL)
    assert all(
        (broken / p).read_bytes() == (control / p).read_bytes()
        for p in baseline
        if p.name and p.name != PERSONAL
    )
    for source in (control, broken):
        destination = root / (source.name + "-candidate")
        before = inventory(source)
        siblings = set(root.iterdir())
        if source == control:
            report = prepare(PROGRAM, source, destination)
            assert inspect_restore(destination) == {"authorization": "isolated"}
            assert inspect_database(destination / DB) == (25, True)
            assert personal(destination / PERSONAL) == personal(original / PERSONAL)
            assert set(root.iterdir()) == siblings | {destination}
        else:
            rejection = refuse(source, destination)
            assert not os.path.lexists(destination) and set(root.iterdir()) == siblings
        # The preparer intentionally adds its independent rollback image and recovery key.
        assert set(source.iterdir()) == {source / p for p in baseline if p.name} | {
            source / RECOVERY,
            source / "backups",
        }
        after = inventory(source)
        assert all(after[p] == value for p, value in before.items() if p.name)
        with untouched(source):
            (archive,) = (source / "backups").iterdir()
            assert {p.name for p in archive.iterdir()} == {DB, MANIFEST, ENVELOPE}
            assert verify_backup(archive, source / RECOVERY) == 24
            assert ledger(archive / DB) == ledger(original / DB)
            assert inspect_database(source / DB) == (24, True)
            if source == control:
                assert report == dict(
                    schema=25,
                    sourceSchema=24,
                    backup=archive.name,
                    personalCopied=True,
                    conflicts=[],
                    changes=ZERO,
                    authorization="isolated",
                )
    return dict(
        rejection,
        targetPublished=False,
        existingFilesUnchanged=True,
        backupSchema=24,
        controlBackupSchema=24,
        controlAuthorization=report["authorization"],
        controlSchema=report["schema"],
    )


def probe(case):
    if not (
        __debug__
        and os.geteuid()
        and case in CASES
        and Path.cwd() == Path("/lab")
        and Path(__file__).resolve() == Path("/lab/offline_checks.py")
        and os.environ["TMPDIR"] == "/r"
        and os.environ["HOME"] == "/r"
        and {name for _, name in socket.if_nameindex()} == {"lo"}
    ):
        raise ValueError("Use only the isolated offline runner")
    sys.path[:0] = ["/lab/backend", "/lab/tests", "/lab/scripts"]
    from fixture_tls import certificate
    from test_rust_key_status import isolated
    from test_rust_python_import import DB, MARKER, PERSONAL, populate, untouched

    with isolated() as root:
        version = CASES[case]
        original = root / "frozen"
        data = populate(original, version, personal=True, vault=True)
        certificate(original)
        assert {p.name for p in original.iterdir()} == {
            DB,
            PERSONAL,
            "session-key",
            "vault-key",
            "tls.crt",
            "tls.key",
        }
        assert not (original / MARKER).exists()
        with untouched(original):
            if case == "prepare24":
                result = prepare_copy(root, original)
            else:
                result = check_copy(root, original, version, data)
    print(json.dumps(dict(case=case, sourceSchema=version, originalUnchanged=True, **result), sort_keys=True))


def receipt(case, output):
    """Only these bounded fields may enter the public evidence. Keep the first failure separately."""
    observed = json.loads(output)
    if not isinstance(observed, dict):
        raise ValueError("Expected one observation")
    expected = dict(
        case=case,
        sourceSchema=CASES[case],
        originalUnchanged=True,
        refusalExit=1,
        stdoutBytes=0,
        controlAuthorization="isolated",
        controlSchema=25,
    )
    if case == "prepare24":
        if observed.get("reason") not in ("integrity", "sqlite"):
            raise ValueError("Wrong preparation refusal")
        expected.update(
            reason=observed["reason"],
            targetPublished=False,
            existingFilesUnchanged=True,
            backupSchema=24,
            controlBackupSchema=24,
        )
    else:
        expected.update(reason="not-installed", copyUnchanged=True)
    if output != (json.dumps(expected, sort_keys=True) + "\n").encode():
        raise ValueError("Unexpected offline evidence")
    return expected


def isolated_run(output, lab, program, group, case):
    args = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/bin", "/lib", "/lib64", "/etc", sys.prefix):
        args.extend(("--ro-bind", path, path))
    args.extend(
        (
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--ro-bind",
            lab,
            "/lab",
            "--ro-bind",
            program,
            PROGRAM,
        )
    )
    environment = dict(
        PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME="/r", TMPDIR="/r", CODEX_RC_UPDATE_CHECKS="0"
    )
    with TemporaryDirectory(dir=output) as tmp:
        args.extend(
            (
                "--bind",
                tmp,
                "/r",
                "--chdir",
                "/lab",
                "--",
                sys.executable,
                "-EsB",
                "-W",
                "error",
                "offline_checks.py",
                "--probe",
                case,
            )
        )
        try:
            proc = subprocess.run(
                args, capture_output=True, env=environment, stdin=subprocess.DEVNULL, timeout=120
            )
        except subprocess.TimeoutExpired as exc:
            proc = subprocess.CompletedProcess(args, 124, exc.stdout or b"", exc.stderr or b"")
    log = output / f"{group}-{case}.private"
    with log.open("xb") as stream:
        stream.write(proc.stderr + proc.stdout)
    row = dict(group=group, case=case, exit=proc.returncode, passed=False)
    if not proc.returncode and not proc.stderr:
        try:
            row.update(receipt(case, proc.stdout))
        except ValueError:
            return row
        row["passed"] = True
    return row


def run(matrix, output):
    from batch import BE, ROOT, read_pins
    from evidence import checked_group, context
    from prepare_matrix import extract
    from scripts.build.common import digest, read, require

    require(
        os.geteuid() and __debug__ and sys.platform == "linux" and sys.prefix != sys.base_prefix,
        "Use an unprivileged private Linux venv",
    )
    require(
        output == output.resolve()
        and matrix == matrix.resolve(strict=True)
        and not any(output.is_relative_to(p) for p in (ROOT, matrix, sys.prefix)),
        "Use new private scratch outside of the matrix, venv and repository",
    )
    pins = read_pins(ROOT / "integration/batches/001.json")
    published = read(ROOT / "docs/acceptance/001/matrix.json")
    source = context(matrix, pins)
    require(
        source[0]["batch"] == published["batch"] == BATCH
        and pins["main"] == "315a1e8b986f4692015035fe19a591ed0c86f46a"
        and pins[BE] == "dc3b2d55a05ae1e7d5e245beead5f465daf20618",
        "Review fixtures and commands before another batch",
    )
    programs, proofs = {}, {}
    for group in "CD":
        target, proof = checked_group(matrix, source, group)
        binary = target / "backend/codex-rc"
        proofs[group] = {key: proof[key] for key in ("run", "binarySha256")}
        require(
            all(published["groups"][group][k] == v for k, v in proofs[group].items())
            and digest(binary) == proof["binarySha256"],
            "Expected original 001 build",
        )
        programs[group] = binary

    output.mkdir(mode=0o700)
    lab = output / "lab"
    extract(ROOT, pins["main"], lab, ("backend", "tests", "docs/product-inventory"))
    extract(ROOT, pins[BE], lab, ("scripts",))
    tool = lab / "offline_checks.py"
    shutil.copyfile(__file__, tool)
    results = []
    for group, program in programs.items():
        for case in CASES:
            row = isolated_run(output, lab, program, group, case)
            row["log"] = digest(output / f"{group}-{case}.private")
            results.append(row)
            print(group, case, row["exit"], "pass" if row["passed"] else "failed", flush=True)
        require(digest(program) == proofs[group]["binarySha256"], "Program changed")
    report = dict(
        batch=BATCH,
        source=pins["main"],
        rust=pins[BE],
        programs=proofs,
        driver=digest(tool),
        results=results,
    )
    with (output / "report.json").open("x") as stream:
        print(json.dumps(report, sort_keys=True, indent=2), file=stream)
    return int(not all(row["passed"] for row in results))


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 3 and sys.argv[1] == "--probe":
        probe(sys.argv[2])
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("matrix", type=Path)
        parser.add_argument("output", type=Path)
        args = parser.parse_args()
        sys.exit(run(args.matrix.absolute(), args.output.absolute()))
