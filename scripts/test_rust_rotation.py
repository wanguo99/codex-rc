"""P1-06 / P1-07. Stage SSH key rotation or also verify promotion on disposable loopback services."""

import argparse
import asyncio
from collections import Counter
from contextlib import AsyncExitStack, closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import UUID, uuid4

import asyncssh
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from codex_rc.server.vault import CredentialVault, read_vault_key
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import login, success
from test_rust_accounts import USERS, rotate
from test_rust_credential_setup import Host, attempts, connect, disconnect, online
from test_rust_dedicated import dedicated, enroll, verify
from test_rust_key_limits import denied
from test_rust_lifecycle import error, wait_disconnected
from test_rust_saved import fail_audit, failed
from test_rust_saved_selection import generated, reconnect
from test_rust_vault import metadata, public_view, record


def prepare(actor, target, expected=1):
    return actor.post(f"targets/{target}/credentials/rotate", json={"expectedRevision": expected})


def verify_request(candidate):
    return dict(
        method="candidate",
        candidateId=candidate["id"],
        revision=candidate["revision"],
        operationId=str(uuid4()),
    )


def cancel(actor, target, candidate):
    return actor.delete(f"targets/{target}/credentials/candidates/{candidate['id']}")


def audit(db, target, action, *actors):
    query = "SELECT device_id,user_id,outcome FROM audit WHERE object_id=? AND action=?"
    rows = db.execute(query, (target, action))
    owner = record(db, "approved_bindings", target)["user_id"]
    expected = Counter((actor.headers["X-RC-Device"], owner, "success") for actor in actors)
    check(Counter(tuple(row) for row in rows) == expected, action + " device and count")


def encrypted(db, path, target, pending):
    key = record(db, "candidate_credentials", target)
    current = record(db, "target_credentials", target)
    check(
        key["id"] == pending["id"]
        and key["revision"] == 2
        and key["key_version"] == 1
        and key["public_key"] == pending["publicKey"]
        and len(key["nonce"]) == 12
        and key["nonce"] != current["nonce"],
        "candidate storage",
    )
    binding = record(db, "approved_bindings", target)
    aad = CredentialVault.aad(binding, target, 2, pending["publicKey"])
    private = AESGCM(read_vault_key(path.parent)).decrypt(key["nonce"], key["ciphertext"], aad)
    public = asyncssh.import_private_key(private).export_public_key().decode()
    check(CredentialVault.canonical_public(public) == pending["publicKey"], "sealed Ed25519 pair")


async def stage(owner, peer, admin, db, path, host, existing, *, rust):
    target, active = existing
    original = record(db, "target_credentials", target)
    before = attempts(db, target)
    error(await prepare(admin, target), 404)
    denied(await prepare(owner, target, 0), 422, "INVALID_REQUEST")
    denied(await prepare(owner, target, 2), 409)
    try:
        db.execute("UPDATE vault_manifest SET pending=2 WHERE id=1")
        denied(await prepare(owner, target), 503)
    finally:
        db.execute("UPDATE vault_manifest SET pending=NULL WHERE id=1")
    if rust:
        with fail_audit(db, "credential.prepare"):
            error(await prepare(owner, target), 503)
    check(not record(db, "candidate_credentials", target), "failed preparation rolled back")
    first, second = await asyncio.gather(prepare(owner, target), prepare(peer, target))
    pending = success(first)
    check(pending == success(second), "concurrent prepare returns one candidate")
    check(
        UUID(pending["id"])
        and pending == dict(id=pending["id"], **public_view(pending["publicKey"], 2))
        and pending["publicKey"] != active["publicKey"],
        "only new public data",
    )
    row = record(db, "candidate_credentials", target)
    denied(await prepare(peer, target, 2), 409)
    if rust:
        # Never advertise a stored candidate if the current vault cannot reopen it.
        try:
            db.execute("UPDATE candidate_credentials SET key_version=2 WHERE target_id=?", (target,))
            denied(await prepare(peer, target), 409)
        finally:
            db.execute("UPDATE candidate_credentials SET key_version=1 WHERE target_id=?", (target,))
        with fail_audit(db, "credential.prepare"):
            error(await prepare(peer, target), 503)
    check(
        success(await prepare(owner, target)) == pending
        and record(db, "candidate_credentials", target) == row,
        "reused candidate and ciphertext",
    )
    await metadata(peer, db, target, active=active, candidate=pending)
    check(record(db, "target_credentials", target) == original, "old signer untouched")
    check(not host.auth and attempts(db, target) == before, "preparation requires no SSH")
    encrypted(db, path, target, pending)
    audit(db, target, "credential.prepare", owner, peer, owner)
    return pending


async def gate(owner, host, target, candidate):
    host.client = asyncssh.import_public_key(candidate["publicKey"])
    host.waiting.clear()
    host.release.clear()
    body = verify_request(candidate)
    await connect(owner, "targets/" + target, body)
    await asyncio.wait_for(host.waiting.wait(), 6)
    return body


async def unchanged(owner, db, target, active, pending):
    await metadata(owner, db, target, active=active, candidate=pending)
    audit(db, target, "credential.rotate")


async def cancellation(owner, peer, admin, db, host, existing, pending, *, rust):
    target, active = existing
    route = f"targets/{target}/connect"
    original = record(db, "target_credentials", target)
    error(await cancel(admin, target, pending), 404)
    denied(await cancel(peer, target, {"id": str(uuid4())}), 409)
    denied(await owner.post(route, json=verify_request(pending) | {"revision": 1}), 422, "INVALID_REQUEST")
    denied(await owner.post(route, json=verify_request(pending) | {"revision": 3}), 409)
    denied(await owner.post(route, json=verify_request(pending) | {"candidateId": str(uuid4())}), 409)
    if rust:
        with fail_audit(db, "credential.cancel"):
            error(await cancel(peer, target, pending), 503)
    await unchanged(owner, db, target, active, pending)
    check(not host.auth, "reject wrong candidate without SSH")
    request = verify_request(pending)
    await connect(owner, "targets/" + target, request)
    await failed(db, host, target, request, "ssh_authentication")
    await unchanged(owner, db, target, active, pending)
    try:
        waiting = await gate(owner, host, target, pending)
        before = attempts(db, target), list(host.auth)
        duplicate = success(await peer.post(route, json=verify_request(pending)))
        check(duplicate["operationId"] == waiting["operationId"], "same candidate shares one verification")
        denied(await peer.post(route, json=dedicated()), 409)
        if rust:
            with fail_audit(db, "credential.cancel"):
                error(await cancel(peer, target, pending), 503)
            status = success(await owner.get(f"targets/{target}/status"))
            check(status["state"] == "connecting", "failed cancellation left verification running")
        check(before == (attempts(db, target), host.auth), "no extra candidate attempts")
        check(success(await cancel(peer, target, pending)) == {"accepted": True}, "peer cancellation")
        await wait_disconnected(host)
        check(attempts(db, target)[waiting["operationId"]][0] is None, "cancelled before publication")
    finally:
        host.release.set()
    audit(db, target, "credential.cancel", peer)
    await unchanged(owner, db, target, active, None)
    denied(await cancel(peer, target, pending), 409)
    replacement = success(await prepare(owner, target))
    check(
        replacement["id"] != pending["id"] and replacement["publicKey"] != pending["publicKey"],
        "new candidate",
    )
    before = list(host.auth)
    denied(await owner.post(route, json=verify_request(pending)), 409)
    check(
        host.auth == before and record(db, "target_credentials", target) == original,
        "retired candidate rejected",
    )
    return replacement


async def publication(owner, peer, db, host, existing, pending, *, fail=None):
    target, active = existing
    base = "targets/" + target
    original = record(db, "target_credentials", target)
    try:
        body = await gate(owner, host, target, pending)
        await unchanged(peer, db, target, active, pending)
        check(attempts(db, target)[body["operationId"]] == (None, None), "catalog not verified")
        if fail:
            if fail == "version":
                db.execute("UPDATE candidate_credentials SET key_version=2 WHERE target_id=?", (target,))
                host.release.set()
                await failed(db, host, target, body, "authorization_changed")
            else:
                with fail_audit(db, "credential.rotate"):
                    host.release.set()
                    await failed(db, host, target, body, "codex_verification")
            check(record(db, "target_credentials", target) == original, "failed promotion cannot replace key")
            await unchanged(peer, db, target, active, pending)
            return
    finally:
        host.release.set()
        if fail == "version":
            db.execute("UPDATE candidate_credentials SET key_version=1 WHERE target_id=?", (target,))
    live = await online(peer, base)
    check(
        live["operationId"] == body["operationId"] and attempts(db, target)[body["operationId"]][0],
        "candidate verification committed",
    )
    await metadata(owner, db, target, active=public_view(pending["publicKey"], 2))
    check(not record(db, "candidate_credentials", target), "candidate removed")
    audit(db, target, "credential.rotate", owner)
    denied(await prepare(owner, target, 1), 409)
    denied(await peer.post(base + "/connect", json=dedicated(1)), 409)
    denied(await peer.post(base + "/connect", json=verify_request(pending)), 409)
    denied(await cancel(peer, target, pending), 409)
    successor = success(await prepare(peer, target, 2))
    check(successor["revision"] == 3, "next version uses the promoted revision")
    check(success(await cancel(peer, target, successor)) == {"accepted": True}, "cancel only the successor")
    await metadata(peer, db, target, active=public_view(pending["publicKey"], 2))
    check(
        (await online(owner, base))["connectionEpoch"] == live["connectionEpoch"], "new connection retained"
    )
    if active["kind"] == "public_only":
        db.execute("UPDATE target_credentials SET revision=3 WHERE target_id=?", (target,))
        reply = await peer.get(base + "/threads")
        check(reply.status_code in (403, 409), "retired promoted key cannot read the catalog")
        error(reply, reply.status_code)
        await wait_disconnected(host)
    else:
        await disconnect(owner, base, host, live)


async def prefer_password(owner, peer, db, host):
    base, live = await generated(owner, host, db, True)
    target = live["targetId"]
    active = success(await owner.get(base + "/credentials"))["active"]
    await disconnect(owner, base, host, live)
    before = record(db, "target_passwords", target)
    pending = success(await prepare(owner, target))
    host.auth.clear()
    await publication(owner, peer, db, host, (target, active), pending)
    check({m for _, m in host.auth} == {"key"}, "explicit promotion used only the staged key")
    check(before == record(db, "target_passwords", target), "password left intact")
    host.auth.clear()
    selected = await reconnect(peer, base, host, "password")
    await disconnect(owner, base, host, selected)


async def run(root, binary, dist, promote):
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def start():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    first, password, admin_password = (secrets.token_urlsafe(24) for _ in range(3))
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(Host(root / str(n)).listen()) for n in range(3 if promote else 2)
        ]
        one, two = hosts[:2]
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        with start() as (bootstrap, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, bootstrap) as admin:
                await rotate(admin, bootstrap, admin_password)
                success(await admin.post(USERS, json=dict(username="operator", password=first)))
                async with login(url, cert.parent, first, "operator") as owner:
                    await rotate(owner, first, password)
                    async with login(url, cert.parent, password, "operator") as peer:
                        existing = await enroll(owner, one)
                        pending = await stage(owner, peer, admin, db, path, one, existing, rust=bool(binary))
                        other = await enroll(owner, two, generate=False)
                        other_pending = await stage(
                            owner, peer, admin, db, path, two, other, rust=bool(binary)
                        )
                        check(pending["id"] != other_pending["id"], "independent rotations")
        check(b"BEGIN OPENSSH PRIVATE KEY" not in path.read_bytes(), "private keys not persisted in clear")
        with start() as (_, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with (
                login(url, cert.parent, admin_password) as admin,
                login(url, cert.parent, password, "operator") as owner,
                login(url, cert.parent, password, "operator") as peer,
            ):
                target, active = existing
                check(success(await prepare(peer, target)) == pending, "reuse after restart")
                await metadata(owner, db, target, active=active, candidate=pending)
                encrypted(db, path, target, pending)
                check(not one.auth and not two.auth, "pending candidates not used on login")
                print(
                    "PASS staged rotation, concurrent reuse, original key, public-only and restart",
                    flush=True,
                )
                if promote:
                    replacement = await cancellation(
                        owner, peer, admin, db, one, existing, pending, rust=bool(binary)
                    )
                    await publication(owner, peer, db, one, existing, replacement)
                    await publication(owner, peer, db, two, other, other_pending, fail="version")
                    if binary:
                        await publication(owner, peer, db, two, other, other_pending, fail="audit")
                    await publication(owner, peer, db, two, other, other_pending)
                    await prefer_password(owner, peer, db, hosts[2])
                    print("PASS promoted key revocation and saved password priority", flush=True)
                    print(
                        "PASS candidate rejection, cancellation, late version changes and verified promotion",
                        flush=True,
                    )
                else:
                    one.client = asyncssh.import_public_key(active["publicKey"])
                    live = await verify(owner, one, db, target)
                    await unchanged(peer, db, target, active, pending)
                    await disconnect(owner, "targets/" + target, one, live)
                    print("PASS original dedicated key still authenticates during rotation", flush=True)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "dedicated key rotation", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="Omit for Python only")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument(
        "--promote",
        action="store_true",
        help="Also exercise candidate authentication, cancellation and promotion",
    )
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)) if args.binary else (None,):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), args.promote))
    finish()
