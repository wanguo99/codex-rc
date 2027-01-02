"""F24-117..120. Restart a disposable Rust HTTPS service with synthetic SSH peers."""

import argparse
import asyncio
from pathlib import Path
import secrets
import shutil

import asyncssh

from codex_rc.recovery import reconcile
from codex_rc.server.backup import verify_backup
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.vault_rotation import rotate_vault
from rust_cli import free_port
from rust_contract import finish
from rust_diff import start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate as change_password
from test_rust_credential_setup import Host, connect, credential, disconnect, online
from test_rust_dedicated import dedicated, enroll
from test_rust_key_status import check, command, isolated
from test_rust_rotation import prepare, verify_request
from test_rust_saved import metadata, saved
from test_rust_vault_rotation import RECOVERY, rotate


async def verify(actor, host, target, body, public=None):
    base = "targets/" + target
    if public:
        host.client = asyncssh.import_public_key(public)
    host.auth.clear()
    await connect(actor, base, body)
    link = await online(actor, base)
    method = "key" if public else "password"
    check(link["operationId"] == body["operationId"], "unexpected service operation")
    check(host.auth and all(name == method for _, name in host.auth), "unexpected SSH method")
    await disconnect(actor, base, host, link)


def backup(binary, path):
    report = command(binary, "backup", "--database", path)
    archive = path.parent / "backups" / report["backup"]
    check(report["restoreVerified"], "snapshot rehearsal")
    return archive


def inventory(path, active, expected):
    with StateRepository.inspect(path) as db:
        manifest = db.execute("SELECT active,pending FROM vault_manifest").fetchall()
        check([tuple(row) for row in manifest] == [(active, None)], "unexpected vault manifest")
        tables = ("target_passwords", "target_credentials", "candidate_credentials")
        for table, versions in zip(tables, expected, strict=True):
            rows = db.execute(f"SELECT key_version FROM {table} ORDER BY key_version")
            check([row[0] for row in rows] == versions, "unexpected credential versions")


async def exercise(binary, root):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(30)
    async with Host(root / "password").listen() as first, Host(root / "signer").listen() as second:
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in (first, second)))
        pins.chmod(0o600)
        with start_rust(root, port, binary) as (initial, cert, path):
            async with login(url, cert.parent, initial) as actor:
                await change_password(actor, initial, password)
                link = success(await actor.post(ENROLL, json=first.enrollment()))
                target = link["targetId"]
                base = "targets/" + target
                revision = (await metadata(actor, base))["revision"]
                await disconnect(actor, base, first, link)
                other, public = await enroll(actor, second, generate=False)
                pending = success(await prepare(actor, other))
        inventory(path, 1, ([1], [1], [1]))
        original = backup(binary, path)
        rotate(binary, path, 1)
        inventory(path, 2, ([2], [1], [2]))
        with start_rust(root, port, binary) as (initial, cert, path):
            check(initial is None, "unexpected bootstrap after rotation")
            async with login(url, cert.parent, password) as actor:
                view = success(await actor.get(f"targets/{other}/credentials"))
                check(
                    view["active"] == public and view["candidate"] == pending, "public registration changed"
                )
                check(success(await prepare(actor, other)) == pending, "candidate not reused")
                await verify(actor, second, other, verify_request(pending), pending["publicKey"])
                await verify(actor, first, target, saved(revision))
                first.password = secrets.token_urlsafe(30)
                await verify(actor, first, target, credential(password=first.password, remember=True))
                updated = (await metadata(actor, base))["revision"]
                check(updated != revision, "password revision did not advance")
                generated = success(await actor.post(base + "/credentials", json={"method": "dedicated"}))
                fresh = success(await prepare(actor, target))
        inventory(path, 2, ([2], [2, 2], [2]))
        second_archive = backup(binary, path)
        check(rotate_vault(path, 2)["complete"], "Python failed to rotate Rust ciphertext")
        inventory(path, 3, ([3], [3, 3], [3]))
        with start_rust(root, port, binary) as (initial, cert, path):
            check(initial is None, "unexpected bootstrap after Python rotation")
            async with login(url, cert.parent, password) as actor:
                view = success(await actor.get(base + "/credentials"))
                check(view["active"] == generated and view["candidate"] == fresh, "version 3 metadata")
                await verify(actor, first, target, saved(updated))
                await verify(actor, second, other, dedicated(2), pending["publicKey"])
        latest = backup(binary, path)
        for archive in (original, second_archive, latest):
            check(verify_backup(archive, path.parent / RECOVERY) == SCHEMA_VERSION, "Python backup check")
            check(
                command(binary, "verify-backup", "--backup-dir", archive)["restoreVerified"],
                "Rust backup check",
            )
        recovered = root / "recovered"
        recovered.mkdir(mode=0o700)
        state = recovered / "state"
        status = command(binary, "stage-restore", "--backup-dir", latest, "--restore-dir", state)
        check(status["authorization"] == "isolated", "staged recovery must be isolated")
        # Only the fully reconciled synthetic profile may be started. TLS and
        # host trust are supplied separately from the authenticated database.
        status = reconcile(state, path, apply=True)
        check(status["authorization"] == "released" and not status["conflicts"], "recovery conflict")
        inventory(state / path.name, 3, ([3], [3, 3], []))
        with StateRepository.inspect(state / path.name) as db:
            check(not db.execute("SELECT 1 FROM web_sessions").fetchone(), "restored login")
            check(
                not db.execute("SELECT 1 FROM devices WHERE revoked_at IS NULL").fetchone(), "restored device"
            )
        for name in ("tls.crt", "tls.key"):
            shutil.copy(path.parent / name, state / name)
        shutil.copy(pins, recovered / "known_hosts")
        with start_rust(recovered, port, binary) as (initial, cert, restored):
            check(initial is None, "unexpected bootstrap after recovery")
            async with login(url, cert.parent, password) as actor:
                await verify(actor, second, other, dedicated(2), pending["publicKey"])
                replacement = success(await prepare(actor, target))
                check(replacement["id"] != fresh["id"], "isolated candidate was reused")
        inventory(restored, 3, ([3], [3, 3], [3]))
        backup(binary, restored)
    finish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args()
    with isolated() as directory:
        asyncio.run(exercise(args.binary.resolve(strict=True), directory))
    print("Vault restarts, SSH credentials and three backup versions passed")
