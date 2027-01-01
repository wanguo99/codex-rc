"""P1-01. Disposable vault, ephemeral SSH credentials and connection admission."""

import argparse
import asyncio
from contextlib import closing
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from time import time
from uuid import uuid4
import warnings

import asyncssh

from rust_cli import free_port
from rust_contract import finish
from rust_diff import ROOT, check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_intent import IntentHost
from test_rust_lifecycle import error, wait_disconnected


def init_vault(binary, state, ok):
    env = dict(os.environ)
    if binary:
        command = [binary, "--data-dir", state, "init-vault"]
    else:
        env.update(PYTHONPATH=str(ROOT / "backend"), CODEX_RC_CENTRAL_DIR=str(state))
        command = [sys.executable, "-B", "-m", "codex_rc.cli", "init-vault"]
    result = subprocess.run(
        command, env=env, cwd=state, stdin=subprocess.DEVNULL, capture_output=True, timeout=20
    )
    check((result.returncode == 0) == ok, ("init-vault", ok, result.returncode))
    key = state / "vault-key"
    if key.exists():
        check(key.read_bytes() not in result.stdout + result.stderr, "vault key in output")


def vault(binary, path):
    # Only while our private service is stopped. Python provision.py requires
    # a private state database even when the vault itself is empty.
    bare = path.parent.parent / "bare"
    bare.mkdir(mode=0o700)
    init_vault(binary, bare, False)
    check(not (bare / "vault-key").exists(), "never initialize an unknown profile")
    state = path.parent
    key = state / "vault-key"
    with closing(sqlite3.connect(path, isolation_level=None)) as db:

        def marker():
            return db.execute("SELECT nonce,key_check FROM vault_metadata").fetchall()

        original = marker()
        check(len(original) == 1 and key.stat().st_size == 32, "fixture vault")
        backup = key.rename(state / "fixture-original")
        init_vault(binary, state, False)
        check(not key.exists() and marker() == original, "missing key never replaced")
        key.touch(mode=0o600)
        wrong = secrets.token_bytes(32)
        key.write_bytes(wrong)
        init_vault(binary, state, False)
        check(key.read_bytes() == wrong and marker() == original, "wrong key refused")
        key.rename(state / "fixture-wrong")
        for table in ("target_passwords", "target_credentials", "candidate_credentials"):
            check(not db.execute(f"SELECT 1 FROM {table}").fetchone(), "empty credential tables")
        db.execute("DELETE FROM vault_metadata")
        init_vault(binary, state, True)
        fresh = key.read_bytes()
        check(len(fresh) == 32 and fresh != backup.read_bytes(), "fresh vault key")
        check(key.stat().st_mode & 0o777 == 0o600, "private key")
        first = marker()
        check(len(first) == 1 and first != original, "fresh metadata")
        init_vault(binary, state, True)
        check(marker() == first and key.read_bytes() == fresh, "idempotent initialization")
    print("PASS offline vault initialization and original-key protection", flush=True)


class Channels(set):
    opened = 0

    def add(self, connection):
        self.opened += 1
        super().add(connection)


class Host(IntentHost):
    def __init__(self, root):
        super().__init__(root)
        self.channels = Channels()
        self.waiting = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()

    async def rpc(self, ws, method, params):
        if method == "thread/list" and not self.release.is_set():
            self.waiting.set()
            await self.release.wait()
        return await super().rpc(ws, method, params)


def credential(**fields):
    return dict(
        method="private_key" if "privateKey" in fields else "password", operationId=str(uuid4()), **fields
    )


def encrypted(host, phrase, rounds):
    # Synthetic limits only. The reference app caps OpenSSH processing at 32.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Warning: bcrypt.kdf.*")
        return host.client.export_private_key(passphrase=phrase, rounds=rounds).decode()


async def invalid(actor, host, key, phrase):
    linux = host.enrollment()
    windows = linux.copy()
    windows["windowsUser"] = windows.pop("linuxUser")
    for form, endpoint in ((linux, ENROLL), (windows, "enroll-windows-ssh")):
        for body in (
            credential(password=""),
            credential(password="a" * 1025),
            credential(privateKey="k" * 16385),
            credential(privateKey=key, passphrase=phrase + "x"),
            credential(privateKey=key, remember=True),
        ):
            reply = await actor.post(endpoint, json=form | {"credential": body})
            error(reply, 422)
            check(reply.json()["code"] == "INVALID_REQUEST", "invalid credential shape")
    wrong = asyncssh.generate_private_key("ecdsa-sha2-nistp256").export_private_key().decode()
    for body in (
        credential(privateKey="not a key"),
        credential(privateKey=wrong),
        credential(privateKey=encrypted(host, phrase, 33), passphrase=phrase),
        credential(privateKey=key, passphrase=secrets.token_urlsafe(28)),
    ):
        reply = await actor.post(ENROLL, json=linux | {"credential": body})
        error(reply, 422)
        check(reply.json()["code"] == "HTTP_422", "semantic key rejection")
    check(not host.channels.opened and not success(await actor.get("targets"))["items"], "no dial or target")
    print("PASS Linux and Windows input shapes, invalid keys refused before dialing", flush=True)


async def temporary(client, base):
    state = success(await client.get(base + "/credentials"))
    check(all(state[k] is None for k in ("active", "candidate", "savedPassword")), "temporary only")


async def disconnect(client, base, host, status):
    reply = await client.post(base + "/disconnect", json={"connectionEpoch": status["connectionEpoch"]})
    check(success(reply)["manuallyDisconnected"], "manual stop")
    await wait_disconnected(host)


def attempts(db, target):
    return {
        op: (verified, error)
        for op, verified, error in db.execute(
            "SELECT operation_id,verified_at,error_code FROM connection_attempts WHERE target_id=? ORDER BY rowid",
            (target,),
        )
    }


def prepare_history(db, target):
    # Equal timestamps must preserve rowid order. Retain the most recent
    # success and the later manual stop even when both are over one day old.
    records = attempts(db, target)
    check(len(records) == 2, "initial successful attempt and manual stop")
    stamp = time() - 90000
    db.execute(
        "UPDATE connection_attempts SET created_at=?,verified_at=CASE WHEN verified_at IS NOT NULL THEN ? END WHERE target_id=?",
        (stamp, stamp, target),
    )
    obsolete = str(uuid4())
    db.execute(
        "INSERT INTO connection_attempts VALUES(?,?,?,NULL,'codex_verification')",
        (target, obsolete, stamp - 1),
    )
    # Seed the exact recovery namespace without fabricating a real outage.
    for _ in range(5):
        db.execute(
            "INSERT INTO connection_attempts VALUES(?,?,?,NULL,'codex_verification')",
            (target, "recovery-" + str(uuid4()), stamp - 2),
        )
    return set(records), obsolete


async def connect(client, base, body):
    result = await client.post(base + "/connect", json=body)
    check(result.status_code == 202, ("connect acceptance", result.status_code))
    view = success(result)
    check(
        view["operationId"] == body["operationId"] and view["state"] == "connecting",
        "asynchronous acceptance",
    )
    return view


async def online(client, base):
    async def poll():
        status = success(await client.get(base + "/status"))
        if status["state"] != "connecting":
            check(status["state"] == "online", "verification succeeded")
            return status

    return await eventually(poll, seconds=10)


async def saturated(client, host, db, target):
    before, count = attempts(db, target), host.channels.opened
    reply = await client.post(f"targets/{target}/connect", json=credential(password=host.password))
    error(reply, 429)
    match = re.fullmatch(r"此 SSH 连接的验证次数达到上限，请 (\d+) 秒后重试。", reply.json()["detail"])
    check(match and 1 <= int(match[1]) <= 300, "bounded wait hint")
    check(before == attempts(db, target) and host.channels.opened == count, "no admission or dial")


async def exercise(actor, peer, host, db, key, phrase):
    await invalid(actor, host, key, phrase)
    host.password = secrets.token_hex(16) + "測" * 992
    first = host.enrollment() | {"credential": credential(password=host.password)}
    # One in-flight enrollment reserves this binding before its first publication.
    host.release.clear()
    async with asyncio.TaskGroup() as pending:
        enrollment = pending.create_task(actor.post(ENROLL, json=first))
        try:
            await asyncio.wait_for(host.waiting.wait(), 5)
            blocked = await peer.post(ENROLL, json=host.enrollment(remember=False))
            error(blocked, 429)
            check(host.channels.opened == 1 and not enrollment.done(), "one reservation per binding")
        finally:
            host.release.set()
    host.waiting.clear()
    view = success(enrollment.result())
    target = view["targetId"]
    base = "targets/" + target
    await temporary(actor, base)
    await disconnect(actor, base, host, view)
    before = attempts(db, target)
    for value in (credential(password="a" * 1025), credential(privateKey=key, passphrase=phrase + "x")):
        error(await actor.post(base + "/connect", json=value), 422)
    error(await actor.post(base + "/reconnect", json={"operationId": str(uuid4())}), 409)
    check(host.channels.opened == 1 and attempts(db, target) == before, "no saved credentials or dial")
    keep, obsolete = prepare_history(db, target)
    check(success(await actor.get(base + "/status"))["manuallyDisconnected"], "equal-time manual stop")

    seeded = db.execute(
        "UPDATE connection_attempts SET created_at=? WHERE target_id=? AND operation_id GLOB 'recovery-*'",
        (time(), target),
    )
    check(seeded.rowcount == 5, "five recent recovery records")
    plain = host.client.export_private_key().decode()
    for index, body in enumerate(
        (
            credential(privateKey=plain),
            credential(privateKey=key, passphrase=phrase),
            credential(password=host.password),
        )
    ):
        await connect(actor, base, body)
        verified = await online(actor, base)
        rows = attempts(db, target)
        check(
            rows[body["operationId"]][0] is not None
            and (keep <= rows.keys() if index == 0 else keep.isdisjoint(rows))
            and obsolete not in rows
            and sum(op.startswith("recovery-") for op in rows) == 5,
            "attempt retention",
        )
        count = host.channels.opened
        replay = await actor.post(base + "/connect", json=body)
        check(replay.status_code == 202 and success(replay)["state"] == "online", "idempotent connection")
        check(host.channels.opened == count and attempts(db, target) == rows, "no duplicate attempt")
        await temporary(actor, base)
        await disconnect(actor, base, host, verified)
    check(any(method == "key" for _, method in host.auth), "temporary key authentication")
    print("PASS temporary Unicode password, plain and encrypted keys, replay and retention", flush=True)

    host.release.clear()
    pending = credential(password=host.password)
    try:
        await connect(actor, base, pending)
        await asyncio.wait_for(host.waiting.wait(), 5)
        check(attempts(db, target)[pending["operationId"]] == (None, None), "pending before publication")
        success(await actor.post("auth/logout", json={}))

        async def cancelled():
            return not host.channels and attempts(db, target)[pending["operationId"]] == (
                None,
                "authorization_changed",
            )

        await eventually(cancelled, seconds=5)
    finally:
        host.release.set()
    failed = success(await peer.get(base + "/status"))
    check(
        failed["state"] == "failed" and failed["errorCode"] == "authorization_changed",
        "authorizing device required",
    )
    await saturated(peer, host, db, target)
    print(
        "PASS per-target four regular attempts with five seeded recoveries, blocked catalog revocation",
        flush=True,
    )
    return target, plain


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def start():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with Host(root).listen() as host:
        password = secrets.token_urlsafe(24)
        phrase = secrets.token_hex(512)
        key = encrypted(host, phrase, 32).ljust(16384, "\n")
        with start() as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, password)
                async with login(url, cert.parent, password) as peer:
                    target, plain = await exercise(actor, peer, host, db, key, phrase)
        stored = path.read_bytes()
        check(
            all(
                value.encode() not in stored for value in (phrase, plain.strip(), key.strip(), host.password)
            ),
            "no stored input",
        )
        vault(binary, path)
        with start() as (_, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            async with login(url, cert.parent, password) as peer:
                await saturated(peer, host, db, target)
                db.execute(
                    "UPDATE connection_attempts SET created_at=created_at-301 WHERE target_id=?", (target,)
                )
                base = "targets/" + target
                await connect(peer, base, credential(password=host.password))
                await disconnect(peer, base, host, await online(peer, base))
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "restart preserves budget and aged attempts release it",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="Omit to run only the Python reference")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)) if args.binary else (None,):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
