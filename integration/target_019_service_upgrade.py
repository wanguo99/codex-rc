"""019 A/B real prepare-upgrade and explicit release of a synthetic schema-24 copy."""

import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import time

from codex_rc.passwords import hash_password
from codex_rc.recovery import inspect_restore
from codex_rc.server.backup import inspect_database, verify_backup
from codex_rc.server.config import initialize_private_directory
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.vault import CredentialVault, initialize_vault_key
from fixture_tls import certificate
from rollback_probe import BINARIES, profile, service
from runtime_pair import verify_dist
from runtime_pair_targets import Target
from rust_cli import free_port
from rust_fixture import login, success, eventually
from ssh_fixture import verify_host


def legacy(before, host, password):
    # Match main:tests/test_offline_upgrade.py, replacing only the dummy identity
    # with an ephemeral loopback SSH peer and its real host key and password.
    initialize_private_directory(before)
    repo = StateRepository(before / "central.sqlite3")
    repo.bootstrap_admin("admin", hash_password(secrets.token_urlsafe(28)))
    registry = TargetRegistry(repo)
    vault = CredentialVault(registry, initialize_vault_key(registry, before))
    with repo.db(write=True) as db:
        repo.upgrade(db, 24, allow_upgrade=True)
    encoded = hash_password(password)
    user = repo.create_user("worker", encoded)
    marker = secrets.token_hex(32)
    repo.issue(user["id"], encoded, marker, time() + 900)
    owner = repo.identity(marker)
    binding = ApprovedSSHBinding(
        "127.0.0.1", host.port, host.login, host.expected_path, host.key.export_public_key().decode()
    )
    target = registry.claim(owner, registry.approve(owner.user_id, "Alpha", binding))
    with repo.db(write=True) as db:
        saved = vault.prepare_password(db, owner, target, host.password)
        vault.commit_password(db, owner, target, saved)
        db.execute(
            "INSERT INTO connection_attempts VALUES (?, 'initial', ?, ?, NULL)", (target, time(), time())
        )
    return target, marker, saved.revision


def migrate(binary, home, host, password):
    previous, copy = home / "before", home / "state"
    target, marker, revision = legacy(previous, host, password)
    db = previous / "central.sqlite3"
    original = sha256(db.read_bytes()).digest()

    def cli(command, *flags):
        result = subprocess.run(
            [binary, command, "--data-dir", previous, "--restore-dir", copy, *flags],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
            check=True,
        )
        return json.loads(result.stdout)

    prepared = cli("prepare-upgrade")
    assert prepared["sourceSchema"] == 24 and prepared["schema"] == SCHEMA_VERSION == 25
    assert not prepared["conflicts"] and not any(prepared["changes"].values())
    assert verify_backup(previous / "backups" / prepared["backup"], previous / "backup-key") == 24
    assert inspect_restore(copy)["authorization"] == prepared["authorization"] == "isolated"
    assert inspect_database(copy / "central.sqlite3") == (25, True)
    assert StateRepository(copy / "central.sqlite3").identity(marker) is None
    assert StateRepository(db).identity(marker) is not None
    assert cli("reconcile-restore")["authorization"] == "isolated"
    assert cli("reconcile-restore", "--apply")["authorization"] == "released"
    assert sha256(db.read_bytes()).digest() == original
    assert not host.auth
    return target, revision


async def browser(url, base, password):
    child = await asyncio.create_subprocess_exec(
        "node",
        "scripts/import-ui.mjs",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        data = json.dumps(dict(url=url, password=password, base=base)).encode()
        output, errors = await asyncio.wait_for(child.communicate(data), 90)
    finally:
        if child.returncode is None:
            child.kill()
            await child.wait()
    markers = re.findall(rb"^INT import-ui (\d+) ([01]) ([01]) ([01]) (\d+) (\d+) (\d+)$", errors, re.M)
    assert len(markers) == 1
    metrics = dict(
        zip("step code expected fallback reconnect blocked errors".split(), map(int, markers[0]), strict=True)
    )
    print("UI", json.dumps(metrics), flush=True)
    assert child.returncode == 0 and output
    return output.decode()


async def exercise(home, group):
    program = BINARIES[group]
    async with Target(home / "peer", "alpha").listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        password = secrets.token_urlsafe(28)
        target, revision = migrate(program, home, host, password)
        print("PHASE upgraded", flush=True)
        base = "targets/" + target
        port = free_port()
        assert port > 1024 and port not in (6202, 7002, 8001)
        url = f"https://127.0.0.1:{port}"
        config = profile(home, "state", port)
        state = home / "state"
        certificate(state)
        async with service(program, config):
            assets = await verify_dist(url, state / "tls.crt")
            async with login(url, state, password, "worker") as actor:
                for _ in range(2):
                    status = success(await actor.get(base + "/status"))
                    assert (
                        status["state"] == "offline" and status["errorCode"] == "import_verification_required"
                    )
                    assert not status["manuallyDisconnected"] and not host.auth
                print("PHASE offline", flush=True)
                operation = await browser(url, base, password)
                online = success(await actor.get(base + "/status"))
                assert (
                    online["state"] == "online"
                    and online["operationId"] == operation
                    and not online["errorCode"]
                )
                first = online["connectionEpoch"]
                assert first and host.auth == [(host.login, "password")]
                assert (
                    success(await actor.get(base + "/credentials"))["savedPassword"]["revision"] == revision
                )
                assert host.calls("account/read")
                print("PHASE verified", flush=True)
        async with service(program, config):
            assert len(host.auth) == 1
            async with login(url, state, password, "worker") as actor:

                async def restored():
                    reply = success(await actor.get(base + "/status"))
                    if reply["state"] == "online":
                        assert not reply["errorCode"]
                        return reply["connectionEpoch"]

                second = await eventually(restored, 6)
                assert second and second != first
                assert host.auth == [(host.login, "password")] * 2
        verify_host(host)
        assert not host.unexpected and host.paths
        return dict(
            before=24,
            after=25,
            backup=24,
            initialAuth=0,
            manualAuth=1,
            afterRestart=2,
            epochs=2,
            unchangedPassword=True,
            oldSessionRevoked=True,
            assets=assets,
        )


if __name__ == "__main__":
    g = sys.argv[1]
    if not (
        __debug__
        and Path.cwd() == Path("/lab")
        and Path.home() == Path("/r/home")
        and g in ("A", "B")
        and BINARIES[g].is_file()
        and sys.argv[2:] == ["upgrade", "desktop"]
    ):
        raise SystemExit("Use target_019_service.py")
    os.umask(0o077)
    with TemporaryDirectory(dir="/r") as d:
        result = asyncio.run(exercise(Path(d), g))
    print("MIGRATION", json.dumps(result))
