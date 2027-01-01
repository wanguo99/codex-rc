"""P1-03. Compare public credential views and encrypted storage in private loopback fixtures."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

import asyncssh
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from codex_rc.server.vault import CredentialVault, read_vault_key, versioned_aad
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import USERS, rotate
from test_rust_credential_setup import Host, attempts, disconnect
from test_rust_lifecycle import error


def public_view(public, revision=1, kind="dedicated"):
    check(
        public.startswith("ssh-ed25519 ") and public == CredentialVault.canonical_public(public),
        "canonical public key",
    )
    key = asyncssh.import_public_key(public)
    return dict(
        kind=kind,
        revision=revision,
        publicKey=public,
        fingerprint=key.get_fingerprint(),
        hasPrivateKey=kind == "dedicated",
    )


def record(db, table, target):
    return db.execute(f"SELECT * FROM {table} WHERE target_id=?", (target,)).fetchone()


async def metadata(owner, db, target, *, active=None, candidate=None, enabled=True):
    saved = CredentialVault.password_info(db, target)
    view = success(await owner.get(f"targets/{target}/credentials"))
    check(
        view == dict(active=active, candidate=candidate, savedPassword=saved, canRememberPassword=enabled),
        "exact public credential state",
    )


async def generate(owner, other, db, target, *, concurrent):
    path = f"targets/{target}/credentials"
    await metadata(owner, db, target)
    error(await other.get(path), 404)
    error(await other.post(path, json={}), 404)
    error(await owner.post(path, json={"method": "dedicated", "publicKey": "unexpected"}), 422)
    try:
        db.execute("UPDATE vault_manifest SET pending=2 WHERE id=1")
        await metadata(owner, db, target, enabled=False)
        error(await owner.post(path, json={}), 503)
        check(record(db, "target_credentials", target) is None, "no half-created key")
    finally:
        db.execute("UPDATE vault_manifest SET pending=NULL WHERE id=1")
    if concurrent:
        outcomes = await asyncio.gather(*(owner.post(path, json={"method": "dedicated"}) for _ in range(2)))
        check(sorted(r.status_code for r in outcomes) == [201, 409], "only one key generated")
        created, conflict = sorted(outcomes, key=lambda r: r.status_code)
        error(conflict, 409)
    else:
        created = await owner.post(path)
    check(created.status_code == 201, "generated")
    row = record(db, "target_credentials", target)
    view = public_view(row["public_key"])
    check(
        success(created) == view and row["kind"] == "dedicated" and row["revision"] == 1, "public fields only"
    )
    error(await owner.post(path, json={}), 409)
    check(row == record(db, "target_credentials", target), "duplicate cannot overwrite")
    await metadata(owner, db, target, active=view)
    error(await other.get(path), 404)
    events = db.execute(
        "SELECT user_id,device_id,outcome FROM audit WHERE action='credential.generate' AND object_id=?",
        (target,),
    ).fetchall()
    check(
        [tuple(e) for e in events] == [(row["user_id"], owner.headers["X-RC-Device"], "success")],
        "single generation audit",
    )
    return view


async def saved_binding(owner, db, target, other_target):
    before = attempts(db, target)
    current = record(db, "target_passwords", target)
    foreign = record(db, "target_passwords", other_target)
    path = f"targets/{target}/connect"

    async def mismatch(source, revision):
        db.execute(
            "UPDATE target_passwords SET nonce=?,ciphertext=?,revision=? WHERE target_id=?",
            (source["nonce"], source["ciphertext"], revision, target),
        )
        body = dict(method="saved_password", revision=revision, operationId=str(uuid4()))
        reply = await owner.post(path, json=body)
        error(reply, 409)
        check(reply.json()["code"] == "HTTP_409", "credential unavailable")

    try:
        # Keep the source revision intact to isolate the authorization context.
        await mismatch(foreign, foreign["revision"])
        await mismatch(current, str(uuid4()))
        check(attempts(db, target) == before, "reject before admission")
    finally:
        db.execute(
            "UPDATE target_passwords SET nonce=?,ciphertext=?,revision=? WHERE target_id=?",
            (current["nonce"], current["ciphertext"], current["revision"], target),
        )


def inspect_store(path, hosts, targets):
    """Read the stopped fixture using the original v1 authenticated data, never run migrations."""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        cipher = AESGCM(read_vault_key(path.parent))
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
        raw = path.read_bytes()
        nonces = set()
        for host, target, other in zip(hosts, targets, reversed(targets), strict=True):
            binding = record(db, "approved_bindings", target)
            password = record(db, "target_passwords", target)
            key = record(db, "target_credentials", target)
            for row in (password, key):
                check(
                    row["key_version"] == 1
                    and row["binding_id"] == binding["id"]
                    and row["workspace_id"] == binding["workspace_id"]
                    and row["user_id"] == binding["user_id"],
                    "credential ownership and version",
                )
                check(len(row["nonce"]) == 12 and row["nonce"] not in nonces, "unique nonce")
                nonces.add(row["nonce"])
            context = CredentialVault.password_aad(binding, target, password["revision"])
            clear = cipher.decrypt(password["nonce"], password["ciphertext"], context)
            check(
                secrets.compare_digest(clear, host.password.encode()) and clear not in raw,
                "encrypted password",
            )
            context = CredentialVault.aad(binding, target, 1, key["public_key"])
            private = cipher.decrypt(key["nonce"], key["ciphertext"], context)
            derived = asyncssh.import_private_key(private).export_public_key().decode()
            check(CredentialVault.canonical_public(derived) == key["public_key"], "public/private pair")
            check(private not in raw and b"BEGIN OPENSSH PRIVATE KEY" not in raw, "encrypted key only")
            other_key = record(db, "target_credentials", other)
            for changed in (
                versioned_aad(2, context),
                CredentialVault.aad(binding, target, 2, key["public_key"]),
                CredentialVault.aad(binding, target, 1, other_key["public_key"]),
                CredentialVault.aad(binding, other, 1, key["public_key"]),
                CredentialVault.aad(record(db, "approved_bindings", other), other, 1, key["public_key"]),
            ):
                try:
                    cipher.decrypt(key["nonce"], key["ciphertext"], changed)
                except InvalidTag:
                    continue
                raise AssertionError("dedicated key accepted changed context")


async def other_views(owner, admin, db, path, targets, views):
    """Seed only the metadata states needed by H056. No rotation or import endpoints exercised."""
    first, second = targets
    candidate_id = str(uuid4())
    candidate = asyncssh.generate_private_key("ssh-ed25519")
    public = CredentialVault.canonical_public(candidate.export_public_key().decode())
    binding = record(db, "approved_bindings", first)
    aad = CredentialVault.aad(binding, first, 2, public)
    nonce = secrets.token_bytes(12)
    encrypted = AESGCM(read_vault_key(path.parent)).encrypt(nonce, candidate.export_private_key(), aad)
    db.execute(
        """INSERT INTO candidate_credentials(target_id,id,revision,public_key,nonce,ciphertext,key_version)
                  VALUES(?,?,2,?,?,?,1)""",
        (first, candidate_id, public, nonce, encrypted),
    )
    await metadata(
        owner, db, first, active=views[0], candidate=dict(id=candidate_id, **public_view(public, 2))
    )
    error(await admin.get(f"targets/{first}/credentials"), 404)
    db.execute(
        "UPDATE target_credentials SET kind='public_only',nonce=NULL,ciphertext=NULL WHERE target_id=?",
        (second,),
    )
    db.execute("DELETE FROM target_passwords WHERE target_id=?", (second,))
    await metadata(admin, db, second, active=public_view(views[1]["publicKey"], kind="public_only"))
    check(not db.execute("PRAGMA foreign_key_check").fetchall(), "metadata fixture foreign keys")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def start():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    initial, password, admin_password = (secrets.token_urlsafe(24) for _ in range(3))
    async with Host(root / "one").listen() as first, Host(root / "two").listen() as second:
        hosts = first, second
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        targets, views = [], []
        with start() as (bootstrap, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, bootstrap) as admin:
                await rotate(admin, bootstrap, admin_password)
                success(await admin.post(USERS, json=dict(username="operator", password=initial)))
                async with login(url, cert.parent, initial, "operator") as owner:
                    await rotate(owner, initial, password)
                    for actor, host in ((owner, first), (admin, second)):
                        entry = success(await actor.post(ENROLL, json=host.enrollment()))
                        target = entry["targetId"]
                        targets.append(target)
                        await disconnect(actor, f"targets/{target}", host, entry)
                    auth = [list(h.auth) for h in hosts]
                    await saved_binding(owner, db, *targets)
                    views.append(await generate(owner, admin, db, targets[0], concurrent=True))
                    views.append(await generate(admin, owner, db, targets[1], concurrent=False))
                    check(views[0]["publicKey"] != views[1]["publicKey"], "different dedicated keys")
        inspect_store(path, hosts, targets)
        with start() as (_, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with (
                login(url, cert.parent, password, "operator") as owner,
                login(url, cert.parent, admin_password) as admin,
            ):
                for actor, target, view in zip((owner, admin), targets, views, strict=True):
                    await metadata(actor, db, target, active=view)
                await other_views(owner, admin, db, path, targets, views)
        check(auth == [h.auth for h in hosts], "no extra SSH authentication")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "private metadata, generation, audit, v1 binding and restart",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="Omit for Python only")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)) if args.binary else (None,):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
