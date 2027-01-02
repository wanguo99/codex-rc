"""F24-150..153. Rehearse replacement on fresh synthetic Python databases only.

Run in a non-root, network-none Linux builder with a private TMPDIR:
  python -B scripts/rust_upgrade_rehearsal.py --replacement /work/candidate
  python -B scripts/rust_upgrade_rehearsal.py --python-reference

--previous selects an old Python portable for the initial backup. By default
use the source Python maintenance CLI. The reference run reads SCHEMA_VERSION
directly and never counts as evidence for a packaged Rust candidate. Neither
mode accepts an existing database, starts a service or imports a Python store.
"""

import argparse
from contextlib import closing
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
from time import time

import cryptography

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from codex_rc.recovery import inspect_restore, reconcile, require_released
from codex_rc.server.backup import inspect_database, verify_backup
from codex_rc.server.config import initialize_private_directory
from codex_rc.server.personal import personal_db
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.vault import initialize_vault_key

DB = "central.sqlite3"
PERSONAL = DB + ".personal.sqlite3"
RECOVERY = "backup-key"
MANIFEST = "manifest.json"
ENVELOPE = "key-envelope"
TLS = ("tls.crt", "tls.key")
VERSIONS = (25, 24, 23, 22, 21)
BACKUP = re.compile(r"central-[a-zA-Z0-9_.-]{1,128}")
COUNTERS = ("disabledUsers", "departedUsers", "disabledTargets", "revokedBindings", "removedGrants")
PYTHON = (
    sys.executable,
    "-IB",
    "-c",
    "import sys; sys.path[:0] = sys.argv[1:3]; del sys.argv[1:3]; "
    "from codex_rc.cli import main; raise SystemExit(main())",
    str(ROOT / "backend"),
    str(Path(cryptography.__file__).resolve().parents[1]),
)


class Rejected(ValueError):
    """Only fixed, non-sensitive reasons may be printed by the CLI."""


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


def private(path, *, directory=False):
    info = path.lstat()
    require(
        path.is_absolute()
        and path == path.resolve(strict=True)
        and not path.is_relative_to("/tmp")
        and info.st_uid == os.geteuid()
        and (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
        and stat.S_IMODE(info.st_mode) == (0o700 if directory else 0o600),
        "Expected a private fixture without links",
    )
    return info.st_dev, info.st_ino


def scratch():
    require(
        sys.platform == "linux"
        and os.geteuid() == os.getuid() != 0
        and [name for _, name in socket.if_nameindex()] == ["lo"],
        "Expected an offline non-root Linux container",
    )
    path = Path(os.environ["TMPDIR"])
    private(path, directory=True)
    return path


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def files(directory):
    private(directory, directory=True)
    return {p.name: (private(p), digest(p)) for p in directory.iterdir()}


def document(raw, *, compact=False):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate JSON field")
        return result

    def invalid(_):
        raise Rejected("Non-finite JSON number")

    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    require(isinstance(value, dict), "Expected a JSON object")
    if compact:
        require(
            raw == (json.dumps(value, separators=(",", ":")) + "\n").encode(),
            "Expected a single compact preparation report",
        )
    return value


def authorization(report, expected="isolated"):
    require(
        report.keys() == {"authorization", "conflicts", "changes"}
        and report["authorization"] == expected
        and report["conflicts"] == []
        and isinstance(report["changes"], dict)
        and report["changes"].keys() == set(COUNTERS)
        and all(type(v) is int and v == 0 for v in report["changes"].values()),
        "Authorization requires manual review",
    )


def prepared(raw, previous, current, personal):
    report = document(raw, compact=True)
    require(
        type(report.get("sourceSchema")) is int
        and report.pop("sourceSchema") == previous
        and type(report.get("schema")) is int
        and report.pop("schema") == current
        and report.pop("personalCopied", None) is personal,
        "Wrong preparation version or personal copy flag",
    )
    name = report.pop("backup", None)
    require(isinstance(name, str) and BACKUP.fullmatch(name), "Invalid preparation backup name")
    authorization(report)
    return name


def fixture(source, version, *, personal=False):
    """Use actual migrations, grants and a disposable device. Never edit user_version directly."""
    source.mkdir(mode=0o700)
    initialize_private_directory(source)
    repo = StateRepository(source / DB)
    admin = repo.bootstrap_admin("fixture-admin", "synthetic-hash")
    with repo.db(write=True) as db:
        repo.upgrade(db, version, allow_upgrade=True)
    if version >= 23:
        initialize_vault_key(TargetRegistry(repo), source)
    repo.add_placeholder(admin["id"], "Fixture", "ssh")
    repo.issue(admin["id"], "synthetic-hash", "synthetic-device", time() + 900)
    if personal:
        with personal_db(source / DB) as db:
            db.execute("INSERT INTO appearance VALUES ('fixture','fixture','{}')")
    # Sentinels exercise only file separation. They cannot start a TLS listener.
    for name in TLS:
        with (source / name).open("xb") as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(("synthetic-" + name).encode())
    return repo


def original(source):
    private(source, directory=True)
    database = source / DB
    private(database)
    require(
        not any(os.path.lexists(source / (DB + suffix)) for suffix in ("-wal", "-shm", "-journal")),
        "Expected a closed source database",
    )
    version, _ = inspect_database(database)
    return version, {
        p.name: (private(p), digest(p)) for p in source.iterdir() if p.name not in ("backups", RECOVERY)
    }


def archive(source, name, version):
    require(isinstance(name, str) and BACKUP.fullmatch(name), "Invalid backup name")
    private(source / "backups", directory=True)
    directory = source / "backups" / name
    entries = files(directory)
    require(
        entries.keys() == {DB, MANIFEST, ENVELOPE} and (directory / MANIFEST).stat().st_size <= 65536,
        "Unexpected main database backup contents",
    )
    manifest = document((directory / MANIFEST).read_bytes())
    require(
        type(manifest.get("schema")) is int
        and type(manifest.get("format")) is int
        and manifest
        == {"schema": version, "format": 1, "files": {key: entries[key][1] for key in (DB, ENVELOPE)}},
        "Wrong backup version or file digest",
    )
    private(source / RECOVERY)
    require(verify_backup(directory, source / RECOVERY) == version, "Backup cannot be restored")
    return entries


def checkpoint(staged, current, state, personal):
    entries = files(staged)
    expected = {DB, "session-key", RECOVERY}
    if "vault-key" in entries:
        expected.add("vault-key")
    if personal:
        expected.add(PERSONAL)
    require(
        entries.keys() == expected and inspect_database(staged / DB)[0] == current,
        "Unexpected staged files or schema",
    )
    require(inspect_restore(staged) == {"authorization": state}, "Recovery checkpoint does not match report")
    with StateRepository.inspect(staged / DB) as db:
        rows = db.execute("SELECT id, checkpoint, state FROM restore_checkpoint").fetchall()
        require(
            len(rows) == 1
            and rows[0][0] == 1
            and isinstance(rows[0][1], str)
            and rows[0][1].strip()
            and rows[0][2] == state,
            "Malformed recovery checkpoint",
        )
        require(
            not db.execute("SELECT 1 FROM web_sessions").fetchone()
            and not db.execute("SELECT 1 FROM devices WHERE revoked_at IS NULL").fetchone()
            and db.execute("SELECT count(*) FROM target_grants").fetchone()[0] == 1,
            "Recovery kept an old login or lost a grant",
        )
    if personal:
        with closing(sqlite3.connect((staged / PERSONAL).as_uri() + "?mode=ro", uri=True)) as db:
            require(
                db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
                and db.execute("SELECT * FROM appearance").fetchall() == [("fixture", "fixture", "{}")],
                "Personal database was not copied",
            )
    if state == "isolated":
        try:
            require_released(staged / DB)
        except ValueError as exc:
            require("isolated" in str(exc), "Invalid isolation error")
        else:
            raise Rejected("Prepared database is already released")
    else:
        require_released(staged / DB)
    return rows[0][1]


class Rehearsal:
    """Run only against a fresh private fixture. A Rust failure never falls back to Python."""

    def __init__(self, root, version, *, replacement, previous=None, personal=False):
        parent = scratch()
        require(root.is_relative_to(parent) and root != parent, "Expected private job scratch")
        private(root, directory=True)
        require(not any(root.iterdir()) and version in VERSIONS, "Expected a new rehearsal directory")
        self.root = root
        self.source = root / "original"
        self.staged = root / "upgraded"
        self.paths = ("--data-dir", self.source, "--restore-dir", self.staged)
        self.replacement = replacement
        self.previous = previous
        fixture(self.source, version, personal=personal)
        self.before = original(self.source)
        self.version = self.before[0]
        require(version == self.version, "Synthetic source schema mismatch")
        self.archives = {}
        self.recovery = None

    def invoke(self, *args, old=False, reject=False):
        program = self.previous if old else self.replacement
        env = {
            key: str(self.root)
            for key in ("HOME", "TMPDIR", "TMP", "TEMP", "SQLITE_TMPDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")
        }
        env["PATH"] = os.defpath
        if program is None:
            # Use the builder's Python and pinned SQLite (the distribution
            # SQLite predates the migration SQL). Never inherit host overrides.
            env["LD_LIBRARY_PATH"] = os.pathsep.join((str(Path(sys.base_prefix) / "lib"), "/opt/sqlite"))
            command = PYTHON
        else:
            command = (program,)
        result = subprocess.run(
            [*command, *args],
            cwd=self.root,
            env=env,
            stdin=subprocess.DEVNULL,
            umask=0o077,
            capture_output=True,
            timeout=90,
        )
        if reject:
            require(
                result.returncode == 1 and not result.stdout and result.stderr,
                "Expected a refusal without a success report",
            )
            return None
        require(
            result.returncode == 0 and not result.stderr and 0 < len(result.stdout) <= 65536,
            "Offline command failed: " + args[0],
        )
        return result.stdout

    def target(self):
        if self.replacement is None:
            return SCHEMA_VERSION
        version = document(self.invoke("--package-info")).get("schemaVersion")
        require(type(version) is int and version > 0, "Missing candidate schema")
        return version

    def verify(self, name):
        require(name not in self.archives, "Expected a second independent backup")
        entries = archive(self.source, name, self.version)
        # Both backup implementations seal a fresh key envelope per snapshot.
        require(
            all(entries[ENVELOPE][1] != prior[ENVELOPE][1] for prior in self.archives.values()),
            "Duplicate backup under another name",
        )
        if self.recovery is None:
            self.recovery = (private(self.source / RECOVERY), digest(self.source / RECOVERY))
        path = self.source / "backups" / name
        result = self.invoke(
            "verify-backup",
            "--backup-dir",
            path,
            *(("--data-dir", self.source) if self.replacement is None else ()),
        )
        if self.replacement is None:
            require(
                result == f"Isolated restoration verified; source schema {self.version}\n".encode(),
                "Unexpected backup verification diagnostic",
            )
        else:
            report = document(result)
            require(
                type(report.get("format")) is int
                and type(report.get("schema")) is int
                and report.get("restoreVerified") is True
                and report == {"format": 1, "schema": self.version, "restoreVerified": True},
                "Unverified predecessor backup",
            )
        self.archives[name] = entries
        self.unchanged()
        return path

    def unchanged(self):
        require(original(self.source) == self.before, "Original database or fixture changed")
        backups = self.source / "backups"
        if not self.archives:
            require(
                not os.path.lexists(backups) and not os.path.lexists(self.source / RECOVERY),
                "Unexpected backup for unchanged schema",
            )
            return
        private(backups, directory=True)
        require(
            (private(self.source / RECOVERY), digest(self.source / RECOVERY)) == self.recovery
            and {p.name for p in backups.iterdir()} == self.archives.keys()
            and all(files(backups / name) == expected for name, expected in self.archives.items()),
            "Rollback backup changed",
        )

    def stage(self, path, target, *, dry):
        args = ("stage-restore", "--upgrade-schema", "--backup-dir", path, "--restore-dir", self.staged)
        if self.replacement is None:
            args += ("--data-dir", self.source)
        result = self.invoke(*args, *(("--dry-run",) if dry else ()))
        if self.replacement is None:
            expected = (
                b"Offline upgrade rehearsed in a disposable private copy. No state was activated.\n"
                if dry
                else b"Private recovery directory prepared. No service or target was activated.\n"
            )
            require(result == expected, "Unexpected stage-restore diagnostic")
        else:
            report = document(result)
            require(
                report.get("dryRun") is dry
                and report.get("restoreVerified") is True
                and report.get("personalCopied") is False
                and report.get("authorization") == "isolated"
                and type(report.get("format")) is int
                and report["format"] == 1
                and type(report.get("sourceSchema")) is int
                and report["sourceSchema"] == self.version
                and type(report.get("schema")) is int
                and report["schema"] == target,
                "Unexpected stage-restore report",
            )
        require(os.path.lexists(self.staged) != dry, "Incorrect dry-run publication")
        self.unchanged()

    def inspect(self, target, state, personal):
        before = files(self.staged)
        for name in ("session-key", "vault-key", RECOVERY):
            src = self.source / name
            if src.exists():
                private(src)
                require(name in before and before[name][1] == digest(src), "Recovery identity changed")
            else:
                require(name not in before, "Unexpected recovery identity")
        args = (
            ("inspect-restore", "--restore-dir", self.staged)
            if self.replacement is not None
            else ("reconcile-restore", "--restore-dir", self.staged, "--inspect")
        )
        require(document(self.invoke(*args)) == {"authorization": state}, "Unexpected inspection result")
        marker = checkpoint(self.staged, target, state, personal)
        require(files(self.staged) == before, "Inspection changed the staged copy")
        return marker

    def authorize(self, target, personal):
        marker = self.inspect(target, "isolated", personal)
        staged = files(self.staged)
        if self.version == 24:
            self.invoke("prepare-upgrade", *self.paths, reject=True)
            require(files(self.staged) == staged, "Repeat preparation replaced an existing directory")
        # Compare with the upstream read-only implementation before allowing
        # the only explicit apply. Never repair a fixture with discrepancies.
        authorization(reconcile(self.staged, self.source / DB, apply=False))
        args = ("reconcile-restore", *self.paths)
        authorization(document(self.invoke(*args)))
        require(
            files(self.staged) == staged and checkpoint(self.staged, target, "isolated", personal) == marker,
            "Preview changed the recovery copy",
        )
        self.unchanged()
        authorization(document(self.invoke(*args, "--apply")), "released")
        require(self.inspect(target, "released", personal) == marker, "Release changed checkpoint identity")
        authorization(reconcile(self.staged, self.source / DB, apply=False), "released")
        self.unchanged()
        # These two synthetic files belong to the test origin only. They must
        # be absent throughout preparation, preview and release.
        for name in TLS:
            src, dest = self.source / name, self.staged / name
            with dest.open("xb") as output:
                os.fchmod(output.fileno(), 0o600)
                output.write(src.read_bytes())
            require(
                private(dest) != private(src) and digest(dest) == digest(src), "TLS fixture not independent"
            )

    def run(self):
        try:
            target = self.target()
            require(self.version <= target == SCHEMA_VERSION, "Unsupported candidate schema or downgrade")
            self.unchanged()
            result = dict(sourceSchema=self.version, schema=target, sourceUnchanged=True)
            if self.version == target:
                require(not os.path.lexists(self.staged), "Unexpected same-schema migration")
                return dict(**result, route="same", backups=0)
            output = self.invoke("backup", "--data-dir", self.source, old=True)
            match = re.fullmatch(rb"Private backup verified: (central-[A-Za-z0-9_.-]+)\n", output)
            require(match, "Expected a verified Python predecessor backup")
            path = self.verify(match[1].decode("ascii"))
            self.stage(path, target, dry=True)
            personal = (self.source / PERSONAL).exists()
            if self.version == 24:
                route = "prepare-upgrade"
                report = self.invoke(route, *self.paths)
                self.verify(prepared(report, self.version, target, personal))
            else:
                route = "stage-restore"
                require(not personal, "Central-only staging cannot copy personal state")
                self.stage(path, target, dry=False)
            self.authorize(target, personal)
            self.unchanged()
            return dict(
                **result,
                route=route,
                backups=len(self.archives),
                personalCopied=personal,
                preview="isolated",
                authorization="released",
            )
        finally:
            require(original(self.source) == self.before, "Original database or fixture changed")


def matrix(*, replacement, previous=None, versions=VERSIONS):
    parent = scratch()
    programs = {}
    for program in (replacement, previous):
        if program is not None:
            require(
                program.is_absolute()
                and program == program.resolve(strict=True)
                and stat.S_ISREG(program.lstat().st_mode)
                and os.access(program, os.X_OK),
                "Expected an absolute executable path",
            )
            programs[program] = digest(program)
    rows = []
    for version in versions:
        with tempfile.TemporaryDirectory(dir=parent, prefix="upgrade-") as tmp:
            case = Rehearsal(
                Path(tmp), version, replacement=replacement, previous=previous, personal=version == 24
            )
            rows.append(case.run())
        require(
            all(digest(path) == sha for path, sha in programs.items()), "Executable changed during rehearsal"
        )
    return dict(
        candidate="replacement" if replacement else "python-reference",
        backupProvider="previous" if previous else "python-reference",
        candidateSha256=programs.get(replacement),
        previousSha256=programs.get(previous),
        cases=rows,
    )


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--replacement", type=Path, help="Packaged Rust binary with --package-info")
    modes.add_argument("--python-reference", action="store_true", help="Run the Python control only")
    parser.add_argument("--previous", type=Path, help="Optional Python portable for the initial backup")
    parser.add_argument("--source-schema", type=int, choices=VERSIONS, action="append")
    args = parser.parse_args(argv)
    try:
        result = matrix(
            replacement=args.replacement, previous=args.previous, versions=args.source_schema or VERSIONS
        )
    except Rejected as exc:
        parser.exit(1, f"Upgrade rehearsal rejected. {exc}\n")
    except Exception as exc:
        parser.exit(1, f"Upgrade rehearsal rejected ({type(exc).__name__}).\n")
    print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
