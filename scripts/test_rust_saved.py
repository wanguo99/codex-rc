"""P1-04. Exercise owner-bound password changes and public-only keys on disposable targets."""

import argparse
import asyncio
from contextlib import closing, contextmanager
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import UUID, uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import USERS, rotate
from test_rust_credential_setup import Host, attempts, connect, credential, disconnect, online
from test_rust_key_limits import denied, stored
from test_rust_lifecycle import error, wait_disconnected
from test_rust_target_admission import audit
from test_rust_vault import public_view


@contextmanager
def fail_audit(db, action):
    # Rust keeps successful credential mutations in the same transaction as
    # their audit event. The reference emits its audit after the mutation.
    db.execute(f"""CREATE TRIGGER fixture_audit BEFORE INSERT ON audit WHEN NEW.action='{action}'
                  BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    try:
        yield
    finally:
        db.execute("DROP TRIGGER fixture_audit")


def saved(revision):
    return dict(method="saved_password", operationId=str(uuid4()), revision=revision)


def forget(actor, base, revision):
    return actor.delete(base + "/saved-password", params={"revision": revision})


async def metadata(actor, base):
    return success(await actor.get(base + "/credentials"))["savedPassword"]


async def failed(db, host, target, request, expected):
    async def complete():
        result = attempts(db, target).get(request["operationId"])
        return result if result and result[1] else None

    result = await eventually(complete)
    check(result == (None, expected), ("connection failure", expected, result[1]))
    await wait_disconnected(host)


async def enroll(actor, view, db, host):
    def empty():
        for table in (
            "targets",
            "approved_bindings",
            "target_grants",
            "target_passwords",
            "connection_attempts",
        ):
            check(not db.execute(f"SELECT 1 FROM {table}").fetchone(), "unpublished " + table)

    bad = host.enrollment()
    bad["credential"]["password"] = secrets.token_urlsafe(32)
    error(await actor.post(ENROLL, json=bad), 409)
    empty()
    db.execute("""CREATE TRIGGER fixture_password BEFORE INSERT ON target_passwords
                  BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    try:
        error(await actor.post(ENROLL, json=host.enrollment()), 503)
        empty()
    finally:
        db.execute("DROP TRIGGER fixture_password")
    await wait_disconnected(host)
    host.release.clear()
    body = host.enrollment()
    pending = asyncio.create_task(actor.post(ENROLL, json=body))
    try:
        await asyncio.wait_for(host.waiting.wait(), 6)
        empty()
    finally:
        host.release.set()
    link = success(await pending)
    target = link["targetId"]
    base = "targets/" + target
    previous = stored(db, target)
    revision = (await metadata(actor, base))["revision"]
    check(
        previous and UUID(revision) and attempts(db, target)[body["credential"]["operationId"]][0],
        "verified first password",
    )
    audit(db, view, "target.self_enroll", target)
    error(await actor.post(ENROLL, json=host.enrollment()), 409)
    check(stored(db, target) == previous, "duplicate enrollment cannot replace password")
    await disconnect(actor, base, host, link)
    return target, revision


async def update(actor, peer, admin, view, db, host, *, candidate):
    target, old = await enroll(actor, view, db, host)
    base = "targets/" + target
    original = stored(db, target)
    bad = credential(password=secrets.token_urlsafe(24), remember=True)
    await connect(actor, base, bad)
    await failed(db, host, target, bad, "ssh_authentication")
    check(stored(db, target) == original, "failed verification preserves password")

    host.password = secrets.token_urlsafe(24)
    host.waiting.clear()
    host.release.clear()
    request = credential(password=host.password, remember=True)
    try:
        await connect(actor, base, request)
        await asyncio.wait_for(host.waiting.wait(), 6)
        check(
            stored(db, target) == original and (await metadata(peer, base))["revision"] == old,
            "pending replacement hidden",
        )
    finally:
        host.release.set()
    ready = await online(actor, base)
    current = (await metadata(peer, base))["revision"]
    check(UUID(current) != UUID(old) and stored(db, target) != original, "fresh revision")
    await disconnect(peer, base, host, ready)

    before = list(host.auth)
    denied(await actor.post(base + "/connect", json=saved(old)), 409)
    denied(await forget(actor, base, "bad"), 422, "INVALID_REQUEST")
    denied(await forget(actor, base, old), 409)
    error(await forget(admin, base, current), 404)
    error(await admin.post(base + "/connect", json=saved(current)), 404)
    check(before == host.auth, "rejections without SSH")
    request = saved(current)
    await connect(peer, base, request)
    ready = await online(peer, base)
    check(
        host.auth != before and (await metadata(actor, base))["revision"] == current,
        "explicit remembered login",
    )
    policy = dict(
        policy="enabled", expectedRevision=ready["recoveryRevision"], connectionEpoch=ready["connectionEpoch"]
    )
    enabled = success(await peer.post(base + "/recovery", json=policy))
    check(enabled["recoveryPolicy"] == "enabled", "recovery enabled")
    if candidate:
        previous = stored(db, target)
        with fail_audit(db, "password.forget"):
            error(await forget(actor, base, current), 503)
        check(stored(db, target) == previous, "failed deletion audit rolls back")
    results = await asyncio.gather(*(forget(device, base, current) for device in (actor, peer)))
    check(sorted(r.status_code for r in results) == [200, 409], "one password deletion")
    winner = 0 if results[0].status_code == 200 else 1
    check(success(results[winner]) == {"accepted": True}, "forgotten")
    denied(results[1 - winner], 409)
    audit(db, view | {"deviceId": (actor, peer)[winner].headers["X-RC-Device"]}, "password.forget", target)
    check(await metadata(actor, base) is None and not stored(db, target), "password removed")
    live = await online(actor, base)
    check(
        live["connectionEpoch"] == ready["connectionEpoch"] and host.channels, "healthy connection preserved"
    )
    check(
        live["recoveryPolicy"] == "enabled" and live["recoveryRevision"] == enabled["recoveryRevision"],
        "forget preserves explicit recovery choice",
    )
    if candidate:
        recovery = db.execute(
            """SELECT password_revision,operation_id,generation,step,next_at
                               FROM target_recovery WHERE target_id=?""",
            (target,),
        ).fetchone()
        check(recovery == (None, None, None, 0, None), "deleted proof cannot authorize a recovery plan")
    await disconnect(actor, base, host, live)
    before = list(host.auth)
    denied(await peer.post(base + "/connect", json=saved(current)), 409)
    denied(
        await peer.post(base + "/reconnect", json={"operationId": str(uuid4())}),
        409,
        "SAVED_SSH_CREDENTIALS_UNAVAILABLE",
    )
    check(before == host.auth, "no restoration from deleted password")
    print(
        "PASS atomic enrollment, verified replacement, explicit use, versioned deletion and audit", flush=True
    )
    return target


async def public_only(actor, admin, view, db, host, target, *, candidate):
    base = "targets/" + target
    route = base + "/credentials"
    before = list(host.auth)
    original = attempts(db, target)
    public = host.client.export_public_key().decode().strip()

    def form(key):
        return dict(method="public_only", publicKey=key)

    error(await admin.post(route, json=form(public)), 404)
    for key in ("", "x" * 2049):
        denied(await actor.post(route, json=form(key)), 422, "INVALID_REQUEST")
    for key in (
        public + "\n" + public,
        public.replace("ssh-ed25519", "ssh-rsa"),
        "ssh-ed25519 invalid",
        host.client.export_private_key().decode(),
        public + " PRIVATE KEY",
    ):
        denied(await actor.post(route, json=form(key)), 422)
    check(not db.execute("SELECT 1 FROM target_credentials").fetchone(), "no invalid key stored")
    if candidate:
        with fail_audit(db, "credential.register"):
            error(await actor.post(route, json=form(public)), 503)
        check(
            not db.execute("SELECT 1 FROM target_credentials").fetchone(),
            "failed registration audit rolls back",
        )
    expected = public_view(public, kind="public_only")
    response = await actor.post(route, json=form("\t" + public + "   fixture comment  \n"))
    check(response.status_code == 201 and success(response) == expected, "public identity without comment")
    denied(await actor.post(route, json=form(public)), 409)
    denied(await actor.post(route, json={}), 409)
    row = db.execute(
        """SELECT kind,revision,public_key,key_version,nonce,ciphertext
                      FROM target_credentials WHERE target_id=?""",
        (target,),
    ).fetchone()
    check(row == ("public_only", 1, public, 1, None, None), "no private material")
    check(success(await actor.get(route))["active"] == expected, "canonical metadata")
    audit(db, view, "credential.register", target)
    body = dict(method="dedicated", operationId=str(uuid4()), revision=1)
    denied(await actor.post(base + "/connect", json=body), 409)
    denied(
        await actor.post(base + "/reconnect", json={"operationId": str(uuid4())}),
        409,
        "SAVED_SSH_CREDENTIALS_UNAVAILABLE",
    )
    check(host.auth == before and attempts(db, target) == original, "public-only cannot sign")
    print(
        "PASS public-only validation, fingerprint, single registration audit and no authentication",
        flush=True,
    )


async def revoke(actor, peer, other, view, db, host):
    link = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
    target = link["targetId"]
    base = "targets/" + target
    check(not stored(db, target) and await metadata(actor, base) is None, "opt out")
    await disconnect(actor, base, host, link)
    request = credential(password=host.password, remember=True)
    await connect(actor, base, request)
    ready = await online(actor, base)
    revision = (await metadata(actor, base))["revision"]
    previous = stored(db, target)
    await disconnect(actor, base, host, ready)
    host.password = secrets.token_urlsafe(24)
    for device in (peer, other):
        host.waiting.clear()
        host.release.clear()
        request = credential(password=host.password, remember=True)
        try:
            await connect(device, base, request)
            await asyncio.wait_for(host.waiting.wait(), 6)
            check(stored(db, target) == previous, "old credential still visible")
            if device is peer:
                success(await peer.post("auth/logout", json={}))
            else:
                check(
                    success(await forget(actor, base, revision)) == {"accepted": True},
                    "forget during verification",
                )
        finally:
            host.release.set()
        await failed(db, host, target, request, "authorization_changed")
        if device is peer:
            check(stored(db, target) == previous, "revoked device cannot publish")
            error(await forget(peer, base, revision), 401)
    check(
        not stored(db, target) and await metadata(actor, base) is None,
        "late verification cannot undo deletion",
    )
    audit(db, view, "password.forget", target)
    print("PASS opt-out, device logout and deletion during in-flight replacement", flush=True)


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    initial, password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    async with Host(root / "first").listen() as one, Host(root / "second").listen() as two:
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in (one, two)))
        pins.chmod(0o600)
        start = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with start as (bootstrap, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            async with login(url, cert.parent, bootstrap) as admin:
                await rotate(admin, bootstrap, secrets.token_urlsafe(24))
                if binary:
                    with fail_audit(db, "target.self_enroll"):
                        error(await admin.post(ENROLL, json=one.enrollment()), 503)
                    await wait_disconnected(one)
                    check(
                        not db.execute("SELECT 1 FROM targets").fetchone(),
                        "failed enrollment audit rolls back",
                    )
                success(await admin.post(USERS, json=dict(username="operator", password=initial)))
                async with login(url, cert.parent, initial, "operator") as actor:
                    view = await rotate(actor, initial, password)
                    async with (
                        login(url, cert.parent, password, "operator") as peer,
                        login(url, cert.parent, password, "operator") as other,
                    ):
                        target = await update(actor, peer, admin, view, db, one, candidate=bool(binary))
                        await public_only(actor, admin, view, db, one, target, candidate=bool(binary))
                        await revoke(actor, peer, other, view, db, two)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", "saved passwords and registered public keys", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="Omit for Python only")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)) if args.binary else (None,):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
