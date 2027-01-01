"""P1-02. Vault state changes and shared SSH key parser budgets on disposable fixtures."""

import argparse
import asyncio
from base64 import b64encode
from contextlib import closing
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import USERS, rotate
from test_rust_credential_setup import Host, attempts, connect, credential, disconnect, online
from test_rust_lifecycle import error, wait_disconnected


def denied(reply, status, code=None):
    error(reply, status)
    check(reply.json()["code"] == (code or f"HTTP_{status}"), ("code", status))


async def capabilities(actor, base, enabled, revision):
    policy = success(await actor.get("enrollment-policy"))
    info = success(await actor.get(base + "/credentials"))
    check(policy["canRememberPassword"] is enabled and info["canRememberPassword"] is enabled, "capability")
    check(info["savedPassword"]["revision"] == revision, "saved revision still visible")


def stored(db, target):
    return db.execute("SELECT * FROM target_passwords WHERE target_id=?", (target,)).fetchone()


async def unavailable(actor, host, other, db, path, target, revision):
    base = "targets/" + target
    saved = stored(db, target)
    before = attempts(db, target)
    opened = host.channels.opened

    async def unavailable_now(enabled, *, deny_write=True):
        # Discovery checks file shape and the pending rotation flag. A valid
        # length alone never authorizes an actual read or a new ciphertext.
        await capabilities(actor, base, enabled, revision)
        if deny_write:
            denied(await actor.post(ENROLL, json=other.enrollment()), 503)
            request = credential(password=host.password, remember=True)
            denied(await actor.post(base + "/connect", json=request), 503)
        use = dict(method="saved_password", revision=revision, operationId=str(uuid4()))
        denied(await actor.post(base + "/connect", json=use), 409)
        denied(
            await actor.post(base + "/reconnect", json={"operationId": str(uuid4())}),
            409,
            "SAVED_SSH_CREDENTIALS_UNAVAILABLE",
        )
        check(host.channels.opened == opened and not other.channels.opened, "no SSH dial")
        check(attempts(db, target) == before, "denial before connection admission")

    await capabilities(actor, base, True, revision)
    key = path.parent / "vault-key"
    original = key.rename(path.parent / "fixture-original")
    try:
        await unavailable_now(False)
        key.touch(mode=0o600)
        key.write_bytes(secrets.token_bytes(31))
        await unavailable_now(False)
        key.write_bytes(secrets.token_bytes(32))
        await unavailable_now(True)
    finally:
        original.replace(key)
    marker = db.execute("SELECT key_check FROM vault_metadata WHERE id=1").fetchone()
    try:
        db.execute("UPDATE vault_metadata SET key_check=randomblob(length(key_check)) WHERE id=1")
        await unavailable_now(True)
    finally:
        db.execute("UPDATE vault_metadata SET key_check=? WHERE id=1", marker)
    try:
        db.execute("UPDATE target_passwords SET key_version=2 WHERE target_id=?", (target,))
        await unavailable_now(True, deny_write=False)
    finally:
        db.execute("UPDATE target_passwords SET key_version=1 WHERE target_id=?", (target,))
    try:
        db.execute("UPDATE vault_manifest SET pending=2 WHERE id=1")
        await unavailable_now(False)
        # Explicit temporary authentication remains possible.
        await connect(actor, base, credential(password=host.password))
        await disconnect(actor, base, host, await online(actor, base))
    finally:
        db.execute("UPDATE vault_manifest SET pending=NULL WHERE id=1")
    check(stored(db, target) == saved, "no credential replacement")
    await capabilities(actor, base, True, revision)
    print("PASS capability, missing, short and mismatched keys, marker, record version, pending", flush=True)


async def stale_commit(actor, host, db, target, revision):
    base = "targets/" + target
    saved = stored(db, target)
    host.release.clear()
    request = credential(password=host.password, remember=True)
    try:
        await connect(actor, base, request)
        await asyncio.wait_for(host.waiting.wait(), 6)
        check(stored(db, target) == saved, "no preliminary save")
        db.execute("UPDATE vault_manifest SET active=2 WHERE id=1")
        host.release.set()
        await wait_disconnected(host)

        async def failed():
            result = success(await actor.get(base + "/status"))
            return result if result["state"] == "failed" else None

        view = await eventually(failed)
        check(view["errorCode"] == "codex_verification", "stale vault verification")
        check(attempts(db, target)[request["operationId"]] == (None, "codex_verification"), "stale attempt")
        check(stored(db, target) == saved, "stale confirmation cannot overwrite saved data")
        opened = host.channels.opened
        previous = dict(method="saved_password", revision=revision, operationId=str(uuid4()))
        denied(await actor.post(base + "/connect", json=previous), 409)
        check(host.channels.opened == opened, "never dial with a record from the old version")
    finally:
        host.release.set()
        db.execute("UPDATE vault_manifest SET active=1 WHERE id=1")
    use = dict(method="saved_password", revision=revision, operationId=str(uuid4()))
    await connect(actor, base, use)
    await disconnect(actor, base, host, await online(actor, base))
    check(stored(db, target) == saved, "original saved proof still usable")
    print("PASS active key version changed between preparation and publication", flush=True)


def invalid_headers():
    # Metadata-only parser fixtures. No private material, ciphertext or real
    # user input. These headers must fail before any decryption or SSH.
    def u32(n):
        return n.to_bytes(4, "big")

    def field(data):
        return u32(len(data)) + data

    def envelope(*, salt=16, rounds=16, count=1, algorithm=b"ssh-ed25519", cipher=b"aes256-ctr", tail=b""):
        options = field(bytes(salt)) + u32(rounds) + tail
        wire = b"openssh-key-v1\0" + field(cipher) + field(b"bcrypt") + field(options)
        wire += u32(count) + field(field(algorithm))
        return (
            "-----BEGIN OPENSSH PRIVATE KEY-----\n"
            + b64encode(wire).decode()
            + "\n-----END OPENSSH PRIVATE KEY-----"
        )

    return [
        envelope(salt=0),
        envelope(salt=65),
        envelope(rounds=0),
        envelope(rounds=33),
        envelope(count=2),
        envelope(algorithm=b"ssh-rsa"),
        envelope(cipher=b"none"),
        envelope(tail=b"x"),
    ]


async def limits(actor, host, other, url, tls, target, password):
    base = f"targets/{target}/connect"
    opened = host.channels.opened
    cases = invalid_headers()

    async def attempt(client, value, existing=False):
        key = credential(privateKey=value)
        if existing:
            return await client.post(base, json=key)
        return await client.post(ENROLL, json=other.enrollment() | {"credential": key})

    def limited(reply, label):
        denied(reply, 429)
        match = re.fullmatch(label + r"的私钥验证次数达到上限，请 (\d+) 秒后重试。", reply.json()["detail"])
        check(match and 1 <= int(match[1]) <= 300, "key budget wait hint")

    denied(await attempt(actor, ""), 422, "INVALID_REQUEST")
    for index, body in enumerate(cases):
        denied(await attempt(actor, body, existing=index % 2 == 0), 422)
    denied(await attempt(actor, "", existing=True), 422, "INVALID_REQUEST")
    async with login(url, tls, password) as peer:
        limited(await attempt(peer, cases[0], existing=True), "当前账号")
    # Seven other users retain all eight slots. A ninth user's very first
    # attempt observes the service budget. Denied requests consume no slots.
    for index in range(8):
        name, first = f"key-fixture-{index}", secrets.token_urlsafe(24)
        success(await actor.post(USERS, json={"username": name, "password": first}))
        async with login(url, tls, first, name) as member:
            await rotate(member, first, secrets.token_urlsafe(24))
            if index == 7:
                limited(await attempt(member, cases[0]), "服务器")
            else:
                for body in cases:
                    denied(await attempt(member, body), 422)
    check(host.channels.opened == opened and not other.channels.opened, "no invalid key dial")
    print("PASS key envelope bounds and shared 8/64 admission on nine Web accounts", flush=True)


async def reference_slots(actor, path, db):
    """Probe the Python scheduler directly, without altering the running server."""
    from codex_rc.server.registry import TargetRegistry
    from codex_rc.server.repository import StateRepository, WebIdentity
    from codex_rc.server.runtime import TargetConnections
    from codex_rc.server.schemas import PrivateKeyConnect
    from codex_rc.server.ssh_credentials import check_key_format

    # HTTP 422 alone cannot establish where a malformed header was rejected.
    for header in invalid_headers():
        try:
            check_key_format(header)
        except ValueError:
            continue
        raise AssertionError("header accepted by the Python preflight")
    identity = WebIdentity(
        *db.execute(
            """SELECT u.id,u.username,u.platform_role,w.id,s.device_id,s.issued_at
           FROM web_sessions s JOIN users u ON u.id=s.user_id
           JOIN workspaces w ON w.owner_id=u.id WHERE s.device_id=?""",
            (actor.headers["X-RC-Device"],),
        ).fetchone()
    )
    runtime = TargetConnections(TargetRegistry(StateRepository(path, serving=True)))
    proof = PrivateKeyConnect(**credential(privateKey=invalid_headers()[0]))
    async with asyncio.timeout(5):
        async with runtime.key_workers, runtime.key_workers:
            check(runtime.key_workers.locked(), "two parsing workers")
            waiting = asyncio.create_task(runtime.supplied_credential(identity, proof))
            while not runtime.key_attempts:
                await asyncio.sleep(0)
            check(not waiting.done(), "third attempt queued")
            success(await actor.post("auth/logout", json={}))
        try:
            await waiting
        except PermissionError:
            pass
        else:
            raise AssertionError("queued device authorization not rechecked")
    print("PASS Python direct worker queue, device rechecked after two occupied slots", flush=True)


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Host(root / "one").listen() as host, Host(root / "two").listen() as other:
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in (host, other)))
        pins.chmod(0o600)
        start = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with start as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            async with login(url, cert.parent, initial) as actor:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                link = success(await actor.post(ENROLL, json=host.enrollment()))
                target = link["targetId"]
                base = "targets/" + target
                revision = success(await actor.get(base + "/credentials"))["savedPassword"]["revision"]
                await disconnect(actor, base, host, link)
                await unavailable(actor, host, other, db, path, target, revision)
                await stale_commit(actor, host, db, target, revision)
                await limits(actor, host, other, url, cert.parent, target, password)
                if not binary:
                    await reference_slots(actor, path, db)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "vault state and key admission", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="Omit for Python only")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)) if args.binary else (None,):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
