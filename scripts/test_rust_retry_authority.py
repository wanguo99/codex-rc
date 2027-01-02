"""F07-029/030. Recheck recovery grants on disposable HTTPS and loopback SSH services."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing, contextmanager
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import monotonic, time
from unittest.mock import patch
from uuid import uuid4

import asyncssh
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from codex_rc.server.vault import CredentialVault, read_vault_key
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import USERS, rotate
from test_rust_credential_setup import Host, attempts, online
from test_rust_device_switch import expire
from test_rust_lifecycle import error, wait_disconnected
from test_rust_saved_selection import generated
from test_rust_vault import record

# Keep each group within the four-enrollments-per-owner window.
GROUPS = {
    "grants": ("binding", "role", "operation", "fault"),
    "proofs": ("password", "key", "pin"),
    "workspace": ("membership",),
    "expired": ("session",),
    "transfer": ("retry",),
}


async def fixtures(stack, root, extended):
    # Retain the synthetic listener to change its actual host key between
    # connections. The web service runs in a different process, unmodified.
    listeners = {}
    create = asyncssh.create_server

    async def listen(*args, **kwargs):
        server = await create(*args, **kwargs)
        listeners[server.get_port()] = server
        return server

    hosts = {}
    with patch.object(asyncssh, "create_server", listen):
        names = (
            ("early", "late", "native", "control")
            if extended
            else (n for group in GROUPS.values() for n in group)
        )
        for name in names:
            host = Host(root / name)
            host.loaded.clear()
            hosts[name] = await stack.enter_async_context(host.listen())
    pins = root / "known_hosts"
    pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts.values()))
    pins.chmod(0o600)
    return hosts, None if extended else listeners[hosts["pin"].port]


async def provision(stack, url, tls, admin, hosts, db):
    clients, links = {}, {}
    for user, group in GROUPS.items():
        temporary, password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        success(await admin.post(USERS, json=dict(username=user, password=temporary)))
        owner = await stack.enter_async_context(login(url, tls, temporary, user))
        await rotate(owner, temporary, password)
        if user == "transfer":
            retained = password
        for name in group:
            clients[name] = owner
            host = hosts[name]
            if name == "key":
                _, links[name] = await generated(owner, host, db, False)
            else:
                links[name] = success(await owner.post(ENROLL, json=host.enrollment(True)))
            host.auth.clear()
    return clients, links, retained


async def lose(host, client, link):
    check(host.channels, "verified transport")
    for channel in list(host.channels):
        channel.abort()

    async def waiting():
        status = success(await client.get("targets/" + link["targetId"] + "/status"))
        return status if status["progress"] == "waiting" else None

    state = await eventually(waiting, seconds=2)
    check(
        state["operationId"] == link["operationId"]
        and state["state"] == "connecting"
        and state["errorCode"] == "codex_connection_lost",
        "waiting is bound to the lost operation",
    )


def change_credentials(db, path, ids, hosts):
    # Keep timestamps eligible and replace each synthetic credential with
    # valid ciphertext. Rejection must depend on the version, not bad data.
    cipher = AESGCM(read_vault_key(path.parent))
    target = ids["password"]
    binding = record(db, "approved_bindings", target)
    revision, nonce = str(uuid4()), secrets.token_bytes(12)
    aad = CredentialVault.password_aad(binding, target, revision)
    wire = cipher.encrypt(nonce, hosts["password"].password.encode(), aad)
    db.execute(
        "UPDATE target_passwords SET revision=?,nonce=?,ciphertext=? WHERE target_id=?",
        (revision, nonce, wire, target),
    )
    target = ids["key"]
    binding = record(db, "approved_bindings", target)
    key = asyncssh.generate_private_key("ssh-ed25519")
    public = CredentialVault.canonical_public(key.export_public_key().decode())
    nonce = secrets.token_bytes(12)
    wire = cipher.encrypt(nonce, key.export_private_key(), CredentialVault.aad(binding, target, 2, public))
    db.execute(
        "UPDATE target_credentials SET revision=2,public_key=?,nonce=?,ciphertext=? WHERE target_id=?",
        (public, nonce, wire, target),
    )
    hosts["key"].client = key


@contextmanager
def membership_loss(db, target):
    # Isolate a missing membership from the loss of a target grant. Only this
    # fixture writer temporarily permits an orphan, then restores the exact row.
    row = record(db, "approved_bindings", target)
    scope = (row["workspace_id"], row["user_id"])
    db.execute("PRAGMA foreign_keys=OFF")
    try:
        check(
            db.execute("DELETE FROM memberships WHERE workspace_id=? AND user_id=?", scope).rowcount == 1,
            "one membership",
        )
        yield
    finally:
        db.execute("INSERT INTO memberships VALUES(?,?,'owner')", scope)
        db.execute("PRAGMA foreign_keys=ON")


async def recheck(stack, url, tls, db, path, hosts, listener, clients, links, password):
    ids = {name: link["targetId"] for name, link in links.items()}
    retry = hosts["retry"]
    original = clients["retry"]
    base = "targets/" + ids["retry"]
    started = monotonic()
    await asyncio.gather(*(lose(host, clients[name], links[name]) for name, host in hosts.items()))
    opened = {name: host.channels.opened for name, host in hosts.items()}
    listener.update(server_host_keys=[asyncssh.generate_private_key("ssh-ed25519")])
    db.execute("UPDATE approved_bindings SET enabled=0 WHERE target_id=?", (ids["binding"],))
    db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (ids["role"],))
    db.execute(
        "INSERT INTO connection_attempts(target_id,operation_id,created_at,error_code) VALUES(?,?,?,?)",
        (ids["operation"], str(uuid4()), time(), "codex_connection_lost"),
    )
    db.execute(
        "UPDATE connection_attempts SET error_code='ssh_authentication' WHERE target_id=?", (ids["fault"],)
    )
    change_credentials(db, path, ids, hosts)
    expire(db, clients["session"])
    before = {name: attempts(db, target) for name, target in ids.items()}
    with membership_loss(db, ids["membership"]):
        # The first device leaves before the deadline. The same owner's fresh
        # login can carry a scheduled retry, but cannot start an early one.
        peer = await stack.enter_async_context(login(url, tls, password, "transfer"))
        success(await original.post("auth/logout"))
        error(await original.get(base + "/status"), 401)
        check(not retry.auth and monotonic() - started < 2.9, "device changed during backoff")

        async def restored():
            state = success(await peer.get(base + "/status"))
            return state if state["state"] == "online" else None

        restored_link = await eventually(restored, seconds=8)
        check(
            restored_link["connectionEpoch"] != links["retry"]["connectionEpoch"]
            and restored_link["operationId"].startswith("recovery-")
            and retry.channels.opened == opened["retry"] + 1
            and monotonic() - started >= 2.9,
            "one recovery after ownership recheck",
        )
        await asyncio.sleep(0.4)
        for name, host in hosts.items():
            if name in ("pin", "retry"):
                continue
            check(
                not host.auth
                and host.channels.opened == opened[name]
                and attempts(db, ids[name]) == before[name],
                ("stale recovery rejected before dialing", name),
            )
    print(
        "PASS binding, role, workspace, session, latest operation/error, password and key versions",
        flush=True,
    )

    async def host_denied():
        values = attempts(db, ids["pin"])
        return [result for op, result in values.items() if op not in before["pin"] and result[1]]

    result = await eventually(host_denied)
    check(result == [(None, "ssh_host_identity")] and not hosts["pin"].auth, ("host identity", result))
    print("PASS changed SSH host key rejected before authentication", flush=True)

    retry.waiting.clear()
    retry.release.clear()
    try:
        await lose(retry, peer, restored_link)
        await asyncio.wait_for(retry.waiting.wait(), 9)
        second = success(await peer.get(base + "/status"))
        check(
            second["operationId"] != restored_link["operationId"]
            and second["operationId"].startswith("recovery-")
            and second["state"] == "connecting",
            "new attempt after rapid loss",
        )
        # A new device during the catalog wait cannot replace the initiating
        # device of an already-admitted SSH verification.
        latest = await stack.enter_async_context(login(url, tls, password, "transfer"))
        expire(db, peer)
    finally:
        retry.release.set()
    await wait_disconnected(retry)

    async def retired():
        state = success(await latest.get(base + "/status"))
        return state if state["state"] != "connecting" else None

    state = await eventually(retired)
    check(
        state["state"] == "failed"
        and state["errorCode"] == "authorization_changed"
        and state["operationId"] == second["operationId"],
        ("in-flight initiating device expired", state["state"], state["errorCode"]),
    )
    rows = attempts(db, ids["retry"])
    check(
        len(rows) == len(before["retry"]) + 2
        and rows[second["operationId"]] == (None, "authorization_changed")
        and retry.channels.opened == opened["retry"] + 2,
        "no replacement on a different device",
    )
    print(
        "PASS valid owner handoff, rapid second loss, in-flight owner expiry and no publication", flush=True
    )


async def extended_attempts(owner, hosts, db):
    links = {}
    for name, host in hosts.items():
        if name == "control":
            base, ready = await generated(owner, host, db, False)
        else:
            ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
            base = "targets/" + ready["targetId"]
        policy = dict(
            policy="enabled",
            expectedRevision=ready["recoveryRevision"],
            connectionEpoch=ready["connectionEpoch"],
        )
        links[name] = success(await owner.post(base + "/recovery", json=policy))
        check(links[name]["recoveryPolicy"] == "enabled", "extended recovery opted in")
        host.auth.clear()

    ids = {name: link["targetId"] for name, link in links.items()}
    await asyncio.gather(*(lose(host, owner, links[name]) for name, host in hosts.items()))
    before = {name: attempts(db, target) for name, target in ids.items()}
    plans = {name: record(db, "target_recovery", target) for name, target in ids.items()}
    check(all(plan["generation"] and plan["next_at"] for plan in plans.values()), "durable retry scheduled")

    def replace(name):
        count = db.execute(
            "UPDATE target_recovery SET generation=? WHERE target_id=? AND generation=?",
            (str(uuid4()), ids[name], plans[name]["generation"]),
        ).rowcount
        check(count == 1, "replace only original generation")

    replace("early")
    hosts["native"].account = "other-synthetic-account"
    late = hosts["late"]
    late.waiting.clear()
    late.release.clear()
    try:
        await asyncio.wait_for(late.waiting.wait(), 8)
        check(len(attempts(db, ids["late"])) == len(before["late"]) + 1, "in-flight automatic attempt")
        replace("late")
    finally:
        late.release.set()

    async def settled(name):
        status = success(await owner.get("targets/" + ids[name] + "/status"))
        return status if status["state"] != "connecting" else None

    early, late, native = await asyncio.gather(
        *(eventually(lambda name=name: settled(name)) for name in ("early", "late", "native"))
    )
    check(
        early["state"] == "failed"
        and not hosts["early"].auth
        and attempts(db, ids["early"]) == before["early"],
        "superseded generation rejected before admission",
    )
    for name, status, expected in (
        ("late", late, "codex_verification"),
        ("native", native, "codex_account_changed"),
    ):
        check(
            status["state"] == "failed"
            and status["errorCode"] == expected
            and status["operationId"].startswith("recovery-")
            and attempts(db, ids[name])[status["operationId"]] == (None, expected),
            ("unpublished extended attempt", name, status["state"], status["errorCode"]),
        )
        await wait_disconnected(hosts[name])
    current = await online(owner, "targets/" + ids["control"])
    check(
        current["connectionEpoch"] != links["control"]["connectionEpoch"]
        and current["operationId"].startswith("recovery-")
        and {method for _, method in hosts["control"].auth} == {"key"},
        "unrelated eligible key still recovers",
    )
    print(
        "PASS extended generation replaced before and after dialing, native account change, healthy key",
        flush=True,
    )


async def run(root, binary, dist, extended):
    async with AsyncExitStack() as stack:
        hosts, listener = await fixtures(stack, root, extended)
        # free_port releases its socket. Bind every synthetic SSH server first
        # so none can claim the HTTPS port before the service starts.
        port = free_port()
        ports = {port, *(host.port for host in hosts.values())}
        check(
            len(ports) == len(hosts) + 1 and all(p > 1023 and p not in (7002, 8001) for p in ports),
            "independent HTTPS and SSH fixture ports",
        )
        url = f"https://127.0.0.1:{port}"
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, path = stack.enter_context(service)
        db = stack.enter_context(closing(sqlite3.connect(path, isolation_level=None)))
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        admin = await stack.enter_async_context(login(url, cert.parent, initial))
        await rotate(admin, initial, secrets.token_urlsafe(24))
        if extended:
            await extended_attempts(admin, hosts, db)
        else:
            clients, links, password = await provision(stack, url, cert.parent, admin, hosts, db)
            await recheck(stack, url, cert.parent, db, path, hosts, listener, clients, links, password)
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys restored")
        for host in hosts.values():
            check(
                not host.calls("thread/resume") and not host.calls("turn/start") and not host.responses,
                "read-only recovery",
            )
    print("PASS", "Rust" if binary else "Python", "retry authority", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="Omit for Python only")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument(
        "--extended", action="store_true", help="Run durable recovery checks in a fresh profile instead"
    )
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)) if args.binary else (None,):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), args.extended))
    finish()
