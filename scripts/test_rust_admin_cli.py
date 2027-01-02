"""P0-04B. Offline administrators on separate disposable Python and Rust states."""

import argparse
import asyncio
from contextlib import closing
import os
from pathlib import Path
import pty
import re
import secrets
import select
import signal
import sqlite3
import subprocess
import sys
import tempfile
import termios
import time

from codex_rc.passwords import verify_password
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import login, success
from test_rust_accounts import provision

ROOT = Path(__file__).resolve().parents[1]
INIT = "init-admin"
TRANSFER = "transfer-platform-admin"
RECOVER = "recover-platform-admin"
USER = b"RC administrator username [admin]: "
FIRST = b"Initial password [admin]: "
CONFIRM = b"Confirm initial password [admin]: "
EMERGENCY = [RECOVER, "--new-user", "Emergency"]


def transfer(src="Admin", dst="Worker"):
    return [TRANSFER, "--from-user", src, "--to-user", dst]


def invoke(binary, args, *, state=None, prompts=(), ok=False, stdin=True, stdout=True, policy=None):
    """Synchronize with the actual prompts. Never include captured terminal data in failures."""
    command = [binary] if binary else [sys.executable, "-B", "-s", "-P", "-m", "codex_rc.cli"]
    env = dict(os.environ, PYTHONPATH=str(ROOT / "backend"))
    if state:
        env["CODEX_RC_CENTRAL_DIR"] = str(state)
    if policy:
        env["CODEX_RC_INITIAL_PASSWORD_POLICY"] = policy
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(
            command + args,
            stdin=slave if stdin else subprocess.DEVNULL,
            stdout=slave if stdout else subprocess.PIPE,
            stderr=slave,
            start_new_session=True,
            env=env,
            umask=0o077,
        ) as proc:
            output = b""
            end = time.monotonic() + 15
            remaining = list(prompts)
            try:
                if not stdout and stdin and args[0] == INIT:
                    # The reference asks for the name before checking redirected output.
                    os.write(master, b"fixture\n")
                while True:
                    check(time.monotonic() < end, ("CLI timeout", args[0]))
                    if select.select([master], [], [], 0.05)[0]:
                        output += os.read(master, 4096)
                        if remaining and remaining[0][0] in output:
                            prompt, answer = remaining.pop(0)
                            if prompt != USER:
                                check(not termios.tcgetattr(slave)[3] & termios.ECHO, "terminal echo")
                            if answer is None:
                                proc.send_signal(signal.SIGINT)
                            else:
                                os.write(master, answer.encode() + b"\n")
                    elif proc.poll() is not None:
                        break
                if proc.stdout:
                    output += proc.stdout.read()
                check(not remaining, ("missing prompt", args[0]))
                check(termios.tcgetattr(slave)[3] & termios.ECHO, "terminal not restored")
                check((proc.returncode == 0) == ok, ("CLI exit", args[0], proc.returncode))
                if not ok:
                    check(b"shown once" not in output, "unexpected password display")
                return output
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    finally:
        os.close(slave)
        os.close(master)


def once(output, label):
    hits = re.findall(re.escape(label) + rb" password \(shown once\): ([A-Za-z0-9_-]{32})\r?\n", output)
    check(len(hits) == 1 and output.count(hits[0]) == 1, "one-time random display")
    return hits[0].decode()


def verify(state, name, password):
    with closing(sqlite3.connect((state / "central.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute(
            """SELECT u.password_hash FROM users u JOIN workspaces w ON w.owner_id=u.id
            JOIN memberships m ON m.user_id=u.id AND m.workspace_id=w.id
            WHERE username=? AND platform_role='admin' AND enabled=1 AND must_change_password=1
            AND m.role='owner'""",
            (name,),
        ).fetchone()
        check(row and verify_password(password, row[0]), "temporary administrator identity")
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "integrity")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "relations")


def initialization(binary, root):
    profile = root / "manual.toml"
    profile.write_text("config_dir='custom'\ninitial_password_policy='manual'\n")
    custom = root / "custom"
    args = [INIT, "-c", profile]
    invoke(binary, args, stdin=False)
    invoke(binary, [*args, "--data-dir", root / "other"])
    check(not custom.exists() and not (root / "other").exists(), "invalid destination")
    password = secrets.token_urlsafe(24)
    if binary:
        invoke(binary, args, prompts=[(USER, "owner"), (FIRST, None)])
        check(not (custom / ".rust-init-v1").exists(), "cancelled prompt started setup")
    for first, second in ((password, password + "x"), ("", ""), ("x", "x")):
        result = invoke(binary, args, prompts=[(USER, "owner"), (FIRST, first), (CONFIRM, second)])
        check(password.encode() not in result, "failed input echoed")
    result = invoke(
        binary, args, prompts=[(USER, " Owner "), (FIRST, password), (CONFIRM, password)], ok=True
    )
    check(password.encode() not in result and b"shown once" not in result, "manual input echoed")
    verify(custom, "owner", password)
    invoke(binary, args)
    verify(custom, "owner", password)
    state = root / "default"
    invoke(binary, [INIT, "--data-dir", state], prompts=[(USER, ""), (FIRST, ""), (CONFIRM, "")], ok=True)
    verify(state, "admin", "admin")
    state = root / "random"
    invoke(binary, [INIT], state=state, policy="invalid", prompts=[] if binary else [(USER, "owner")])
    invoke(binary, [INIT], state=state, policy="random", stdout=False)
    result = invoke(binary, [INIT], state=state, policy="random", prompts=[(USER, "fresh")], ok=True)
    password = once(result, b"Initial administrator")
    verify(state, "fresh", password)
    if binary:
        for name in (".rust-init-v1", ".rust-ready-v1"):
            marker = state / name
            marker.write_bytes(b"incomplete")
            marker.chmod(0o600)
            before = {path.name: path.read_bytes() for path in state.iterdir()}
            for action in ([INIT], EMERGENCY, transfer()):
                invoke(binary, action, state=state)
            check(before == {path.name: path.read_bytes() for path in state.iterdir()}, "interrupted state")
            marker.unlink()
        verify(state, "fresh", password)


def snapshot(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return {
            table: db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
            for table in (
                "users",
                "workspaces",
                "memberships",
                "devices",
                "web_sessions",
                "account_tickets",
                "account_recovery",
                "targets",
                "target_grants",
                "central_operations",
                "audit",
            )
        }


def seed(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        users = dict(db.execute("SELECT username,id FROM users"))
        for user in users.values():
            db.execute(
                "INSERT INTO account_recovery(user_id,code_digest) VALUES(?,?)", (user, "test-" + user)
            )
        for n, (issuer, subject) in enumerate(
            [("admin", None), ("worker", None), ("backup", "admin"), ("backup", "worker"), ("backup", None)]
        ):
            db.execute(
                "INSERT INTO account_tickets VALUES(?,?,?,?,?,?,?)",
                (
                    str(n),
                    "recovery" if subject else "invite",
                    subject or f"test-{n}",
                    users.get(subject),
                    users[issuer],
                    f"digest-{n}",
                    time.time() + 600,
                ),
            )
        db.execute("INSERT INTO users VALUES('pending','pending','test','user',1,1,1,NULL)")
        db.execute("INSERT INTO users VALUES('disabled','disabled','test','user',0,1,0,NULL)")
        workspace = db.execute("SELECT id FROM workspaces WHERE owner_id=?", (users["admin"],)).fetchone()[0]
        db.execute("INSERT INTO targets VALUES('target',?,'fixture','ssh','unconfigured',1,1)", (workspace,))
        db.execute("INSERT INTO target_grants VALUES(?,'target',?,'owner')", (workspace, users["admin"]))
        db.execute(
            """INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,
            action,fingerprint,state,created_at,updated_at)
            VALUES('target',?,?,'op','thread','message','test','submitting',1,1)""",
            (workspace, users["admin"]),
        )
        return users


def offline(binary, path):
    state = path.parent
    users = seed(path)
    before = snapshot(path)
    for command in (
        transfer("admin", "ADMIN"),
        transfer(dst="pending"),
        transfer(dst="disabled"),
        transfer(dst="absent"),
        transfer("worker", "admin"),
        [RECOVER, "--new-user", "Admin"],
    ):
        invoke(binary, command, state=state)
    invoke(binary, EMERGENCY, state=state, stdin=False)
    invoke(binary, EMERGENCY, state=state, stdout=False)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TRIGGER fail_admin BEFORE INSERT ON audit WHEN NEW.action IN ('platform.promote','platform.recover')
            BEGIN SELECT RAISE(ABORT, 'test rollback'); END""")
    invoke(binary, transfer(), state=state)
    invoke(binary, EMERGENCY, state=state)
    check(snapshot(path) == before, "partial changes after denial or audit failure")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER fail_admin")
    invoke(binary, transfer(), state=state, stdin=False, stdout=False, ok=True)
    after = snapshot(path)
    for key in (
        "workspaces",
        "memberships",
        "targets",
        "target_grants",
        "central_operations",
        "account_recovery",
    ):
        check(before[key] == after[key], ("role transfer changed", key))
    check(
        {row[1]: row[3] for row in after["users"] if row[1] in users}
        == {"admin": "user", "worker": "admin", "backup": "admin"},
        "roles",
    )
    check({row[1] for row in before["web_sessions"]} == set(users.values()), "live fixture sessions")
    check(
        [row for row in before["web_sessions"] if row[1] == users["backup"]] == after["web_sessions"],
        "both sessions revoked",
    )
    check(
        all(row[3] is not None for row in after["devices"] if row[1] != users["backup"]),
        "both devices revoked",
    )
    check(after["account_tickets"] == before["account_tickets"][-1:], "issuer and subject tickets")
    result = invoke(binary, EMERGENCY, state=state, ok=True)
    password = once(result, b"Emergency administrator initial")
    verify(state, "emergency", password)
    final = snapshot(path)
    check(
        final["users"][:-1] == after["users"] and final["workspaces"][:-1] == after["workspaces"],
        "overwritten account",
    )
    check(final["central_operations"] == before["central_operations"], "startup maintenance")
    actions = [(r[1], r[2], r[3], r[4], r[5]) for r in final["audit"][len(before["audit"]) :]]
    check(
        actions
        == [
            (None, None, "platform.demote", users["admin"], "success"),
            (None, None, "platform.promote", users["worker"], "success"),
            (None, None, "platform.recover", final["users"][-1][0], "success"),
        ],
        "offline audit",
    )
    return password


async def run(binary, root, dist):
    initialization(binary, root)
    (root / "known_hosts").touch(mode=0o600)
    if binary:
        setup = invoke(binary, [INIT], state=root / "state", policy="random", prompts=[(USER, "")], ok=True)
        initial_cli = once(setup, b"Initial administrator")
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def service():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    passwords = {name: secrets.token_urlsafe(24) for name in ("admin", "worker", "backup")}
    with service() as (initial, cert, path):
        if binary:
            check(not initial, "service repeated the CLI setup")
            initial = initial_cli
        await provision(url, cert.parent, initial, passwords)
        invoke(binary, transfer(), state=path.parent)
        invoke(binary, EMERGENCY, state=path.parent)
    password = offline(binary, path)
    with service() as (initial, cert, path):
        check(not initial, "unexpected administrator reset")
        for name, role in (("worker", "admin"), ("admin", "user"), ("emergency", "admin")):
            async with login(url, cert.parent, passwords.get(name, password), name) as actor:
                view = success(await actor.get("auth/session"))
                check(view["user"]["platformRole"] == role, "fresh role")
                check(view["mustChangePassword"] == (name == "emergency"), "temporary password")
                check(
                    (await actor.get("admin/users")).status_code == (200 if name == "worker" else 403),
                    "admin access",
                )
    print(
        "PASS",
        "Rust" if binary else "Python",
        "interactive setup, offline transfer, recovery, rollback",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(binary, Path(tmp), args.dist.resolve(strict=True)))
    finish()
