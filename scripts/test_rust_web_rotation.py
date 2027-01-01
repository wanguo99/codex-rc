"""F24-057. Rotate only synthetic Web credentials in a disposable Rust profile."""

import argparse
from contextlib import ExitStack, closing
import hashlib
import hmac
from pathlib import Path
import secrets
from shutil import copytree
import signal
import sqlite3
import ssl
import subprocess
from time import monotonic, sleep

import httpx

from codex_rc.server.backup import verify_backup
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.session_keys import active, rotate
from rust_cli import free_port, start
from rust_contract import finish, sync_response
from test_rust_backup_keys import seal, stage_copy, verify
from test_rust_doctor import inspect as doctor
from test_rust_installed import DB, inspect, invalid, profile, snapshot
from test_rust_key_status import check, command, isolated

ROTATE = "rotate-web-sessions"


def run(binary, path, expected, revoked=None):
    result = command(
        binary, ROTATE, "--database", path, "--from-version", str(expected), ok=revoked is not None
    )
    if revoked is not None:
        check(result == {"version": expected + 1, "revokedDevices": revoked}, "rotation summary")


def client(state, port):
    origin = f"https://127.0.0.1:{port}"
    return httpx.Client(
        base_url=f"{origin}/api/v2/",
        headers={"Origin": origin},
        trust_env=False,
        verify=ssl.create_default_context(cafile=str(state / "tls.crt")),
        limits=httpx.Limits(max_keepalive_connections=0),
        timeout=15,
        event_hooks={"response": [sync_response]},
    )


def login(browser, password, *, initial=None):
    browser.headers.pop("X-RC-Device", None)
    version = browser.get("auth/session").json()["loginVersion"]
    result = browser.post(
        "auth/login",
        headers={"X-RC-Login": version},
        json={"username": "admin", "password": initial or password},
    )
    check(result.status_code == 200, "login")
    if initial:
        session = browser.get("auth/session").json()
        check(session["mustChangePassword"], "initial administrator")
        result = browser.post(
            "auth/password",
            headers={"X-RC-Device": session["deviceId"]},
            json={"currentPassword": initial, "newPassword": password},
        )
        check(result.status_code == 200, "initial password replacement")
    browser.headers["X-RC-Device"] = browser.get("auth/session").json()["deviceId"]
    check(browser.get("targets").status_code == 200, "authenticated read")


def digest(key, purpose, value):
    return hmac.digest(key, f"codex-rc:central:{purpose}:{value}".encode(), "sha256").hex()


def check_login(path, port, browser, expected):
    root = (path.parent / "session-key").read_bytes()
    with StateRepository.inspect(path) as db:
        version, key = active(db, root)
        check(version == expected and (key == root) == (expected == 1), "Python session unwrap")
        row = db.execute(
            """SELECT s.digest,b.browser FROM web_sessions s JOIN browser_logins b USING(device_id)
               WHERE s.device_id=?""",
            (browser.headers["X-RC-Device"],),
        ).fetchone()
        check(row is not None, "missing fresh session")
        for purpose, column, cookie in (("session", "digest", "login"), ("browser", "browser", "browser")):
            value = browser.cookies[f"__Host-rc-{cookie}-{port}"]
            check(row[column] == digest(key, purpose, value), "WebAuth digest mismatch")
    return key


def revoked(browser, port, key):
    check(browser.get("targets").status_code == 401, "old device still authenticated")
    response = browser.get("auth/session").json()
    check(not response["authenticated"], "old session still authenticated")
    tag = digest(key, "browser", browser.cookies[f"__Host-rc-browser-{port}"])
    check(response["loginVersion"] == hashlib.sha256(tag.encode()).hexdigest(), "stale browser version")


def rejected_profiles(binary, root, state):
    for name, statement in [
        ("version", "UPDATE web_auth_key SET version=3"),
        ("tag", "UPDATE web_auth_key SET wrapped=zeroblob(48)"),
        ("nonce", "UPDATE web_auth_key SET nonce=zeroblob(11)"),
        ("root", None),
    ]:
        copy = copytree(state, root / name)
        if statement:
            with closing(sqlite3.connect(copy / DB)) as db, db:
                db.execute(statement)
        else:
            (copy / "session-key").write_bytes(secrets.token_bytes(32))
        before = snapshot(copy)
        for expected in (1, 2, 3):
            run(binary, copy / DB, expected)
        check(before == snapshot(copy), "invalid rotation changed state")
        invalid(binary, copy, name)
        doctor(binary, copy, error="database or vault")


def interrupted(binary, path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            """CREATE TRIGGER stop_rotation BEFORE INSERT ON audit WHEN NEW.action='web_sessions.rotate'
               BEGIN SELECT RAISE(ABORT,'private-fixture'); END"""
        )
    before = path.read_bytes()
    run(binary, path, 1)
    check(path.read_bytes() == before, "incomplete rollback after failed audit")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER stop_rotation")

    # Hold a shared read lock so the isolated CLI can write a rollback journal
    # but cannot commit. Signal only this child after observing its first write.
    journal = path.with_name(path.name + "-journal")
    before = path.read_bytes()
    with StateRepository.inspect(path) as reader:
        check(reader.execute("PRAGMA journal_mode").fetchone()[0] == "delete", "fixture journal mode")
        check(reader.execute("SELECT count(*) FROM web_sessions").fetchone()[0] == 2, "live sessions")
        check(not journal.exists(), "unexpected existing journal")
        with subprocess.Popen(
            [binary, ROTATE, "--database", path, "--from-version", "1"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            umask=0o077,
        ) as child:
            deadline = monotonic() + 6
            try:
                while not journal.exists() or not journal.stat().st_size:
                    check(child.poll() is None and monotonic() < deadline, "rotation did not start writing")
                    sleep(0.01)
            finally:
                child.terminate()
                try:
                    output, _ = child.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    raise AssertionError("rotation did not stop") from None
            check(child.returncode == -signal.SIGTERM and not output, "unexpected rotation completion")
    check(path.read_bytes() == before, "interrupted rotation changed the database")


def exercise(binary, root):
    port = free_port()
    state = root / "private-fixture"
    state.mkdir(mode=0o700)
    config = profile(root / "bootstrap.toml", port, state.name)
    profile(state / "central.toml", port)
    path = state / DB
    password = secrets.token_urlsafe(24)
    with ExitStack() as stack:
        with start(binary, config) as initial:
            check(bool(initial), "missing bootstrap account")
            first, second = [stack.enter_context(client(state, port)) for _ in range(2)]
            login(first, password, initial=initial)
            login(second, password)
            settings = first.put("notifications", json={"barkKey": secrets.token_urlsafe(16)}).json()
            check(settings["bark"], "device subscription")
            invitation = first.post(
                "admin/account-tickets", json={"username": "member", "purpose": "invite"}
            ).json()
            run(binary, path, 1)
            check(first.get("targets").status_code == 200, "live rotation was allowed")
        root_key = check_login(path, port, first, 1)
        saved = snapshot(state)
        for expected in (0, 2, 2**31):
            run(binary, path, expected)
        command(binary, ROTATE, "--database", path, ok=False)
        command(binary, ROTATE, "--from-version", "1", ok=False)
        check(snapshot(state) == saved, "invalid arguments changed private files")
        interrupted(binary, path)
        with start(binary, config):
            for browser in (first, second):
                check(browser.get("targets").status_code == 200, "rollback lost login")

        run(binary, path, 1, 2)
        check((state / "session-key").read_bytes() == root_key, "installation root changed")
        check(command(binary, "key-status", "--database", path)["webSessionVersion"] == 2, "status")
        with StateRepository.inspect(path) as db:
            version, key = active(db, root_key)
            check(version == 2 and key != root_key, "rotated key")
            for table in ("web_sessions", "central_push_subscriptions"):
                check(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, "old device data")
            check(
                not db.execute("SELECT 1 FROM devices WHERE revoked_at IS NULL").fetchone(), "active device"
            )
            check(
                db.execute(
                    "SELECT count(*) FROM audit WHERE action='web_sessions.rotate' AND outcome='success'"
                ).fetchone()[0]
                == 1,
                "rotation audit",
            )
        rejected_profiles(binary, root, state)
        inspect(binary, state)
        doctor(binary, state)
        with start(binary, config):
            for browser in (first, second):
                revoked(browser, port, key)
            login(first, password)
            new = first.get("notifications").json()
            check(new["publicKey"] == settings["publicKey"] and not new["bark"], "retained VAPID key")
            invitation["password"] = secrets.token_urlsafe(24)
            body = {name: invitation[name] for name in ("username", "purpose", "code", "password")}
            response = second.post("auth/account-tickets/consume", json=body)
            check(response.status_code == 200 and response.json()["accepted"], "retained invitation")
        check(check_login(path, port, first, 2) == key, "Rust issued under another key")
        saved = snapshot(state)
        run(binary, path, 1, 0)
        check(snapshot(state) == saved, "retry revoked a new session or rewrote the key")

        # The Python reference must accept the Rust record and produce one the
        # Rust service can load. Both processes are stopped for each mutation.
        check(rotate(path, 2) == {"version": 3, "revokedDevices": 1}, "Python rotation")
        with StateRepository.inspect(path) as db:
            version, third = active(db, root_key)
            check(version == 3 and third not in (root_key, key), "second rotation")
        run(binary, path, 1)
        run(binary, path, 2, 0)
        with start(binary, config):
            revoked(first, port, third)
            login(first, password)
        check(check_login(path, port, first, 3) == third, "Python-to-Rust authentication")
        run(binary, path, 3, 1)
        check((state / "session-key").read_bytes() == root_key, "root key replaced")

    (state / "backups").mkdir(mode=0o700)
    stage = stage_copy(state, "rotated")
    seal(binary, state, stage)
    verify(binary, stage, state / "backup-key")
    check(verify_backup(stage, state / "backup-key") == SCHEMA_VERSION, "Python backup verification")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with isolated() as root:
        exercise(binary, root)
    finish()
    print("F24-057 offline Web session rotation, revocation and retained data passed")
