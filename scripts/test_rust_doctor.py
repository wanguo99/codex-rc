"""F24-030/031/032/050. CLI health without modifying or replacing service state."""

import argparse
from contextlib import closing
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
from shutil import copytree
import socket
import sqlite3
import subprocess
import tempfile
from time import monotonic

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from rust_cli import free_port, start
from rust_diff import check, private_environment
from test_rust_installed import DB, invalid, profile, snapshot


def run(binary, *flags, error="", **env):
    response = subprocess.run(
        [binary, *flags],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=8,
        env={**os.environ, **env},
    )
    check((response.returncode != 0) == bool(error), "unexpected CLI exit")
    if error:
        check(not response.stdout, "failed diagnosis produced a success summary")
        check(
            response.stderr.decode().strip() == f"Error: Configuration requires attention: {error}",
            "unsanitized diagnostic",
        )
    else:
        check(not response.stderr, "unexpected stderr")
    return response.stdout.decode().splitlines()


def inspect(binary, state, *, live=False, ready=False, vault=True, error="", **env):
    before = snapshot(state) if not live else None
    lines = run(binary, "--data-dir", state, "doctor", error=error, **env)
    if before is not None:
        check(snapshot(state) == before, "diagnosis modified state")
    if error:
        return
    for line in [
        "Private configuration and TLS: valid",
        "Database: schema 25",
        "Frontend: built",
        "Vault: key available" if vault else "Vault: not initialized",
        "Web service: live" if live else "Web service: unavailable",
        "Service readiness: ready" if ready else "Service readiness: not ready",
    ]:
        check(line in lines, ("missing diagnosis", line))
    check(
        any("Configured targets: 0. SSH connections were not opened." in line for line in lines),
        "target summary",
    )


def exercise(binary, root):
    state = root / "isolated-doctor"
    check(run(binary, "--data-dir", state, "--version") == ["codex-rc 0.0.4"], "version")
    check(not state.exists(), "version created a directory")
    run(binary, "--data-dir", state, "doctor", error="database or vault")
    check(not state.exists(), "doctor initialized state")
    port = free_port()
    config = profile(root / "bootstrap.toml", port, state.name)
    state.mkdir(mode=0o700)
    profile(state / "central.toml", port)
    with start(binary, config) as initial:
        check(bool(initial), "missing initial admin")
        with socket.socket() as trap:
            trap.bind(("127.0.0.1", 0))
            trap.listen()
            trap.setblocking(False)
            proxy = f"http://127.0.0.1:{trap.getsockname()[1]}"
            inspect(
                binary, state, live=True, ready=True, HTTPS_PROXY=proxy, https_proxy=proxy, ALL_PROXY=proxy
            )
            try:
                conn, _ = trap.accept()
            except BlockingIOError:
                pass
            else:
                conn.close()
                raise AssertionError("doctor used a proxy")
        with closing(sqlite3.connect(state / DB)) as db:
            db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
            try:
                with db:
                    db.execute("UPDATE users SET enabled=0")
                inspect(binary, state, live=True)
            finally:
                with db:
                    db.execute("UPDATE users SET enabled=1")
    inspect(binary, state)
    inspect(binary, state, error="settings", CODEX_RC_MODE="local")
    # Accept a TCP connection without a TLS handshake. Both probes must have
    # their own deadline and must not multiply it by running sequentially.
    with socket.socket() as stalled:
        stalled.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        stalled.bind(("127.0.0.1", port))
        stalled.listen()
        started = monotonic()
        inspect(binary, state)
        elapsed = monotonic() - started
        check(2.8 <= elapsed < 5.5, ("bounded concurrent probes", elapsed))
        stalled.settimeout(0.2)
        for _ in range(2):
            stalled.accept()[0].close()

    for label, sql in (
        ("earlier", "PRAGMA user_version=24"),
        ("foreign", "PRAGMA application_id=1"),
        ("future", "PRAGMA user_version=26"),
        ("fk", "UPDATE memberships SET workspace_id='missing'"),
        ("pending", "UPDATE vault_manifest SET pending=2"),
    ):
        copy = copytree(state, root / label)
        with closing(sqlite3.connect(copy / DB)) as db, db:
            db.execute(sql)
        inspect(binary, copy, error="database or vault")
        invalid(binary, copy, label)
    for name in ("session-key", "vault-key", DB, "tls.key"):
        copy = copytree(state, root / ("damaged-" + name))
        (copy / name).write_bytes(os.urandom(32))
        inspect(binary, copy, error="TLS" if name == "tls.key" else "database or vault")
    for days in (-10, 10):
        copy = copytree(state, root / f"cert-{days}")
        key = serialization.load_pem_private_key((copy / "tls.key").read_bytes(), password=None)
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "fixture.invalid")])
        when = datetime.now(UTC) + timedelta(days=days)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(1)
            .not_valid_before(when)
            .not_valid_after(when + timedelta(days=1))
            .sign(key, hashes.SHA256())
        )
        (copy / "tls.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        inspect(binary, copy, error="TLS")
    empty = copytree(state, root / "no-vault")
    with closing(sqlite3.connect(empty / DB)) as db, db:
        db.execute("DELETE FROM vault_metadata")
    (empty / "vault-key").unlink()
    inspect(binary, empty, vault=False)
    invalid(binary, empty, "uninitialized vault")
    run(binary, "--data-dir", empty, "init-vault")
    inspect(binary, empty)
    print("PASS version, offline state, vault, TLS, health, deadlines and unchanged rejected profiles")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        exercise(args.binary.resolve(strict=True), Path(tmp))
