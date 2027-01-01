"""Offline Python 21–25 import into a new, quarantined Rust installation.

Use the non-root network-none builder (or an isolated bwrap namespace):
    python -B scripts/test_rust_python_import.py /work/candidate --dist frontend/dist

All profiles, accounts, keys, browser tokens and operation IDs are synthetic.
Only the released scratch copy runs, on ephemeral loopback HTTPS. No SSH
credentials, saved connections, real profiles or production URLs are used.
"""

import argparse
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
import stat
import subprocess
import tempfile
from time import time
from uuid import uuid4

import asyncssh

from codex_rc.instance import instance_locks
from codex_rc.passwords import hash_password, verify_password
from codex_rc.recovery import inspect_restore, quarantine, reconcile
from codex_rc.server import appearance
from codex_rc.server.auth import WebAuth
from codex_rc.server.backup import inspect_database, stage_restore, verify_backup, verify_vault_key
from codex_rc.server.browser_login import browser_version
from codex_rc.server.personal import personal_db
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import StateRepository
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.vault import CredentialVault, initialize_vault_key
from codex_rc.server.web_identity import WebIdentity
from fixture_tls import certificate
from rust_cli import free_port, start
from rust_contract import finish
from test_rust_backup_keys import DB, ENVELOPE, MANIFEST, PERSONAL, RECOVERY
from test_rust_import_personal import rows as personal_rows
from test_rust_key_status import check, isolated
from test_rust_online_backup import MARKER
from test_rust_prepare_upgrade import fixture
from test_rust_restore_reconciliation import call as reconcile_cli
from test_rust_web_rotation import client, digest


IMPORT = "rust-import-v1"
ROLLBACK = "python-rollback"
CHANGES = ("disabledUsers", "departedUsers", "disabledTargets", "revokedBindings", "removedGrants")
ZERO = dict.fromkeys(CHANGES, 0)
PENDING = ("submitting", "awaiting_confirmation")


def inventory(root):
    """Include the directory timestamps to catch even create-then-remove writes."""
    result = {}

    def visit(path):
        info = path.lstat()
        content = None
        if stat.S_ISREG(info.st_mode):
            content = sha256(path.read_bytes()).digest()
        elif stat.S_ISLNK(info.st_mode):
            content = os.readlink(path)
        elif stat.S_ISDIR(info.st_mode):
            for child in path.iterdir():
                visit(child)
        else:
            raise AssertionError("unexpected special file")
        result[path.relative_to(root)] = (
            info.st_dev,
            info.st_ino,
            info.st_uid,
            info.st_gid,
            info.st_mode,
            info.st_nlink,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
            content,
        )

    visit(root)
    return result


@contextmanager
def untouched(source):
    snapshot = inventory(source)
    try:
        yield
    finally:
        check(inventory(source) == snapshot, "authority contents or metadata changed")


def private(path, *, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    check(kind and info.st_uid == os.geteuid(), "unowned or linked import material")
    check(stat.S_IMODE(info.st_mode) == (0o700 if directory else 0o600), "non-private import material")


@dataclass(repr=False)
class Profile:
    owner: WebIdentity
    password: str
    old_sessions: dict[str, tuple[str, str]]
    expired: str
    target: str
    expected_binding: dict
    bindings: dict[str, ApprovedSSHBinding]
    operations: dict[str, str]
    personal: dict | None


def host_key():
    return asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()


def approved(repo, owner, label, port):
    registry = TargetRegistry(repo)
    # TEST-NET-1 denotes a synthetic remote host. A loopback SSH endpoint
    # would instead require importguest to be a real non-root local account.
    binding = ApprovedSSHBinding("192.0.2.84", port, "importguest", f"/fixture/{label}.sock", host_key())
    approval = registry.approve(owner.user_id, label, binding)
    target = registry.claim(owner, approval)
    with repo.db() as db:
        row = registry.owned_ssh(db, owner, target)
        check(row["id"] == approval and registry.binding(row) == binding, "incorrect owner approval")
    return target, registry.view(row), binding


def operation(repo, target, device, state):
    ident = str(uuid4())
    with repo.db(write=True) as db:
        db.execute(
            """INSERT INTO central_operations
               (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,
                state,created_at,updated_at,account_scope,actor_device,origin_epoch)
               SELECT target_id,workspace_id,user_id,?,?,?,?,?,?,?,?,?,?
               FROM target_grants WHERE target_id=?""",
            (
                ident,
                str(uuid4()),
                "interaction" if state == "awaiting_confirmation" else "archive",
                secrets.token_hex(32),
                state,
                time(),
                time(),
                secrets.token_hex(32),
                device,
                str(uuid4()),
                target,
            ),
        )
        check(db.execute("SELECT changes()").fetchone()[0] == 1, "missing operation grant")
        if db.execute("PRAGMA user_version").fetchone()[0] >= 22:
            db.execute(
                "UPDATE central_operations SET executor_id=? WHERE operation_id=?", (str(uuid4()), ident)
            )
    return ident


def populate(source, version, *, personal, vault):
    repo = fixture(source, version)
    if vault:
        registry = TargetRegistry(repo)
        CredentialVault(registry, initialize_vault_key(registry, source))
    check((source / "vault-key").exists() == vault, "wrong optional vault fixture")
    admin = repo.identity("synthetic-device")
    password = secrets.token_urlsafe(24)
    encoded = hash_password(password)
    auth = WebAuth(repo, (source / "session-key").read_bytes())
    old_sessions = {}

    def issue(current_hash, seconds, *, upgrade=None):
        token, browser = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        cookie = auth.digest(token)
        claim = None
        if version >= 24:
            key = auth.digest(browser, "browser")
            with repo.db() as db:
                claim = (key, browser_version(db, key))
        device = repo.issue(
            admin.user_id, current_hash, cookie, time() + seconds, upgraded_hash=upgrade, browser=claim
        )
        old_sessions[device] = (token, browser)
        return device, cookie

    active, cookie = issue("synthetic-hash", 3600, upgrade=encoded)
    owner = repo.identity(cookie)
    check(
        owner and owner.device_id == active and verify_password(password, encoded), "Python account fixture"
    )
    target, view, binding = approved(repo, owner, "retained", 2222)
    expired, expired_digest = issue(encoded, 60)
    with repo.db(write=True) as db:
        db.execute(
            "UPDATE web_sessions SET issued_at=issued_at-900,expires_at=issued_at-60 WHERE device_id=?",
            (expired,),
        )
    check(repo.identity(expired_digest) is None and repo.identity(cookie) == owner, "expiry fixture")

    states = ["unknown", "confirmed", "rejected"]
    if version == 25:
        states.extend(PENDING)
    operations = {operation(repo, target, owner.device_id, state): state for state in states}
    with repo.db(write=True) as db:
        db.execute(
            "INSERT INTO native_interaction_claims VALUES (?, 'central', ?, ?)",
            (secrets.token_hex(32), next(iter(operations)), time()),
        )
    stored = None
    if personal:
        settings = appearance.PersonalSettings(
            theme="dark",
            chatWidth=83,
            statusFields=["model", "permission", "effort"],
            renderAllMessages=True,
            autoInteractionPopup=False,
            terminalPasteEnter=False,
            confirmSystemPaste=True,
            planStageOrder="unfinished",
            chatSwipeLeft="menu",
            sessionMenuActions=["plan", "search"],
            chatButtons=["terminal", "plan"],
        )
        with personal_db(repo.path) as db:
            appearance._store(db, owner, appearance.AppearanceView(revision=7, settings=settings))
            stored = personal_rows(db)
    check(inspect_database(repo.path) == (version, vault), "invalid source schema or vault")
    return Profile(
        owner, password, old_sessions, expired, target, view, {target: binding}, operations, stored
    )


def ledger(path):
    with StateRepository.inspect(path) as db:
        result = {row["operation_id"]: dict(row) for row in db.execute("SELECT * FROM central_operations")}
        claims = [tuple(row) for row in db.execute("SELECT * FROM native_interaction_claims")]
        attempts = [tuple(row) for row in db.execute("SELECT * FROM connection_attempts")]
    check(len(claims) == 1 and not attempts, "operation claim changed or a connection was attempted")
    return result, claims


def recovered(source, dest, data):
    before, claims = ledger(source / DB)
    after, restored_claims = ledger(dest / DB)
    check(
        before.keys() == after.keys() == data.operations.keys() and claims == restored_claims, "lost receipt"
    )
    for ident, state in data.operations.items():
        row = before[ident]
        check(row["state"] == state, "source operation changed")
        row.setdefault("executor_id", None)
        if state in PENDING:
            row["state"] = "unknown"
            row.pop("updated_at")
            after[ident].pop("updated_at")
        check(row == after[ident], "receipt changed beyond the one permitted conversion")
    with StateRepository.inspect(dest / DB) as db:
        check(not db.execute("SELECT 1 FROM web_sessions").fetchone(), "restored a browser login")
        check(not db.execute("SELECT 1 FROM devices WHERE revoked_at IS NULL").fetchone(), "live old device")
        ids = {row[0] for row in db.execute("SELECT id FROM devices WHERE revoked_at IS NOT NULL")}
        check({data.owner.device_id, data.expired} <= ids, "old devices missing from revocation evidence")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "broken imported references")
        row = TargetRegistry.owned_ssh(db, data.owner, data.target)
        check(TargetRegistry.binding(row) == data.bindings[data.target], "owner SSH binding changed")
        check(TargetRegistry.view(row) == data.expected_binding, "approval identity changed")
        check(
            db.execute(
                "SELECT role FROM target_grants WHERE target_id=? AND user_id=?",
                (data.target, data.owner.user_id),
            ).fetchone()[0]
            == "owner",
            "retained owner grant lost",
        )


def verify_rollback(rollback, name, version, source, data):
    check(isinstance(name, str) and re.fullmatch(r"central-[0-9]+", name), "backup must be a basename")
    archive = rollback / "backups" / name
    for path in (rollback, archive.parent, archive):
        private(path, directory=True)
    for path in (rollback / RECOVERY, archive / DB, archive / MANIFEST, archive / ENVELOPE):
        private(path)
    check(set(archive.parent.iterdir()) == {archive}, "unexpected rollback backups")
    check({p.name for p in archive.iterdir()} == {DB, MANIFEST, ENVELOPE}, "Python rollback inventory")
    with untouched(rollback):
        check(verify_backup(archive, rollback / RECOVERY) == version, "unusable Python rollback")
        check(ledger(archive / DB) == ledger(source / DB), "rollback changed operation evidence")
        with StateRepository.inspect(archive / DB) as db:
            row = db.execute("SELECT password_hash FROM users WHERE id=?", (data.owner.user_id,)).fetchone()
            check(row and verify_password(data.password, row[0]), "rollback account unavailable")
            devices = {row[0] for row in db.execute("SELECT device_id FROM web_sessions")}
            check({data.expired, data.owner.device_id} <= devices, "rollback was taken after isolation")
        with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as scratch:
            restored = Path(scratch) / "python"
            stage_restore(archive, restored, rollback / RECOVERY, upgrade_schema=True)
            recovered(source, restored, data)
            for key in ("session-key", "vault-key"):
                check((source / key).exists() == (restored / key).exists(), "rollback key inventory")
                if (source / key).exists():
                    check(
                        (source / key).read_bytes() == (restored / key).read_bytes(), "rollback key changed"
                    )


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "duplicate import report field")
    return result


def run_import(binary, source, dest, *, reject=False):
    siblings = set(source.parent.iterdir())
    existed = os.path.lexists(dest)
    prior = inventory(dest) if existed else None
    with untouched(source):
        result = subprocess.run(
            [binary, "import-python", "--data-dir", source, "--restore-dir", dest],
            cwd=source.parent,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            umask=0o077,
            timeout=60,
        )
    for secret in (
        b"private-fixture",
        b"synthetic-hash",
        b"synthetic-device",
        b"$argon2",
        os.fsencode(source.parent),
    ):
        check(secret not in result.stdout + result.stderr, "private source data in import output")
    if reject:
        check(
            result.returncode == 1 and not result.stdout and result.stderr,
            f"expected clean refusal for {source.name} to {dest.name}",
        )
        check(set(source.parent.iterdir()) == siblings, "failed import left staging files")
        check(inventory(dest) == prior if existed else not os.path.lexists(dest), "destination changed")
        return
    check(result.returncode == 0 and not result.stderr, f"import-python failed for {source.name}")
    check(set(source.parent.iterdir()) == siblings | {dest}, "unexpected import output")
    check(len(result.stdout.splitlines()) == 1, "expected one import report")
    return json.loads(result.stdout, object_pairs_hook=unique)


def validate(source, dest, version, data, report):
    check(isinstance(report, dict), "missing import report")
    check(type(report["sourceSchema"]) is int and report["sourceSchema"] == version, "source version")
    check(type(report["schema"]) is int and report["schema"] == 25, "destination version")
    check(report["personalCopied"] is (data.personal is not None), "incorrect personal copy flag")
    check(report["authorization"] == "isolated" and report["conflicts"] == [], "released or conflicted")
    check(
        report["changes"] == ZERO and all(type(v) is int for v in report["changes"].values()),
        "expected five zero authorization counts",
    )
    private(dest, directory=True)
    for name in (DB, PERSONAL, "vault-key", "session-key", MARKER, RECOVERY, IMPORT):
        private(dest / name)
        check((dest / name).stat().st_size > 0, "empty installation material")
    session, vault, recovery = [(dest / name).read_bytes() for name in ("session-key", "vault-key", RECOVERY)]
    check(
        all(len(k) == 32 for k in (session, vault, recovery)) and len({session, vault, recovery}) == 3,
        "invalid installation keys",
    )
    check((source / "session-key").read_bytes() == session, "different recovery identity")
    if (source / "vault-key").exists():
        check((source / "vault-key").read_bytes() == vault, "original vault replaced")
    check((dest / MARKER).read_bytes() == digest(session, "isolation", MARKER).encode(), "Rust marker")
    check(inspect_restore(dest) == {"authorization": "isolated"}, "missing quarantine")
    check(inspect_database(dest / DB) == (25, True), "invalid imported database")
    verify_vault_key(dest / DB, dest)
    with closing(sqlite3.connect((dest / PERSONAL).as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        check(db.execute("PRAGMA user_version").fetchone() == (8,), "personal schema")
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "damaged personal store")
        copied = personal_rows(db)
        check(
            copied == data.personal if data.personal is not None else not any(copied.values()),
            "personal data lost or invented",
        )
    recovered(source, dest, data)
    verify_rollback(dest / ROLLBACK, report["backup"], version, source, data)
    check(
        reconcile(dest, source / DB) == dict(authorization="isolated", conflicts=[], changes=ZERO),
        "Python authorization preview differs",
    )


def configuration(root, dest, data):
    probe = root / ("tls-" + dest.name)
    probe.mkdir(mode=0o700)
    certificate(probe)
    port = free_port()
    check(port > 10000, "expected an ephemeral loopback port")
    config = probe / "server.toml"
    # Trust the original fixture pins independently of the candidate's DB.
    (probe / "fixture-pins").write_text(
        "".join(f"[{b.address}]:{b.port} {b.host_public_key}\n" for b in data.bindings.values())
    )
    config.write_text(
        f"port={port}\nconfig_dir={json.dumps(str(dest))}\ntls_cert='tls.crt'\ntls_key='tls.key'\n"
        "ssh_known_hosts='fixture-pins'\n"
    )
    return config, port


def login(browser, data):
    version = browser.get("auth/session").json()["loginVersion"]
    response = browser.post(
        "auth/login",
        headers={"X-RC-Login": version},
        json={"username": data.owner.username, "password": data.password},
    )
    check(response.status_code == 200, "imported Python account did not authenticate")
    current = browser.get("auth/session").json()
    check(current["authenticated"] and not current["mustChangePassword"], "recovered login unavailable")
    check(
        current["user"]["id"] == data.owner.user_id and current["workspace"]["id"] == data.owner.workspace_id,
        "login resolved to another owner",
    )
    check(current["deviceId"] not in (data.owner.device_id, data.expired), "old device reused")
    browser.headers["X-RC-Device"] = current["deviceId"]


def exercise_web(binary, config, port, dest, data, *, removed=None):
    original = ledger(dest / DB)
    with start(binary, config) as initial:
        check(initial is None, "new administrator bootstrapped")
        for device, (token, browser) in data.old_sessions.items():
            with client(config.parent, port) as old:
                old.headers["X-RC-Device"] = device
                old.cookies.set(f"__Host-rc-login-{port}", token)
                old.cookies.set(f"__Host-rc-browser-{port}", browser)
                check(old.get("targets").status_code == 401, "old device remained authorized")
                check(old.get("auth/session").json()["authenticated"] is False, "old browser still logged in")
        with client(config.parent, port) as fresh:
            login(fresh, data)
            granted = fresh.get("targets")
            check(granted.status_code == 200, "owner target list unavailable")
            targets = {item["id"]: item["role"] for item in granted.json()["items"]}
            check(targets.get(data.target) == "owner", "missing owner grant after release")
            status = fresh.get(f"targets/{data.target}/status")
            check(status.status_code == 200 and status.json()["state"] == "offline", "unexpected SSH state")
            check(status.json()["binding"] == data.expected_binding, "Web SSH approval differs from Python")
            if removed:
                check(
                    removed not in targets and fresh.get(f"targets/{removed}/status").status_code == 404,
                    "revoked target still accessible",
                )
            if data.personal:
                view = fresh.get("appearance").json()
                check(
                    view["revision"] == 7
                    and view["settings"]["theme"] == "dark"
                    and view["settings"]["planStageOrder"] == "unfinished",
                    "personal settings lost",
                )
            # Read receipts only. No connection or native write is requested.
            for ident, previous in data.operations.items():
                if previous not in (*PENDING, "unknown"):
                    continue
                url = f"targets/{data.target}/operations/{ident}"
                receipt = fresh.get(url)
                check(receipt.status_code == 200, f"offline receipt unavailable (HTTP {receipt.status_code})")
                check("x-rc-stub" not in receipt.headers, "placeholder receipt")
                row = receipt.json()
                check(
                    row["operationId"] == ident
                    and row["targetId"] == data.target
                    and row["state"] == "unknown"
                    and row["threadId"] is None,
                    "unknown action reclassified or thread identity exposed",
                )
                if previous == "unknown":
                    # Keep the same owner, device, operation and target. Only the
                    # externally trusted Ed25519 key changes for this one read.
                    pins = config.parent / "fixture-pins"
                    saved = pins.read_text()
                    try:
                        pins.write_text(saved.replace(data.bindings[data.target].host_public_key, host_key()))
                        check(fresh.get(url).status_code == 403, "receipt exposed after host pin mismatch")
                    finally:
                        pins.write_text(saved)
                    restored = fresh.get(url)
                    check(
                        restored.status_code == 200 and restored.json() == row,
                        "receipt changed after host pin restored",
                    )
    check(ledger(dest / DB) == original, "delivery replay or receipt mutation on startup")
    with StateRepository.inspect(dest / DB) as db:
        check(
            not db.execute(
                "SELECT 1 FROM devices WHERE id IN (?,?) AND revoked_at IS NULL",
                (data.owner.device_id, data.expired),
            ).fetchone(),
            "old device revived after login",
        )


def release(binary, root, source, dest, data, *, removed=None):
    config, port = configuration(root, dest, data)
    blocked = subprocess.run(
        [binary, "-c", config, "--check"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=20,
        umask=0o077,
    )
    check(blocked.returncode == 1 and b"isolated" in blocked.stderr.lower(), "quarantine bypass")
    with untouched(source), untouched(dest / ROLLBACK):
        expected = reconcile(dest, source / DB)
        counts = ZERO if removed is None else dict.fromkeys(CHANGES, 1)
        check(expected == dict(authorization="isolated", conflicts=[], changes=counts), "revocation fixture")
        check(reconcile_cli(binary, source, dest) == expected, "Rust authorization preview differs")
        check(inspect_restore(dest) == {"authorization": "isolated"}, "preview activated installation")
        report = reconcile_cli(binary, source, dest, apply=True)
        check(report == expected | {"authorization": "released"}, "wrong release decision")
        check(inspect_restore(dest) == {"authorization": "released"}, "release not persisted")
        check(
            reconcile(dest, source / DB) == dict(authorization="released", conflicts=[], changes=ZERO),
            "residual authorization differences",
        )
        reconcile_cli(binary, source, dest, apply=True, error=True)
        recovered(source, dest, data)
        exercise_web(binary, config, port, dest, data, removed=removed)
        if "submitting" in data.operations.values():
            exercise_web(binary, config, port, dest, data, removed=removed)


def change_imported_row(binary, staged, source, case):
    """Change one display preference or label without changing schema or authorizations."""
    # Prove this exact copy is eligible for preview before changing its contents.
    clean = reconcile_cli(binary, source, staged)
    check(clean == dict(authorization="isolated", conflicts=[], changes=ZERO), f"invalid control for {case}")
    if case == "changed-personal":
        name, version = PERSONAL, 8
        update = "UPDATE plan_preferences SET stage_order='forward' WHERE stage_order='unfinished'"
    else:
        name, version = DB, 25
        update = "UPDATE targets SET label='Changed' WHERE label='Fixture'"
    path = staged / name
    before = sha256(path.read_bytes()).digest()
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        schema = "SELECT * FROM sqlite_schema ORDER BY type,name"
        layout = db.execute(schema).fetchall()
        check(db.execute("PRAGMA user_version").fetchone() == (version,), f"unexpected schema for {case}")
        with db:
            check(db.execute(update).rowcount == 1, f"expected a single changed row for {case}")
        check(db.execute("PRAGMA user_version").fetchone() == (version,), f"version changed for {case}")
        check(db.execute(schema).fetchall() == layout, f"schema changed for {case}")
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], f"damaged database for {case}")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), f"broken references for {case}")
    check(sha256(path.read_bytes()).digest() != before, f"unchanged database for {case}")
    check(reconcile(staged, source / DB) == clean, f"unexpected authorization differences for {case}")


def invalid_pairs(binary, root, source, dest):
    """Only an intact import with its original authority can be released."""
    other = shutil.copytree(source, root / "different-identity")
    (other / "session-key").write_bytes(secrets.token_bytes(32))
    for case in (
        "wrong-authority",
        "missing-marker",
        "changed-marker",
        "changed-personal",
        "changed-central",
    ):
        staged = shutil.copytree(dest, root / case)
        marker = staged / IMPORT
        if case == "missing-marker":
            marker.unlink()
        elif case == "changed-marker":
            marker.write_bytes(secrets.token_bytes(marker.stat().st_size))
        elif case in ("changed-personal", "changed-central"):
            with untouched(marker):
                change_imported_row(binary, staged, source, case)
        authority = other if case == "wrong-authority" else source
        with (
            untouched(authority),
            untouched(staged / DB),
            untouched(staged / PERSONAL),
            untouched(staged / ROLLBACK),
            untouched(marker) if marker.exists() else nullcontext(),
        ):
            for apply in (False, True):
                try:
                    reconcile_cli(binary, authority, staged, apply=apply, error=True)
                except AssertionError as error:
                    mode = "--apply" if apply else "preview"
                    raise AssertionError(f"{case} {mode} failed the refusal contract") from error
                check(inspect_restore(staged) == {"authorization": "isolated"}, f"released {case}")


def supported(binary, root):
    for version in range(21, 26):
        source, dest = root / f"source-{version}", root / f"imported-{version}"
        data = populate(source, version, personal=version != 21, vault=version >= 23)
        with untouched(source):
            report = run_import(binary, source, dest)
            validate(source, dest, version, data, report)
            run_import(binary, source, dest, reject=True)
            if version == 25:
                with untouched(dest):
                    invalid_pairs(binary, root, source, dest)
            release(binary, root, source, dest, data)
        run_import(binary, dest, root / "not-python", reject=True)
        print(f"PASS Python schema {version} import, rollback, explicit release and HTTPS", flush=True)


def authorities(root):
    """Prepare all three snapshots before giving any of them to the candidate."""
    source = root / "before-revocation"
    data = populate(source, 25, personal=False, vault=False)
    repo = StateRepository(source / DB)
    removed, approval, binding = approved(repo, data.owner, "withdrawn", 2223)
    data.bindings[removed] = binding
    disabled = repo.create_user("disabled-member", hash_password(secrets.token_urlsafe(24)))["id"]
    departed = repo.create_user("departing-member", hash_password(secrets.token_urlsafe(24)))["id"]
    current = shutil.copytree(source, root / "later-authority")
    later = StateRepository(current / DB)
    TargetRegistry(later).revoke(approval["id"])
    later.set_enabled(disabled, False)
    with later.db(write=True) as db:
        db.execute("UPDATE users SET enabled=0,departed_at=700.375 WHERE id=?", (departed,))
        db.execute("INSERT INTO revocations VALUES('departure',?,700.375)", (departed,))
    conflict = shutil.copytree(current, root / "outcome-conflict")
    with StateRepository(conflict / DB).db(write=True) as db:
        db.execute("UPDATE central_operations SET state='confirmed' WHERE state='submitting'")
    return source, current, conflict, data, removed, disabled, departed


def withdrawals(binary, root):
    source, current, conflict, data, removed, disabled, departed = authorities(root)
    dest = root / "revoked"
    with untouched(source), untouched(current), untouched(conflict):
        validate(source, dest, 25, data, run_import(binary, source, dest))
        expected = reconcile(dest, conflict / DB)
        check(expected["conflicts"] == ["central_operations"], "missing outcome conflict")
        for apply in (False, True):
            with untouched(dest / DB):
                check(
                    reconcile_cli(binary, conflict, dest, apply=apply) == expected,
                    "changed delivery outcome failed to block release",
                )
            check(inspect_restore(dest) == {"authorization": "isolated"}, "conflict released installation")
        release(binary, root, current, dest, data, removed=removed)
        with StateRepository.inspect(dest / DB) as db:
            check(
                db.execute("SELECT enabled FROM users WHERE id=?", (disabled,)).fetchone()[0] == 0,
                "disabled user reactivated",
            )
            check(
                tuple(db.execute("SELECT enabled,departed_at FROM users WHERE id=?", (departed,)).fetchone())
                == (0, 700.375),
                "departure lost",
            )
            check(
                db.execute("SELECT status FROM targets WHERE id=?", (removed,)).fetchone()[0] == "disabled",
                "withdrawn target active",
            )
            binding = db.execute("SELECT enabled FROM approved_bindings WHERE target_id=?", (removed,))
            check(binding.fetchone()[0] == 0, "withdrawn binding active")
            check(
                not db.execute("SELECT 1 FROM target_grants WHERE target_id=?", (removed,)).fetchone(),
                "withdrawn grant retained",
            )
            check(
                db.execute(
                    "SELECT revoked FROM revocations WHERE kind='departure' AND object_id=?", (departed,)
                ).fetchone()[0]
                == 700.375,
                "revocation watermark lost",
            )


def refusals(binary, root):
    dest = root / "must-not-exist"
    for version in range(21, 25):
        base = root / f"old-{version}"
        data = populate(base, version, personal=False, vault=version >= 23)
        for state in PENDING:
            source = shutil.copytree(base, root / f"{state}-{version}")
            operation(StateRepository(source / DB), data.target, data.owner.device_id, state)
            run_import(binary, source, dest, reject=True)

    stopped = root / "stopped"
    populate(stopped, 25, personal=True, vault=True)
    with instance_locks(stopped / DB):
        run_import(binary, stopped, dest, reject=True)
    for target in (stopped, stopped / "nested"):
        run_import(binary, stopped, target, reject=True)
    dest.symlink_to(root / "dangling")
    run_import(binary, stopped, dest, reject=True)
    dest.unlink()
    alias = root / "source-link"
    alias.symlink_to(stopped, target_is_directory=True)
    with untouched(stopped):
        run_import(binary, alias, dest, reject=True)
    for version in (20, 26):
        invalid = root / f"unsupported-{version}"
        fixture(invalid, min(25, version))
        if version == 26:
            with StateRepository(invalid / DB).db(write=True) as db:
                db.execute("PRAGMA user_version=26")
        run_import(binary, invalid, dest, reject=True)
    for case in ("isolated", "stale-grant", "bad-vault", "missing-key", "personal-link", "public"):
        invalid = shutil.copytree(stopped, root / case)
        repo = StateRepository(invalid / DB)
        if case == "isolated":
            with repo.db(write=True) as db:
                quarantine(db, "previous")
        elif case == "stale-grant":
            member = repo.create_user("former-owner", hash_password(secrets.token_urlsafe(24)))["id"]
            repo.add_placeholder(member, "stale")
            repo.set_enabled(member, False)
        elif case == "bad-vault":
            (invalid / "vault-key").write_bytes(secrets.token_bytes(32))
        elif case == "missing-key":
            (invalid / "session-key").unlink()
        elif case == "personal-link":
            (invalid / PERSONAL).unlink()
            (invalid / PERSONAL).symlink_to(invalid / DB)
        else:
            (invalid / DB).chmod(0o644)
        run_import(binary, invalid, dest, reject=True)
    check(not os.path.lexists(dest), "partial destination")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    os.umask(0o077)
    check(
        os.geteuid() == os.getuid() != 0 and {name for _, name in socket.if_nameindex()} == {"lo"},
        "use a non-root network-none builder or isolated bwrap",
    )
    with isolated() as root:
        supported(binary, root)
        withdrawals(binary, root)
        refusals(binary, root)
        finish()
    print("PASS offline Python import, authority changes, no delivery replay and refusals")
