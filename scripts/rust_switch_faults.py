"""Deterministic publication boundaries for the disposable Linux switch fixture."""

from contextlib import closing, contextmanager, nullcontext
import fcntl
import json
import os
import shutil
import sqlite3
import stat
import time

import rust_switch_fixture as fx
from rust_switch_fixture import check, private_json

EARLY_ROLLBACK = ("after-stop", "backup-failed", "backup-changed")
REPLACEMENTS = ("new-replaced", "old-replaced")
MANUAL = ("rollback-failed", "unsafe-schema", "unsafe-central", *REPLACEMENTS)
BUSY = {"in-flight": "submitting", "waiting": "awaiting_confirmation"}
CASES = (
    *BUSY,
    "personal-migration",
    "config-changed",
    "predecessor",
    "publish-lock",
    "unfinished",
    *EARLY_ROLLBACK,
    *MANUAL,
)
JOURNAL = fx.ROOT / "publish-transaction.json"
OLD = fx.ROOT / "codex-rc.old"
NEW = fx.ROOT / "codex-rc.new"
PINNED = fx.RUN / "tmp/switch-original"
LOCK = fx.ROOT / "publish.lock"
JOB = fx.STATE / "update-job.json"
DB = fx.STATE / "central.sqlite3"
PERSONAL = fx.STATE / "central.sqlite3.personal.sqlite3"
BACKUPS = fx.STATE / "backups"
KEY = fx.STATE / "backup-key"
VERIFY = [fx.EXE, "verify-update", "--root", fx.ROOT]
PUBLISH = [fx.EXE, "publish-local", "--publisher", "fixture", "--check-only"]


def rejected(controller, command):
    def snapshot():
        return (
            controller.shows.copy(),
            controller.pid(),
            controller.stops,
            tuple(controller.starts),
            tuple(controller.rejected),
            controller.wakes,
            fx.digest(JOB),
        )

    before = snapshot()
    result = fx.command(command, timeout=120)
    controller.healthy()
    check(result.returncode != 0 and not result.stdout, "owner check accepted an invalid publication")
    check(snapshot() == before, "failed owner check touched services or mailbox")
    return result.returncode


def bind_predecessor(manifest, signature, signed):
    """Sign only disposable copies, with a key generated inside this container."""
    fx.isolated()
    key = fx.RUN / "signing-key"
    public = fx.BINDINGS / "fixture.pem"
    fx.openssl("genpkey", "-algorithm", "ED25519", "-out", key)
    fx.private(key, 0o600)
    fx.openssl("pkey", "-in", key, "-pubout", "-out", public)

    def sign(fields):
        line = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        manifest.write_bytes(line)
        fx.openssl("pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", manifest, "-out", signature)
        fx.openssl(
            "pkeyutl", "-verify", "-pubin", "-inkey", public, "-rawin", "-in", manifest, "-sigfile", signature
        )

    sign(signed)

    def exercise(controller, report):
        # Only one signed field differs in each otherwise valid package.
        denied = []
        try:
            for field in ("previous", "previousBinary", "previousPackageInfoSha256"):
                value = signed[field]
                sign({**signed, field: ("0" if value[0] != "0" else "1") + value[1:]})
                rejected(controller, VERIFY)
                denied.append(field)
        finally:
            sign(signed)
            key.unlink()
        report["signedMismatchesRejected"] = denied

    return exercise


@contextmanager
def database(path, mode):
    # Only the two Rust databases initialized by this container's own child.
    fx.isolated()
    check(path in (DB, PERSONAL) and mode in ("rw", "ro"), "invalid fixture database")
    fx.private(path, 0o600)
    with closing(sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=3)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        yield db


def admit(state):
    now = time.time()
    with database(DB, "rw") as db:
        ((workspace, owner),) = db.execute("SELECT workspace_id,user_id FROM memberships")
        db.execute(
            """INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
               VALUES('fixture',?,'fixture','ssh','unconfigured',?)""",
            (workspace, now),
        )
        db.execute(
            """INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,
               thread_id,action,fingerprint,state,created_at,updated_at)
               VALUES('fixture',?,?,'pending','synthetic','interaction','fixture',?,?,?)""",
            (workspace, owner, state, now, now),
        )
    check(pending() == state, "operation was not committed")


def pending():
    with database(DB, "ro") as db:
        rows = db.execute(
            """SELECT state FROM central_operations WHERE target_id='fixture'
               AND operation_id='pending' AND fingerprint='fixture'"""
        ).fetchall()
    check(len(rows) == 1, "in-flight operation was lost or duplicated")
    return rows[0][0]


def program(path, digest, links):
    info = path.lstat()
    check(
        stat.S_ISREG(info.st_mode)
        and stat.S_IMODE(info.st_mode) == 0o700
        and info.st_uid == os.geteuid()
        and info.st_nlink == links
        and fx.digest(path) == digest,
        "publication program mismatch",
    )
    return info.st_dev, info.st_ino


def replace_program(path, digest, identity):
    """Restore identical bytes under a fresh inode while the worker waits for the shim."""
    fx.isolated()
    fx.private(PINNED.parent, 0o700)
    check(path in (NEW, OLD) and program(path, digest, 1) == identity, "wrong replacement source")
    # The private run mount outlives both owner checks. Pin the original outside
    # the installation so that neither the worker nor inode reuse can hide a swap.
    restored = PINNED.with_name("switch-restored")
    with path.open("rb") as source, restored.open("xb") as target:
        shutil.copyfileobj(source, target)
        os.fchmod(target.fileno(), 0o700)
    foreign = program(restored, digest, 1)
    check(foreign[0] == identity[0] and foreign[1] != identity[1], "replacement reused original inode")
    os.link(path, PINNED, follow_symlinks=False)
    os.replace(restored, path)
    check(
        program(PINNED, digest, 1) == identity and program(path, digest, 1) == foreign,
        "same-content replacement was not installed",
    )
    return foreign


def retained_evidence():
    """Detect writes, renames and link changes even when the bytes are restored."""
    files = {}
    for path in (fx.EXE, OLD, NEW, PINNED, JOURNAL):
        if os.path.lexists(path):
            info = path.lstat()
            files[path] = (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_nlink)
    check(JOURNAL in files, "publication journal was removed")
    fx.private(JOURNAL, 0o600)
    return files, fx.digest(JOURNAL)


def backups():
    if not BACKUPS.exists():
        return []
    fx.private(BACKUPS, 0o700)
    return list(BACKUPS.iterdir())


def verify_backup(path, schema):
    fx.private(path, 0o700)
    fx.private(KEY, 0o600)
    names = {DB.name, PERSONAL.name, "key-envelope", "manifest.json", "rust-snapshot.json"}
    check({p.name for p in path.iterdir()} == names, "unexpected private snapshot contents")
    for entry in path.iterdir():
        fx.private(entry, 0o600)
        check(entry.stat().st_nlink == 1, "snapshot contains a linked file")
    inventory = {p.name: fx.digest(p) for p in path.iterdir()}
    result = fx.command([fx.EXE, "verify-backup", "--backup-dir", path, "--recovery-key", KEY], timeout=120)
    check(result.returncode == 0, "retained backup failed isolated restore")
    view = json.loads(result.stdout)
    check(
        view["restoreVerified"] is True
        and view["schema"] == schema
        and view["personalSchema"] == private_json(path / "rust-snapshot.json")["personalSchema"]
        and {p.name: fx.digest(p) for p in path.iterdir()} == inventory,
        "snapshot changed or restored a different schema",
    )


def clean():
    check(not any(os.path.lexists(p) for p in (OLD, NEW, JOURNAL)), "unfinished publication")


class Publication:
    """Observe the real worker at synchronous unit calls, without polling or sleeps."""

    def __init__(self, case, controller, operation, signed, manifest, report):
        self.case = case
        self.controller = controller
        self.operation = operation
        self.report = report
        self.previous = signed["previousBinary"]
        self.candidate = signed["binary"]
        self.binding = {
            "from": signed["previous"],
            "to": signed["commit"],
            "schema": signed["schema"],
            "manifest": fx.digest(manifest),
            "previousSha256": self.previous,
            "candidateSha256": self.candidate,
        }
        self.original = program(fx.EXE, self.previous, 1)
        self.config = fx.digest(fx.CONFIG)
        self.staged = None
        self.backup = None
        self.invalidated = None
        self.replacement = None
        self.phases = report["publicationPhases"] = []
        self.expected = (
            "completed"
            if case == "install"
            else "rolledBack"
            if case in ("rollback", *EARLY_ROLLBACK)
            else "failed"
        )

    def record(self, phase):
        journal = private_json(JOURNAL)
        check(
            journal["phase"] == phase and self.binding.items() <= journal.items(),
            "journal does not bind this release pair",
        )
        check(
            journal.get("backup") == self.backup
            or (phase == "rollingBack" and self.invalidated and journal.get("backup") == self.invalidated),
            "journal references a different backup",
        )
        if not self.phases or self.phases[-1] != phase:
            self.phases.append(phase)

    def before_stop(self):
        job = private_json(JOB)
        check(
            job["id"] == self.operation and job["state"] == "switching" and job["restarting"] is True,
            "service stop was not announced",
        )
        self.record("prepared")
        self.controller.assert_live(self.previous)
        check(
            program(OLD, self.previous, 2) == self.original and OLD.samefile(fx.EXE),
            "prepared rollback is not the running program",
        )
        self.staged = program(NEW, self.candidate, 1)
        check(not backups() and self.staged != self.original, "unexpected pre-stop backup or candidate")
        self.report["preparedPair"] = True

    def stopped(self):
        check(not self.controller.pid(), "install still running after stop")
        if self.case == "new-replaced":
            self.record("prepared")
            check(OLD.samefile(fx.EXE) and not backups(), "missed prepared replacement boundary")
            self.replace(NEW, self.candidate, self.staged)
        elif self.case == "after-stop":
            admit("awaiting_confirmation")
            self.report["admittedAfterStop"] = True
        elif self.case == "backup-failed":
            # A short, unusable recovery record. Never clobber an existing key.
            with KEY.open("xb") as stream:
                stream.write(b"invalid")
            self.report["invalidRecoveryKey"] = True

    def before_start(self, binary):
        # The supervisor calls this before spawning anything, even for retries.
        check(
            self.case != "new-replaced" and self.replacement is None,
            "worker attempted a start after an inode substitution",
        )
        if binary == self.candidate:
            (path,) = backups()
            self.backup = path.name
            self.record("switching")
            check(
                program(fx.EXE, self.candidate, 1) == self.staged
                and program(OLD, self.previous, 1) == self.original
                and not os.path.lexists(NEW),
                "installed candidate or rollback changed before start",
            )
            self.report["candidateRenamed"] = True
            if self.case in MANUAL:
                self.controller.refuse_once = binary
                if self.case == "old-replaced":
                    self.replace(OLD, self.previous, self.original)
                elif self.case in ("unsafe-schema", "unsafe-central"):
                    self.changed = DB if self.case == "unsafe-central" else PERSONAL
                    with database(self.changed, "rw") as db:
                        version = db.execute("PRAGMA user_version").fetchone()[0]
                        db.execute(f"PRAGMA user_version={version + 1}")
                    self.report["changedSchema"] = version + 1
        else:
            self.record("rollingBack")
            check(
                program(fx.EXE, self.previous, 1) == self.original
                and program(NEW, self.candidate, 1) == self.staged
                and not os.path.lexists(OLD),
                "failed candidate lost or wrong previous binary restored",
            )
            if self.case == "rollback-failed":
                self.controller.refuse_once = binary

    def replace(self, path, digest, identity):
        check(self.replacement is None and not self.controller.pid(), "unexpected replacement attempt")
        self.replacement = replace_program(path, digest, identity)
        self.evidence = retained_evidence()
        self.report["replacedProgram"] = path.name

    def check_replacement(self):
        check(self.replacement is not None, "missed program replacement")
        check(retained_evidence() == self.evidence, "program or journal changed after replacement")
        if self.case == "new-replaced":
            self.record("prepared")
            check(
                self.phases == ["prepared"]
                and not self.controller.rejected
                and program(fx.EXE, self.previous, 2) == self.original
                and OLD.samefile(fx.EXE)
                and program(OLD, self.previous, 2) == self.original
                and program(NEW, self.candidate, 1) == self.replacement
                and program(PINNED, self.candidate, 1) == self.staged,
                "changed candidate allowed switching or rollback",
            )
        else:
            self.record("switching")
            check(
                self.phases == ["prepared", "switching"]
                and self.controller.rejected == [self.candidate]
                and program(fx.EXE, self.candidate, 1) == self.staged
                and program(OLD, self.previous, 1) == self.replacement
                and program(PINNED, self.previous, 1) == self.original
                and not os.path.lexists(NEW),
                "changed rollback program allowed automatic recovery",
            )

    def invalidate_snapshot(self):
        # The worker is blocked in its post-backup proxy query. The installed
        # path must still be the running predecessor's original inode.
        (path,) = backups()
        self.record("prepared")
        check(OLD.samefile(fx.EXE) and not self.controller.pid(), "missed pre-rename backup check")
        verify_backup(path, self.binding["schema"])
        self.invalidated = path.name
        (path / "manifest.json").write_bytes(b"{}")
        result = fx.command([fx.EXE, "verify-backup", "--backup-dir", path, "--recovery-key", KEY], timeout=6)
        check(result.returncode != 0, "invalidated private snapshot still verifies")
        self.report["backupInvalidatedBeforeRename"] = True

    def show(self, unit, field):
        if (
            self.case == "backup-changed"
            and unit == fx.FRPC
            and field == "MainPID"
            and not self.controller.pid()
            and not self.invalidated
            and backups()
        ):
            self.invalidate_snapshot()
        if unit != fx.SERVICE or field != "ActiveState":
            return
        if self.case == "config-changed" and "configChanged" not in self.report:
            with fx.CONFIG.open("ab") as stream:
                stream.write(b"# fixture change during preflight\n")
            self.config = fx.digest(fx.CONFIG)
            self.report["configChanged"] = True
        # While service verification is still in progress the other binary
        # and the exact transaction must remain available.
        if len(self.controller.starts) == 2:
            newer = self.controller.starts[-1] == self.candidate
            self.record("switching" if newer else "rollingBack")
            retained = OLD if newer else NEW
            identity = retained.lstat()
            check(
                (identity.st_dev, identity.st_ino) == (self.original if newer else self.staged),
                "publication cleared a program during service verification",
            )
            self.report["retainedDuringProbe"] = True

    @contextmanager
    def observe(self, live, admin):
        fx.isolated()
        clean()
        check(not backups(), "unexpected initial backup")
        check((self.case in BUSY) == (live is not None), "missing or unexpected active executor")
        if self.case == "personal-migration":
            with database(PERSONAL, "rw") as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                check(version > 1, "missing prior personal schema")
                db.execute(f"PRAGMA user_version={version - 1}")
                self.report["maintenanceVersion"] = version - 1
        elif self.case == "unfinished":
            # Check each independent blocker, then leave the journal alone
            # throughout the real queued install.
            for path in (OLD, NEW):
                with path.open("xb") as stream:
                    stream.write(b"previous publication")
                rejected(self.controller, VERIFY)
                check(path.read_bytes() == b"previous publication", "orphaned program overwritten")
                path.unlink()
            with JOURNAL.open("x") as stream:
                json.dump({**self.binding, "phase": "prepared"}, stream)
            self.unfinished = fx.digest(JOURNAL)
            rejected(self.controller, VERIFY)
            rejected(self.controller, PUBLISH)
        with LOCK.open("rb") as lock:
            if self.case == "publish-lock":
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                rejected(self.controller, VERIFY)
                rejected(self.controller, PUBLISH)
            self.controller.publication = self
            try:
                with live.submitting(admin, self.report) if live else nullcontext():
                    yield
            finally:
                self.controller.publication = None
            check(os.path.samestat(LOCK.stat(), os.fstat(lock.fileno())), "worker replaced publication lock")

    def finish(self):
        case, controller, report = self.case, self.controller, self.report
        check(fx.digest(fx.CONFIG) == self.config, "worker changed installation configuration")
        if case in BUSY or case == "personal-migration":
            check(not controller.stops and not report["pidChanged"], "worker stopped a busy installation")
            check(program(fx.EXE, self.previous, 1) == self.original, "worker replaced the live program")
        if case == "personal-migration":
            with database(PERSONAL, "ro") as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                check(version == report["maintenanceVersion"], "worker migrated personal state")
        if case in BUSY:
            check(
                report["pendingBeforeWorker"] == report["pendingAfterWorker"] == BUSY[case]
                and report["receiptChecks"] == 3
                and report["settled"] == "confirmed"
                and report["nativeSubmissions"] == 1,
                "lost pending operation",
            )
        if case == "after-stop":
            state = pending()
            check(state == "unknown", "lost pending operation")
            report["pendingAfterWorker"] = state
        if case == "config-changed":
            check(report.get("configChanged"), "configuration drift was not injected")
        if case == "backup-failed":
            check(KEY.read_bytes() == b"invalid" and BACKUPS.is_dir(), "backup failure was not reached")
        if case == "backup-changed":
            check(self.invalidated and not self.backup, "snapshot invalidation did not block replacement")
        if case in ("publish-lock", "unfinished"):
            check(not report["workerServiceShows"] and not report["workerFrpcShows"], "late refusal")
            report["ownerChecksRefused"] = True
        if case == "unfinished":
            check(
                fx.digest(JOURNAL) == self.unfinished
                and not os.path.lexists(OLD)
                and not os.path.lexists(NEW),
                "worker changed the prior transaction",
            )
            report["priorJournalPreserved"] = True
        elif case in MANUAL:
            check(
                controller.starts == [self.previous]
                and controller.stops == 1
                and not controller.pid()
                and report.get("installErrorRecorded")
                and not report.get("installAuthorizationError")
                and "人工核对" in private_json(fx.STATE / "update-job.json")["error"],
                "unverified recovery was reported as a live installation",
            )
            if case in REPLACEMENTS:
                self.check_replacement()
            elif case == "rollback-failed":
                self.record("rollingBack")
                check(
                    controller.rejected == [self.candidate, self.previous]
                    and program(fx.EXE, self.previous, 1) == self.original
                    and program(NEW, self.candidate, 1) == self.staged
                    and not os.path.lexists(OLD),
                    "failed rollback did not retain both programs",
                )
            else:
                self.record("switching")
                with database(self.changed, "ro") as db:
                    check(
                        db.execute("PRAGMA user_version").fetchone()[0] == report["changedSchema"],
                        "unsafe schema changed during recovery",
                    )
                check(
                    controller.rejected == [self.candidate]
                    and program(fx.EXE, self.candidate, 1) == self.staged
                    and program(OLD, self.previous, 1) == self.original
                    and not os.path.lexists(NEW),
                    "unexpected schema allowed automatic rollback",
                )
            journal = fx.digest(JOURNAL)
            verify_exit = rejected(controller, VERIFY)
            if case in REPLACEMENTS:
                check(retained_evidence() == self.evidence, "verify changed the blocked installation")
                publish_exit = rejected(controller, PUBLISH)
                check(retained_evidence() == self.evidence, "publisher changed the blocked installation")
                report["ownerRecheckExits"] = {"verify": verify_exit, "publish": publish_exit}
                report["ownerChecksRefused"] = all(code > 0 for code in report["ownerRecheckExits"].values())
            check(fx.digest(JOURNAL) == journal, "owner check erased manual recovery evidence")
            report["manualRecovery"] = True
        else:
            clean()
            if self.expected == "failed":
                check(not self.phases, "unexpected publication for rejected install")
            else:
                check(report.get("retainedDuringProbe"), "missed publication health check")
            report["transactionClean"] = True
        if self.backup:
            (path,) = backups()
            check(path.name == self.backup, "worker changed the retained backup")
            verify_backup(path, self.binding["schema"])
            report["backupRestoreVerified"] = True
        elif self.invalidated:
            check([p.name for p in backups()] == [self.invalidated], "failed backup evidence was lost")
        elif case == "new-replaced":
            # A stopped worker may have created a snapshot before rechecking the
            # staged file. It must never bind it to a new journal phase.
            snapshots = backups()
            check(len(snapshots) <= 1, "unexpected snapshot count before switch")
            if snapshots:
                verify_backup(snapshots[0], self.binding["schema"])
                report["backupRestoreVerified"] = True
        else:
            check(not backups() and case not in ("install", "rollback", *MANUAL), "unexpected backup state")
        if case in REPLACEMENTS:
            report["externalProgramPreserved"] = retained_evidence() == self.evidence
            check(report["externalProgramPreserved"], "snapshot check changed the blocked installation")
