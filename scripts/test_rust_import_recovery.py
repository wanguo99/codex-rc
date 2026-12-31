"""INT-016. Restore genuine Python owner bindings on a released, isolated Rust copy."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from pathlib import Path
import secrets
import shutil
import sqlite3
import tempfile
import time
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
REVALIDATE = ("stale_operation", "missing_operation", "pending_check", "changed_account", "missing_revision")
NO_TRANSFER = ("changed_account", "missing_revision")
TEMPORARY = ("temporary_check", "temporary_limit", "temporary_margin")
CHECKPOINTS = ("pending_check", "cleared_check", *TEMPORARY)
CASES = (
    *REVALIDATE,
    "cleared_check",
    *TEMPORARY,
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


def prepare_checks(source, case):
    # Same-schema enrollment does not create an upgrade checkpoint.
    # Modify only our stopped, disposable enrollment, before sealing the backup.
    if case not in REVALIDATE + CHECKPOINTS:
        return
    with closing(sqlite3.connect(source / DB)) as db, db:
        if case in CHECKPOINTS:
            db.execute("""CREATE TABLE IF NOT EXISTS restore_connection_checks (
                workspace_id TEXT NOT NULL,user_id TEXT NOT NULL,target_id TEXT NOT NULL,
                PRIMARY KEY(workspace_id,user_id,target_id))""")
            db.execute("""INSERT INTO restore_connection_checks
                SELECT workspace_id,user_id,target_id FROM approved_bindings""")
            check(db.execute("SELECT count(*) FROM restore_connection_checks").fetchone() == (1,), "scope")
            if case == "cleared_check":
                db.execute("DELETE FROM restore_connection_checks")
            if case == "temporary_check":
                # A previous enrollment plus the four new logins would
                # exceed the real four-attempt window. Model an older
                # import without changing any post-restore timestamps.
                previous = db.execute("""UPDATE connection_attempts
                    SET created_at=created_at-3600,verified_at=verified_at-3600
                    WHERE verified_at IS NOT NULL""")
                password = db.execute("UPDATE target_passwords SET updated_at=updated_at-3600")
                check(previous.rowcount == password.rowcount == 1, "one earlier enrollment")
        elif case == "missing_revision":
            updated = db.execute("""UPDATE target_recovery SET password_revision=NULL
                WHERE policy='enabled' AND password_revision IS NOT NULL AND key_revision IS NULL""")
            check(updated.rowcount == 1, "remove only the saved credential proof")
        else:
            old = str(uuid4()) if case == "stale_operation" else None
            updated = db.execute("UPDATE target_recovery SET operation_id=? WHERE policy='enabled'", (old,))
            check(updated.rowcount == 1, "only the operation proof changes")


def checkpoint(state, pending):
    with StateRepository.inspect(state / DB) as db:
        rows = db.execute("""SELECT count(*) FROM restore_connection_checks
            JOIN approved_bindings USING(workspace_id,user_id,target_id)""").fetchone()[0]
        check(rows == int(pending), "owner and binding checkpoint")


def extended_grant(state):
    with StateRepository.inspect(state / DB) as db:
        return tuple(
            db.execute("""SELECT revision,binding_digest,password_revision,key_revision,
                operation_id FROM target_recovery WHERE policy='enabled'""").fetchone()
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


def ordinary_window(state, base, host, count):
    # Include the imported Python enrollment, excluded from the host counters.
    with StateRepository.inspect(state / DB) as db:
        row = db.execute(
            """SELECT count(*),count(verified_at) FROM connection_attempts
            WHERE target_id=? AND created_at>? AND error_code IS NOT 'manual_disconnect'
            AND operation_id NOT GLOB 'recovery-*'""",
            (base.split("/")[-1], time.time() - 300),
        ).fetchone()
    check(tuple(row) == (count, count), "ordinary attempts and verifications in the same window")
    check(len(host.auth) == len(host.paths) == count - 1, "post-import authentications and tunnels")
    checkpoint(state, False)


async def last_slot(client, host, base, url, cert, manual):
    status = success(await client.get(base + "/status"))
    check(status["state"] == "offline" and status["errorCode"] is None, "GET before final slot")
    ordinary_window(cert.parent, base, host, 3)
    await workspace(client, url, cert)
    restored = await settled(client, base, "online")
    check(
        restored["operationId"] != manual["operationId"]
        and restored["connectionEpoch"] != manual["connectionEpoch"],
        "E00 uses final ordinary slot",
    )
    check(success(await client.get("threads"))["items"][0]["available"], "verified directory")
    await workspace(client, url, cert)
    again = await settled(client, base, "online")
    check(
        again["operationId"] == restored["operationId"]
        and again["connectionEpoch"] == restored["connectionEpoch"],
        "deduplicated final E00",
    )
    ordinary_window(cert.parent, base, host, 4)


async def legacy(root, port, binary, client, host, base, url, password, case):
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
        if case in ("temporary_limit", "temporary_margin"):
            ordinary_window(cert.parent, base, host, 3)
        elif case == "temporary_check":
            checkpoint(cert.parent, False)
    await wait_disconnected(host)
    if case == "temporary_margin":
        # Reuse the device to avoid consuming a slot with another H020.
        with start_rust(root, port, binary) as (_, cert, _):
            await last_slot(client, host, base, url, cert, manual)
        return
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
            if case == "temporary_limit":
                ordinary_window(cert.parent, base, host, 4)
            await workspace(fresh, url, cert)
            if case == "temporary_limit":
                failed = await settled(fresh, base, "failed")
                check(
                    failed["errorCode"] == "codex_verification" and not failed["connectionEpoch"],
                    "E00 cannot make a fifth ordinary attempt",
                )
                ordinary_window(cert.parent, base, host, 4)
                return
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
    elif case not in ("legacy", "retired", *TEMPORARY):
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
    if case in ("enabled", "key", "cleared_check", "identity", "pin"):
        ok = case in ("enabled", "key", "cleared_check")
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


async def revalidate(client, host, base, url, cert, case):
    state = cert.parent
    await workspace(client, url, cert)
    await asyncio.sleep(3.4)
    status = success(await client.get(base + "/status"))
    check(
        status["state"] == "offline"
        and status["errorCode"] == VERIFY_IMPORT
        and not status["manuallyDisconnected"]
        and not status["connectionEpoch"]
        and not host.auth
        and not host.paths,
        "an incomplete operation or pending checkpoint blocks login, WSS and delayed recovery",
    )
    if case in CHECKPOINTS:
        checkpoint(state, True)
    if case in TEMPORARY:
        check(status["recoveryPolicy"] == "legacy", "legacy import")
        original = host.password
        host.password = secrets.token_urlsafe(24)
        try:
            await connect(client, base, credential(password=host.password, remember=False))
            await online(client, base)
        finally:
            host.password = original
        check(len(host.auth) == 1, "one temporary authentication")
        checkpoint(state, True)
        return
    check(status["recoveryPolicy"] == "enabled", "preserve extended policy")
    grant = extended_grant(state)
    if case == "changed_account":
        host.account = "different"
    manual = await reconnect(client, base, "online")
    check(
        manual["recoveryPolicy"] == "enabled"
        and manual["recoveryRevision"] == status["recoveryRevision"]
        and not manual["errorCode"]
        and len(host.auth) == len(host.paths) == 1,
        "H075 uses the original password once",
    )
    operation = None if case in NO_TRANSFER else manual["operationId"]
    check(extended_grant(state) == (*grant[:-1], operation), "H075 cannot transfer the original grant")
    if case == "pending_check":
        checkpoint(state, False)
    return manual


async def restart_extended(root, port, binary, client, host, base, url, case, manual):
    await wait_disconnected(host)
    with start_rust(root, port, binary) as (_, cert, _):
        await workspace(client, url, cert)
        if case in NO_TRANSFER:
            await asyncio.sleep(3.4)
            status = success(await client.get(base + "/status"))
            check(status["state"] == "offline" and status["errorCode"] == VERIFY_IMPORT, "no grant transfer")
            check(len(host.auth) == len(host.paths) == 1, "no inherited extended recovery")
            return
        restored = await settled(client, base, "online")
        check(
            restored["connectionEpoch"] != manual["connectionEpoch"]
            and not restored["errorCode"]
            and restored["operationId"] != manual["operationId"]
            and restored["recoveryPolicy"] == "enabled"
            and len(host.auth) == len(host.paths) == 2,
            "verified original credential restores extended policy after restart",
        )
        if case == "pending_check":
            checkpoint(cert.parent, False)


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
    prepare_checks(source, case)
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
        if case in CHECKPOINTS:
            checkpoint(state, case != "cleared_check")
        with start_rust(root, port, binary) as (_, cert, _):
            await asyncio.sleep(0.4)
            check(host.channels.opened == before, "no attempt before new authentication")
            client = await stack.enter_async_context(login(url, state, password, "worker"))
            current = success(await client.get("auth/session"))
            for key in ("user", "workspace"):
                check(current[key]["id"] == identity[key]["id"], "same owner scope")
            check(current["deviceId"] != identity["deviceId"], "new authenticated device")
            if case in REVALIDATE or case in TEMPORARY:
                manual = await revalidate(client, host, base, url, cert, case)
            elif case in UNPROVEN:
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
        if case in REVALIDATE:
            await restart_extended(root, port, binary, client, host, base, url, case, manual)
        if case in ("legacy", "explicit_legacy", *TEMPORARY):
            await legacy(root, port, binary, client, host, base, url, password, case)
            if case == "temporary_check":
                checkpoint(state, False)
                with StateRepository.inspect(state / DB) as db:
                    times = db.execute(
                        "SELECT created_at FROM connection_attempts ORDER BY created_at"
                    ).fetchall()
                    check(len(times) == 5 and times[1][0] - times[0][0] > 300, "four new attempts")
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
