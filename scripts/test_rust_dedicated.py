"""P1-05. Dedicated key authentication and live owner checks on private loopback SSH hosts."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

import asyncssh
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from codex_rc.server.vault import CredentialVault, read_vault_key
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, login, success
from test_rust_accounts import USERS, rotate
from test_rust_credential_setup import Host, attempts, connect, disconnect, online
from test_rust_key_limits import denied
from test_rust_lifecycle import error, wait_disconnected
from test_rust_saved import failed
from test_rust_vault import public_view, record


def dedicated(revision=1):
    return dict(method="dedicated", operationId=str(uuid4()), revision=revision)


async def enroll(owner, host, *, generate=True):
    link = success(await owner.post(ENROLL, json=host.enrollment(remember=False)))
    target = link["targetId"]
    base = "targets/" + target
    if generate:
        form = {"method": "dedicated"}
    else:
        form = {"method": "public_only", "publicKey": host.client.export_public_key().decode()}
    info = success(await owner.post(base + "/credentials", json=form))
    check(info == public_view(info["publicKey"], kind=form["method"]), "key metadata")
    check(success(await owner.get(base + "/credentials"))["savedPassword"] is None, "no password fallback")
    check(
        (await online(owner, base))["connectionEpoch"] == link["connectionEpoch"],
        "creating metadata does not retire an unrelated authentication",
    )
    await disconnect(owner, base, host, link)
    # Even a host which accepts a password must not see one in the key-only flow.
    host.password = secrets.token_urlsafe(30)
    host.auth.clear()
    return target, info


async def invalid(owner, admin, host, db, target):
    route = f"targets/{target}/connect"
    before = attempts(db, target)
    error(await admin.post(route, json=dedicated()), 404)
    denied(
        await owner.post(f"targets/{target}/reconnect", json={"operationId": str(uuid4())}),
        409,
        "SAVED_SSH_CREDENTIALS_UNAVAILABLE",
    )
    denied(await owner.post(route, json=dedicated(0)), 422, "INVALID_REQUEST")
    denied(await owner.post(route, json=dedicated(2)), 409)
    try:
        db.execute("UPDATE target_credentials SET key_version=2 WHERE target_id=?", (target,))
        denied(await owner.post(route, json=dedicated()), 409)
    finally:
        db.execute("UPDATE target_credentials SET key_version=1 WHERE target_id=?", (target,))
    check(not host.auth and attempts(db, target) == before, "invalid key refused before SSH admission")
    request = dedicated()
    await connect(owner, "targets/" + target, request)
    await failed(db, host, target, request, "ssh_authentication")
    check(host.auth and all(method == "key" for _, method in host.auth), "host rejected only the key")
    host.auth.clear()


async def verify(owner, host, db, target):
    base = "targets/" + target
    body = dedicated()
    await connect(owner, base, body)
    link = await online(owner, base)
    check(host.auth and all(method == "key" for _, method in host.auth), "signed SSH authentication")
    check(
        link["operationId"] == body["operationId"] and attempts(db, target)[body["operationId"]][0],
        "verified operation",
    )
    before = list(host.auth)
    replay = success(await owner.post(base + "/connect", json=body))
    check(replay["connectionEpoch"] == link["connectionEpoch"] and host.auth == before, "no key replay")
    return link


async def check_public(owner, host, db):
    target, info = await enroll(owner, host, generate=False)
    before = attempts(db, target)
    denied(await owner.post(f"targets/{target}/connect", json=dedicated()), 409)
    check(
        not info["hasPrivateKey"] and not host.auth and attempts(db, target) == before,
        "no signer from public record",
    )


async def check_candidate(owner, host, db, path, target, live):
    # Only the collision with an already-healthy connection is in scope.
    # Use an isolated, correctly encrypted candidate row, without a rotation API.
    base = "targets/" + target
    candidate_id = str(uuid4())
    key = asyncssh.generate_private_key("ssh-ed25519")
    public = CredentialVault.canonical_public(key.export_public_key().decode())
    binding = record(db, "approved_bindings", target)
    aad = CredentialVault.aad(binding, target, 2, public)
    nonce = secrets.token_bytes(12)
    wire = AESGCM(read_vault_key(path.parent)).encrypt(nonce, key.export_private_key(), aad)
    db.execute(
        """INSERT INTO candidate_credentials(target_id,id,revision,public_key,nonce,ciphertext,key_version)
                  VALUES(?,?,2,?,?,?,1)""",
        (target, candidate_id, public, nonce, wire),
    )
    try:
        body = dict(method="candidate", candidateId=candidate_id, revision=2, operationId=str(uuid4()))
        before = list(host.auth), attempts(db, target)
        error(await owner.post(base + "/connect", json=body), 409)
        current = await online(owner, base)
        check(
            current["connectionEpoch"] == live["connectionEpoch"]
            and current["operationId"] == live["operationId"],
            "healthy connection retained",
        )
        check((host.auth, attempts(db, target)) == before, "candidate cannot displace active key")
    finally:
        db.execute("DELETE FROM candidate_credentials WHERE target_id=?", (target,))


async def blocked(owner, host, db, target, *, change):
    body = dedicated()
    host.waiting.clear()
    host.release.clear()
    try:
        await connect(owner, "targets/" + target, body)
        await asyncio.wait_for(host.waiting.wait(), 6)
        check(attempts(db, target)[body["operationId"]] == (None, None), "not yet verified")
        if change == "logout":
            success(await owner.post("auth/logout", json={}))
        elif change == "grant":
            db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (target,))
        else:
            db.execute("UPDATE target_credentials SET revision=2 WHERE target_id=?", (target,))
        host.release.set()
        await failed(db, host, target, body, "authorization_changed")
    finally:
        host.release.set()
        if change == "grant":
            db.execute("UPDATE target_grants SET role='owner' WHERE target_id=?", (target,))
        elif change == "revision":
            db.execute("UPDATE target_credentials SET revision=1 WHERE target_id=?", (target,))


async def active(owner, admin, peer, host, db, path, target):
    base = "targets/" + target
    old = await verify(owner, host, db, target)
    await check_candidate(peer, host, db, path, target, old)
    error(await admin.get(base + "/threads"), 404)
    success(await owner.post("auth/logout", json={}))
    error(await owner.get(base + "/threads"), 401)
    check((await online(peer, base))["connectionEpoch"] == old["connectionEpoch"], "same owner peer retained")
    entries = success(await peer.get(base + "/threads"))
    check(ACTIVE in {item["id"] for item in entries["threads"]}, "peer can read authorized catalog")
    auth = list(host.auth)
    db.execute("UPDATE target_credentials SET revision=2 WHERE target_id=?", (target,))
    # A synchronous reader can reject the changed grant before the connection
    # monitor runs (403). Once the unusable transport is removed it is offline (409).
    reply = await peer.get(base + "/threads")
    check(reply.status_code in (403, 409), "no online access under a replaced key")
    error(reply, reply.status_code)
    await wait_disconnected(host)
    check(host.auth == auth, "invalid key is not retried")
    print(
        "PASS active key, candidate conflict, peer continuity, owner isolation and invalidation", flush=True
    )


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def start():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    bootstrap_user, password, admin_password = (secrets.token_urlsafe(24) for _ in range(3))
    async with (
        Host(root / "one").listen() as one,
        Host(root / "two").listen() as two,
        Host(root / "three").listen() as three,
    ):
        hosts = one, two, three
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in hosts))
        pins.chmod(0o600)
        with start() as (bootstrap, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, bootstrap) as admin:
                await rotate(admin, bootstrap, admin_password)
                success(await admin.post(USERS, json=dict(username="operator", password=bootstrap_user)))
                async with login(url, cert.parent, bootstrap_user, "operator") as owner:
                    await rotate(owner, bootstrap_user, password)
                    async with login(url, cert.parent, password, "operator") as peer:
                        target, info = await enroll(owner, one)
                        await invalid(owner, admin, one, db, target)
                        if binary:
                            check(
                                not record(db, "target_recovery", target),
                                "unverified key cannot authorize recovery",
                            )
                        one.client = asyncssh.import_public_key(info["publicKey"])
                        live = await verify(owner, one, db, target)
                        if binary:
                            grant = record(db, "target_recovery", target)
                            check(
                                grant
                                and grant["operation_id"] == live["operationId"]
                                and grant["key_revision"] == 1
                                and grant["password_revision"] is None
                                and bool(grant["binding_digest"]),
                                "record only the verified key and native scope",
                            )
                        await disconnect(owner, "targets/" + target, one, live)
                        await check_public(owner, three, db)
                        pending, pending_info = await enroll(owner, two)
                        two.client = asyncssh.import_public_key(pending_info["publicKey"])
                        await blocked(owner, two, db, pending, change="revision")
                        await blocked(owner, two, db, pending, change="grant")
                        await blocked(peer, two, db, pending, change="logout")
                        if binary:
                            check(
                                not record(db, "target_recovery", pending),
                                "failed key produced no recovery grant",
                            )
                        check(
                            success(await owner.get(f"targets/{pending}/status"))["state"] != "online",
                            "never published",
                        )
            check(not any(host.channels for host in hosts), "all connections closed")
        print(
            "PASS key rejection, dynamic host authorization, public-only refusal and in-flight changes",
            flush=True,
        )
        one.auth.clear()
        with start() as (_, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with (
                login(url, cert.parent, admin_password) as admin,
                login(url, cert.parent, password, "operator") as owner,
                login(url, cert.parent, password, "operator") as peer,
            ):
                check(
                    success(await owner.get(f"targets/{target}/credentials"))["active"] == info,
                    "same key after restart",
                )
                check(not one.auth, "manual disconnect survives restart")
                await active(owner, admin, peer, one, db, path, target)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "dedicated key verification", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="Omit for Python only")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)) if args.binary else (None,):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
