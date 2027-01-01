"""P0-03A. Linux black-box startup checks on fresh, disposable Rust state only."""

import argparse
from contextlib import closing
from datetime import UTC, datetime, timedelta
import hashlib
from ipaddress import ip_address
import os
from pathlib import Path
import pty
import secrets
import shutil
import signal
import socket
import sqlite3
import ssl
import subprocess
import tempfile
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes
import httpx

from codex_rc.recovery import quarantine
from codex_rc.server.repository import APPLICATION_ID, SCHEMA_VERSION
from rust_cli import free_port, start
from rust_diff import check, private_environment

DB = "central.sqlite3"
STAMP = "rust-preview-v1"
MATERIAL = (STAMP, "session-key", "vault-key", "tls.key", "tls.crt", "central.toml")


def profile(path, port, directory=None):
    path.write_text(f"port={port}\n" + (f"config_dir='{directory}'\n" if directory else ""))
    path.chmod(0o600)
    return path


def rejected(binary, *args, tty="", message=b"", label="startup"):
    # Redirections are independent. Never inherit the caller's terminal.
    master, slave = pty.openpty()
    try:
        result = subprocess.run(
            [binary, *args],
            stdin=slave if "i" in tty else subprocess.DEVNULL,
            stdout=slave if "o" in tty else subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=8,
        )
    finally:
        os.close(slave)
        os.close(master)
    check(result.returncode > 0 and message in result.stderr, "expected refusal for " + label)
    check(b"Initial admin password" not in (result.stdout or b"") + result.stderr, "unexpected password")


def first_run(binary, root, port):
    state = root / "state"
    config = profile(root / "bootstrap.toml", port, state.name)
    rejected(binary, "--check", "-c", config)
    for tty in ("", "i", "o"):
        rejected(binary, "-c", config, tty=tty, message=b"interactive")
        check(not state.exists(), "noninteractive setup wrote state")
    unknown = root / "unrecognized"
    unknown.mkdir(mode=0o700)
    profile(unknown / "central.toml", port)
    orphan = unknown / "residual"
    orphan.write_bytes(secrets.token_bytes(32))
    orphan.chmod(0o600)
    before = snapshot(unknown)
    rejected(binary, "--data-dir", unknown, tty="io")
    check(snapshot(unknown) == before, "unrecognized directory modified")
    print("PASS first-run terminal and unknown-state rejection")
    state.mkdir(mode=0o700)
    profile(state / "central.toml", port)
    return state, config


def snapshot(state):
    result = {}
    for entry in state.iterdir():
        info = entry.lstat()
        data = entry.readlink() if entry.is_symlink() else hashlib.sha256(entry.read_bytes()).digest()
        result[entry.name] = (info.st_mode, info.st_ino, info.st_mtime_ns, data)
    return result


def entries(state, port, index):
    tls = ssl.create_default_context(cafile=str(state / "tls.crt"))
    with httpx.Client(
        base_url=f"https://127.0.0.1:{port}",
        verify=tls,
        trust_env=False,
        headers={"Accept-Encoding": "identity"},
        timeout=5,
    ) as client:
        pages = [client.get(path) for path in ("/", "/login")]
        for page in pages:
            check(
                page.status_code == 200 and page.headers["content-type"].startswith("text/html"), "entry page"
            )
            check(
                b"<title>Codex RC</title>" in page.content and b"data-codex-startup" in page.content,
                "embedded workbench",
            )
        check(pages[0].content == pages[1].content, "different entry pages")
        if index is not None:
            check(pages[0].content == index, "different static build")
        return pages[0].content


def lock_checks(binary, root, port):
    alternate = free_port()
    duplicate = profile(root / "second.toml", alternate, "state")
    rejected(binary, "-c", duplicate, message=b"already in use")
    # The duplicate must release its socket even though acquiring the state lock failed.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", alternate))
    conflict = profile(root / "conflict.toml", port, "unbound")
    rejected(binary, "-c", conflict, tty="io", message=b"Cannot bind HTTPS port")
    check(not (root / "unbound").exists(), "binding conflict created state")
    print("PASS Linux single-instance lock, port conflict and listener release")


def inspect(binary, state):
    before = snapshot(state)
    result = subprocess.run(
        [binary, "--check", "--data-dir", state], stdin=subprocess.DEVNULL, capture_output=True, timeout=8
    )
    check(
        result.returncode == 0 and b"Initial admin password" not in result.stdout + result.stderr,
        "installed check",
    )
    check(snapshot(state) == before, "check wrote state")
    return result.stdout


def restart(binary, state, port, index):
    # An installed service must run without either terminal. Verify its TLS endpoint
    # before asking only this test process to shut down.
    with subprocess.Popen(
        [binary, "--data-dir", state],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as child:
        try:
            deadline = time.monotonic() + 20
            while True:
                check(child.poll() is None and time.monotonic() < deadline, "installed startup")
                try:
                    entries(state, port, index)
                    break
                except httpx.ConnectError:
                    time.sleep(0.05)
        finally:
            if child.poll() is None:
                child.send_signal(signal.SIGINT)
            try:
                out, err = child.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise
        check(child.returncode == 0 and b"Initial admin password" not in out + err, "noninteractive restart")
        return out


def installation(binary, root, dist):
    port = free_port()
    state, config = first_run(binary, root, port)
    expected = (dist / "index.html").read_bytes() if dist else None
    with start(binary, config) as initial:
        check(bool(initial), "missing bootstrap password")
        lock_checks(binary, root, port)
        index = entries(state, port, expected)
    check(
        not any((state / name).exists() for name in (".rust-init-v1", ".rust-ready-v1")), "unfinished setup"
    )
    before = snapshot(state)
    check(all(before[name][0] & 0o077 == 0 for name in MATERIAL), "nonprivate material")
    with closing(sqlite3.connect((state / DB).as_uri() + "?mode=ro", uri=True)) as db:
        check(db.execute("PRAGMA application_id").fetchone() == (APPLICATION_ID,), "application id")
        check(db.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,), "schema")
        check(
            db.execute("SELECT username,must_change_password,platform_role FROM users").fetchall()
            == [("admin", 1, "admin")],
            "bootstrap account",
        )
    cert = x509.load_pem_x509_certificate((state / "tls.crt").read_bytes())
    cert.verify_directly_issued_by(cert)
    names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    check(
        names.get_values_for_type(x509.DNSName) == ["localhost"]
        and names.get_values_for_type(x509.IPAddress) == [ip_address("127.0.0.1")],
        "loopback SAN",
    )
    fingerprint = cert.fingerprint(hashes.SHA256()).hex().encode()
    check(fingerprint in inspect(binary, state), "certificate fingerprint")
    check(fingerprint in restart(binary, state, port, index), "changed certificate")
    after = snapshot(state)
    check(all(before[name] == after[name] for name in MATERIAL), "replaced material")
    check(before[DB][-1] == after[DB][-1], "changed installed database")
    print("PASS schema, initial owner, trusted HTTPS entries, SAN, fingerprint and noninteractive restart")
    check(cert.not_valid_before_utc <= datetime.now(UTC) < cert.not_valid_after_utc, "certificate validity")
    check(
        timedelta(days=364) <= cert.not_valid_after_utc - cert.not_valid_before_utc <= timedelta(days=366),
        "certificate lifetime",
    )
    print("PASS one-year self-signed certificate")
    return state


def invalid(binary, state, label, *, interactive=False):
    before = snapshot(state)
    probes = [(["--check"], ""), ([], "")]
    if interactive:
        probes.append(([], "io"))
    for options, tty in probes:
        rejected(binary, "--data-dir", state, *options, label=label, tty=tty)
        check(snapshot(state) == before, "state changed on refusal: " + label)


def mutations(binary, root, installed):
    def copy(label):
        return shutil.copytree(installed, root / label)

    for label, sql in (
        ("foreign", "PRAGMA application_id=123"),
        ("future", f"PRAGMA user_version={SCHEMA_VERSION + 1}"),
        ("old", f"PRAGMA user_version={SCHEMA_VERSION - 1}"),
        ("missing-vault", "DELETE FROM vault_metadata"),
        ("missing-table", "DROP TABLE prompt_library"),
        ("invalid-auth", "ALTER TABLE web_sessions RENAME COLUMN expires_at TO missing"),
        ("invalid-registry", "ALTER TABLE targets RENAME COLUMN config_revision TO missing"),
        ("invalid-journal", "ALTER TABLE central_operations RENAME COLUMN actor_device TO missing"),
        ("pending-vault", "UPDATE vault_manifest SET pending=2"),
    ):
        state = copy(label)
        with closing(sqlite3.connect(state / DB)) as db, db:
            db.execute(sql)
        invalid(binary, state, label)
    damaged = copy("truncated")
    with (damaged / DB).open("r+b") as output:
        output.truncate(512)
    invalid(binary, damaged, "truncated database")
    for name in ("session-key", "vault-key", STAMP, "tls.key", "tls.crt"):
        for case in ("missing", "mismatch", "permissions", "symlink", "hardlink"):
            state = copy(case + "-" + name)
            path = state / name
            if case == "missing":
                path.unlink()
            elif case == "mismatch":
                path.write_bytes(secrets.token_bytes(path.stat().st_size))
            elif case == "permissions":
                path.chmod(0o640)
            else:
                target = path.rename(root / ("alias-" + state.name))
                if case == "symlink":
                    path.symlink_to(target)
                else:
                    path.hardlink_to(target)
            invalid(binary, state, case + " " + name, interactive=name == STAMP)
    print("PASS wrong application, schema, credentials, state marker, permissions and file links")
    for name in (".portable-init", ".rust-init-v1", ".rust-ready-v1"):
        state = copy("conflicting" + name)
        marker = state / name
        marker.write_bytes(b"codex-rc-portable-v1\n" if name == ".portable-init" else b"invalid\n")
        marker.chmod(0o600)
        invalid(binary, state, name, interactive=True)
    state = copy("quarantined")
    with closing(sqlite3.connect(state / DB)) as db, db:
        quarantine(db, "fixture")
    invalid(binary, state, "isolated", interactive=True)
    with closing(sqlite3.connect(state / DB)) as db, db:
        db.execute("UPDATE restore_checkpoint SET state='released'")
    inspect(binary, state)
    with closing(sqlite3.connect(state / DB)) as db, db:
        db.execute("DELETE FROM restore_checkpoint")
    invalid(binary, state, "malformed checkpoint")
    print("PASS unfinished markers, quarantine, release and malformed checkpoint")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args()
    binary = args.binary.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        state = installation(binary, Path(tmp), args.dist)
        mutations(binary, Path(tmp), state)
