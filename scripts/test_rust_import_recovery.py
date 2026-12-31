"""INT-016. Restore genuine Python owner bindings on a released, isolated Rust copy."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from pathlib import Path
import secrets
import shutil
import sqlite3
import tempfile
from unittest.mock import patch
from uuid import uuid4

import asyncssh

from codex_rc.recovery import reconcile
from codex_rc.server.backup import stage_restore, verify_backup
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import StateRepository
from fixture_tls import certificate
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import USERS, rotate
from test_rust_credential_setup import Host, connect, credential, disconnect, online
from test_rust_extended_recovery import authorize, configure
from test_rust_lifecycle import wait_disconnected
from test_rust_manual_stop import settled
from test_rust_python_import import (
    DB,
    RECOVERY,
    ROLLBACK,
    ZERO,
    inspect_restore,
    reconcile_cli,
    run_import,
    untouched,
)
from test_rust_recovery_start import workspace
from test_rust_saved import forget, metadata
from test_rust_saved_selection import generated

VERIFY_IMPORT = "import_verification_required"
UNPROVEN = ("legacy", "retired", "explicit_legacy")
CASES = (
    "retired",
    "switched",
    "legacy",
    "explicit_legacy",
    "legacy_stop",
    "enabled",
    "key",
    "identity",
    "pin",
    "revoked",
    "disabled",
    "stop",
    "forgot",
    "replaced",
)


def evidence(state, *, original=False):
    with StateRepository.inspect(state / DB) as db:
        check(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "database integrity")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "binding references")
        for query in ("web_sessions", "devices WHERE revoked_at IS NULL"):
            check(bool(db.execute("SELECT 1 FROM " + query).fetchone()) == original, "login quarantine")
        return [
            [tuple(row) for row in db.execute("SELECT * FROM " + table + " ORDER BY rowid")]
            for table in (
                "targets",
                "approved_bindings",
                "target_grants",
                "target_passwords",
                "target_credentials",
                "connection_attempts",
                "target_recovery",
            )
        ]


def release(binary, source, state, *, revoke):
    proof = evidence(source, original=True)
    isolated = dict(authorization="isolated", conflicts=[], changes=ZERO)
    report = run_import(binary, source, state)
    check(all(report[k] == v for k, v in isolated.items()), "isolated import")
    check(inspect_restore(state) == {"authorization": "isolated"}, "not yet released")
    check(evidence(state) == proof, "isolated owner, binding, credentials, ordered attempts and policy")
    authority = source
    if revoke:
        authority = shutil.copytree(source, state.parent / "latest")
        repo = StateRepository(authority / DB)
        with repo.db() as db:
            binding = db.execute("SELECT id FROM approved_bindings").fetchone()[0]
        TargetRegistry(repo).revoke(binding)
        isolated["changes"] = ZERO | dict(disabledTargets=1, revokedBindings=1, removedGrants=1)
    with untouched(authority):
        check(reconcile_cli(binary, authority, state) == isolated, "authorization preview")
        check(inspect_restore(state) == {"authorization": "isolated"}, "preview cannot release")
        check(
            reconcile_cli(binary, authority, state, apply=True) == isolated | {"authorization": "released"},
            "explicit release",
        )
    if revoke:
        with StateRepository.inspect(state / DB) as db:
            for table in ("target_grants", "target_passwords"):
                check(not db.execute("SELECT 1 FROM " + table).fetchone(), "revocation applied")
    else:
        check(evidence(state) == proof, "released copy changed recovery evidence")
    certificate(state)


async def rollback(root, state, source, dist, host, base, password, *, revoked):
    # Use the pre-quarantine backup, never replace either installation.
    saved = state / ROLLBACK
    (archive,) = (saved / "backups").iterdir()
    prior = root / "rollback"
    prior.mkdir(mode=0o700)
    restored = prior / source.name
    with untouched(saved):
        check(verify_backup(archive, saved / RECOVERY) == 25, "usable Python archive")
        stage_restore(archive, restored, saved / RECOVERY, upgrade_schema=True)
    check(evidence(restored) == evidence(source, original=True), "original owner and recovery history")
    preview = reconcile(restored, state / DB)
    check(preview["authorization"] == "isolated", "rollback preview")
    decision = reconcile(restored, state / DB, apply=True)
    if not revoked:
        check(
            decision == preview
            and "connection_attempts" in decision["conflicts"]
            and "target_recovery" in decision["conflicts"],
            "newer verification blocks rollback",
        )
        return
    check(
        decision == preview | {"authorization": "released"}
        and not decision["conflicts"]
        and decision["changes"] == ZERO | dict(disabledTargets=1, revokedBindings=1, removedGrants=1),
        "recheck revocation before rollback",
    )
    shutil.copyfile(root / "known_hosts", prior / "known_hosts")
    for name in ("home", "codex", "tmp"):
        (restored / name).mkdir(mode=0o700)
    certificate(restored)
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    opened = host.channels.opened
    with start_python(prior, port, dist) as (_, cert, _):
        check(cert.parent == restored, "restored instance")
        async with login(url, restored, password, "worker") as owner:
            await workspace(owner, url, cert)
            check((await owner.get(base + "/status")).status_code == 404, "no revoked target after rollback")
            check(not success(await owner.get("targets"))["items"], "revoked grant absent")
    check(host.channels.opened == opened and not host.auth, "rollback cannot dial the withdrawn binding")


async def reconnect(client, base, expected):
    operation = str(uuid4())
    reply = await client.post(base + "/reconnect", json={"operationId": operation})
    check(reply.status_code == 202, "explicit reconnect")
    result = await settled(client, base, expected)
    check(result["operationId"] == operation, "manual operation settled")
    return result


async def retired(client, host, base, url, cert, password):
    before = len(host.auth)
    host.account = "changed"
    await host.broadcast({"method": "account/updated", "params": {}})
    changed = await settled(client, base, "failed")
    check(changed["errorCode"] == "codex_account_changed", "retired native identity")
    await wait_disconnected(host)
    with StateRepository.inspect(cert.parent / DB) as db:
        policy, operation = db.execute("SELECT policy,operation_id FROM target_recovery").fetchone()
        check(policy == "legacy" and operation is None, "retire the active proof after identity change")
    # A later failed H075 must not make a retired proof eligible for a fresh login.
    accepted = host.password
    host.password = secrets.token_urlsafe(24)
    failed = await reconnect(client, base, "failed")
    check(failed["errorCode"] == "ssh_authentication", "explicit refusal")
    host.password = accepted
    check(len(host.auth) == before + 1, "one manual refusal")
    opened = host.channels.opened
    async with login(url, cert.parent, password, "worker") as fresh:
        await workspace(fresh, url, cert)
        await asyncio.sleep(0.5)
        check(
            len(host.auth) == before + 1 and host.channels.opened == opened,
            "failed manual attempt revived retired native proof",
        )
        check((await settled(fresh, base, "failed")) == failed, "failure still visible")
        check(not success(await fresh.get("threads"))["items"], "no retired directory")
        await reconnect(fresh, base, "online")
        check(len(host.auth) == before + 2, "explicit verification still possible")


async def legacy(root, port, binary, client, host, base, url, password):
    # The stock Python registration lacks an identity digest. Test all three
    # triggers before and after the owner performs an explicit verification.
    await wait_disconnected(host)
    with start_rust(root, port, binary) as (_, cert, _):
        status = success(await client.get(base + "/status"))
        check(status["state"] == "offline" and status["errorCode"] == VERIFY_IMPORT, "idle restart")
        await workspace(client, url, cert)
        await asyncio.sleep(0.4)
        check(len(host.auth) == 1, "missing proof on restart E00")
        manual = await reconnect(client, base, "online")
        check(
            manual["recoveryPolicy"] == "legacy"
            and manual["recoveryRevision"] == status["recoveryRevision"]
            and manual["errorCode"] is None
            and len(host.auth) == 2,
            "H075 verifies once and preserves policy",
        )
    await wait_disconnected(host)
    async with AsyncExitStack() as stack:
        with start_rust(root, port, binary) as (_, cert, _):
            success(await client.get("targets"))
            await asyncio.sleep(0.4)
            check(len(host.auth) == 2, "startup and GET cannot initiate default recovery")
            fresh = await stack.enter_async_context(login(url, cert.parent, password, "worker"))
            first = await settled(fresh, base, "online")
            check(len(host.auth) == 3, "one H020 authentication")
            await workspace(fresh, url, cert)
            again = await settled(fresh, base, "online")
            check(
                len(host.auth) == 3 and again["connectionEpoch"] == first["connectionEpoch"],
                "deduplicated E00",
            )
        await wait_disconnected(host)
        with start_rust(root, port, binary) as (_, cert, _):
            status = success(await fresh.get(base + "/status"))
            check(status["state"] == "offline" and status["errorCode"] is None, "no automatic startup")
            await asyncio.sleep(0.4)
            check(len(host.auth) == 3, "GET after restart")
            await workspace(fresh, url, cert)
            second = await settled(fresh, base, "online")
            check(
                len(host.auth) == 4 and second["connectionEpoch"] != first["connectionEpoch"], "restart E00"
            )
            check(success(await fresh.get("threads"))["items"][0]["available"], "verified directory")


async def enroll(owner, host, db, case):
    if case == "key":
        base, ready = await generated(owner, host, db, remember=False)
        await authorize(owner, host, db, ready, "key")
        return base
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    base = "targets/" + ready["targetId"]
    check(ready["state"] == "online" and len(host.auth) == 1, "real Python verification")
    check(not db.execute("SELECT 1 FROM target_recovery").fetchone(), "no default grant")
    if case == "disabled":
        await configure(owner, ready, "disabled")
    elif case == "legacy_stop":
        await disconnect(owner, base, host, ready)
    elif case == "explicit_legacy":
        enabled = await authorize(owner, host, db, ready, "password")
        await configure(owner, enabled, "legacy")
        proof = db.execute(
            "SELECT policy,binding_digest,password_revision,operation_id FROM target_recovery"
        ).fetchone()
        check(proof == ("legacy", None, None, None), "explicit policy without native verification")
    elif case not in ("legacy", "retired"):
        await authorize(owner, host, db, ready, "password")
        if case == "stop":
            await disconnect(owner, base, host, ready)
        if case in ("forgot", "replaced"):
            old = (await metadata(owner, base))["revision"]
            if case == "forgot":
                success(await forget(owner, base, old))
                check(await metadata(owner, base) is None, "forgotten password")
            else:
                await disconnect(owner, base, host, ready)
                host.password = secrets.token_urlsafe(24)
                await connect(owner, base, credential(password=host.password, remember=True))
                await online(owner, base)
                check((await metadata(owner, base))["revision"] != old, "real credential replacement")
                proof = db.execute(
                    "SELECT policy,password_revision,operation_id FROM target_recovery"
                ).fetchone()
                check(proof == ("enabled", old, None), "replaced password cannot inherit the old grant")
    return base


async def check_restore(client, host, base, url, cert, case):
    if case in ("enabled", "key", "identity", "pin"):
        ok = case in ("enabled", "key")
        current = await settled(client, base, "online" if ok else "failed")
        check(current["recoveryPolicy"] == "enabled", "owner's extended policy")
        if ok:
            check(current["connectionEpoch"] and not current["errorCode"], "new verified epoch")
        else:
            error = "ssh_host_identity" if case == "pin" else "codex_account_changed"
            check(current["errorCode"] == error and not current["connectionEpoch"], "identity refused")
        await workspace(client, url, cert)
        await asyncio.sleep(0.4)
        check(
            (await settled(client, base, current["state"]))["operationId"] == current["operationId"],
            "one attempt",
        )
        check(len(host.paths) == (0 if case == "pin" else 1), "single tunnel after SSH authentication")
        if case == "key":
            check(host.auth and all(method == "key" for _, method in host.auth), "dedicated key only")
        else:
            check(len(host.auth) == len(host.paths), "password authentication count")
        if ok:
            groups = success(await client.get("threads"))["items"]
            check(len(groups) == 1 and groups[0]["available"], "only the verified target publishes")
            return
    else:
        await workspace(client, url, cert)
        await asyncio.sleep(3.4)
        response = await client.get(base + "/status")
        if case == "revoked":
            check(
                response.status_code == 404 and not success(await client.get("targets"))["items"], "revoked"
            )
        else:
            status = success(response)
            check(status["state"] == "offline" and not status["connectionEpoch"], "no pending recovery")
            check(status["manuallyDisconnected"] == (case in ("stop", "legacy_stop")), "original stop intent")
            check(status["errorCode"] != VERIFY_IMPORT, "preserve owner intent or invalid credential")
            if case == "disabled":
                check(status["recoveryPolicy"] == "disabled", "disabled stays disabled")
            elif case == "legacy_stop":
                check(status["recoveryPolicy"] == "legacy", "default stop remains independent of proof")
            else:
                check(status["recoveryPolicy"] == "enabled", "owner's extended policy remains unchanged")
        check(not host.auth and not host.paths, "no eligible proof or permission")
    check(not success(await client.get("threads"))["items"], "no unverified directory")


async def exercise(root, binary, dist, host, case, listener):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    state = root / "state"
    config = root / "test.toml"
    config.write_text(
        f"port={port}\nconfig_dir='state'\nssh_known_hosts='known_hosts'\nssh_direct_only=true\n"
        "tls_cert='state/tls.crt'\ntls_key='state/tls.key'\n"
    )
    config.chmod(0o600)
    temporary, password = (secrets.token_urlsafe(24) for _ in range(2))
    with start_python(root, port, dist) as (initial, cert, path):
        source = cert.parent
        async with login(url, source, initial) as admin:
            await rotate(admin, initial, secrets.token_urlsafe(24))
            success(await admin.post(USERS, json=dict(username="worker", password=temporary)))
        async with login(url, source, temporary, "worker") as owner:
            identity = await rotate(owner, temporary, password)
            with closing(sqlite3.connect(path)) as db:
                base = await enroll(owner, host, db, case)
    await wait_disconnected(host)
    if case == "pin":
        listener.update(server_host_keys=[asyncssh.generate_private_key("ssh-ed25519")])
    if case == "identity":
        host.account = "changed"
    host.paths.clear()
    if case not in UNPROVEN:
        host.auth.clear()
    before = host.channels.opened
    async with AsyncExitStack() as stack:
        stack.enter_context(untouched(source))
        release(binary, source, state, revoke=case == "revoked")
        with start_rust(root, port, binary) as (_, cert, _):
            await asyncio.sleep(0.4)
            check(host.channels.opened == before, "no attempt before new authentication")
            client = await stack.enter_async_context(login(url, state, password, "worker"))
            current = success(await client.get("auth/session"))
            for key in ("user", "workspace"):
                check(current[key]["id"] == identity[key]["id"], "same owner scope")
            check(current["deviceId"] != identity["deviceId"], "new authenticated device")
            if case in UNPROVEN:
                offline = await settled(client, base, "offline")
                check(
                    offline["recoveryPolicy"] == "legacy"
                    and offline["errorCode"] == VERIFY_IMPORT
                    and not offline["manuallyDisconnected"]
                    and not offline["connectionEpoch"],
                    "missing proof needs owner verification",
                )
                await workspace(client, url, cert)
                await asyncio.sleep(0.4)
                check(
                    len(host.auth) == 1 and host.channels.opened == before,
                    "missing proof cannot auto-connect",
                )
                if case == "retired":
                    await reconnect(client, base, "online")
                    await retired(client, host, base, url, cert, password)
            elif case == "switched":
                recovered = await settled(client, base, "online")
                check(recovered["recoveryPolicy"] == "enabled" and len(host.auth) == 1, "extended proof")
                await configure(client, recovered, "legacy")
                await retired(client, host, base, url, cert, password)
            else:
                await check_restore(client, host, base, url, cert, case)
        if case in ("legacy", "explicit_legacy"):
            await legacy(root, port, binary, client, host, base, url, password)
        if case in ("revoked", "legacy"):
            await wait_disconnected(host)
            await rollback(root, state, source, dist, host, base, password, revoked=case == "revoked")
    check(not host.responses and not host.calls("thread/resume") and not host.calls("turn/start"), "idle")
    print("PASS import recovery", case, flush=True)


async def run(binary, dist, case):
    create = asyncssh.create_server
    listener = None

    async def listen(*args, **kwargs):
        nonlocal listener
        listener = await create(*args, **kwargs)
        return listener

    with tempfile.TemporaryDirectory() as name, private_environment(Path(name)):
        root = Path(name)
        with patch.object(asyncssh, "create_server", listen):
            async with Host(root).listen() as host:
                host.loaded.clear()
                await exercise(root, binary, dist, host, case, listener)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--case", choices=CASES, action="append")
    args = parser.parse_args()
    for case in args.case or CASES:
        asyncio.run(run(args.binary.resolve(strict=True), args.dist.resolve(strict=True), case))
    finish()
