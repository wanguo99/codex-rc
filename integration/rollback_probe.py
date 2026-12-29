"""Disposable two-device recovery. Only rollback_lab.py supplies the private namespace."""

import asyncio
from contextlib import redirect_stdout, asynccontextmanager
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
from uuid import uuid4
from tempfile import TemporaryDirectory

from codex_rc.config_file import configuration_environment
from codex_rc.portable import _prepare_instance
from codex_rc.server.appearance import PersonalSettings
from codex_rc.server.repository import StateRepository
from fixture_tls import certificate
from interaction_pair import InteractionTarget
from runtime_pair import probe
from rust_cli import free_port, start
from rust_contract import finish
from rust_fixture import ENROLL, eventually, login, success
from test_rust_python_import import (
    DB,
    PENDING,
    ZERO,
    inspect_restore,
    operation,
    reconcile_cli,
    run_import,
    untouched,
)

BINARIES = {group: Path("/rc") / group for group in "ABCD"}
TABLES = (
    "users",
    "workspaces",
    "targets",
    "approved_bindings",
    "target_grants",
    "target_credentials",
    "target_passwords",
    "central_operations",
    "connection_attempts",
    "target_recovery",
    "web_sessions",
)
STATES = ("unknown", "confirmed", "rejected", *PENDING)


def ledger(path):
    # The portable case has actually enrolled a target. It has separate transient connection attempts.
    with StateRepository.inspect(path) as db:
        operations = {
            row["operation_id"]: dict(row) for row in db.execute("SELECT * FROM central_operations")
        }
        claims = sorted(tuple(row) for row in db.execute("SELECT * FROM native_interaction_claims"))
        return operations, claims


def counts(root):
    with StateRepository.inspect(root / DB) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        return {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}


def profile(root, name, port):
    config = root / (name + ".toml")
    config.write_text(
        f"port={port}\nconfig_dir='{name}'\nssh_known_hosts='known_hosts'\nssh_direct_only=true\n"
    )
    return config


async def settings(client, revision, width):
    settings = PersonalSettings(
        theme="dark",
        chatWidth=width,
        statusFields=["model", "permission", "effort"],
        renderAllMessages=True,
        autoInteractionPopup=revision == 1,
        terminalPasteEnter=False,
        confirmSystemPaste=True,
        planStageOrder="unfinished",
        chatSwipeLeft="menu",
        sessionMenuActions=["plan", "search"],
        chatButtons=["terminal", "plan"],
    )
    expected = dict(revision=revision + 1, settings=settings.model_dump(mode="json"))
    reply = success(await client.put("appearance", json=expected | dict(revision=revision)))
    assert reply == expected == success(await client.get("appearance"))
    return reply


@asynccontextmanager
async def service(binary, config):
    if binary in (BINARIES["C"], BINARIES["D"]):
        with start(binary, config) as initial:
            assert initial is None
            yield
        return
    assert binary in (BINARIES["A"], BINARIES["B"])
    process = await asyncio.create_subprocess_exec(
        binary,
        "-c",
        config,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(40):
            while True:
                line = await process.stdout.readline()
                assert line and b"Initial password" not in line
                if b"is available" in line:
                    break
        yield
    finally:
        if process.returncode is None:
            process.terminate()
        _, log = await asyncio.wait_for(process.communicate(), 12)
        assert b"Application shutdown complete." in log and b"Traceback" not in log and b"ERROR:" not in log


async def baseline(source, config, port, host):
    source.mkdir(mode=0o700)
    initial = []
    with configuration_environment(config):
        _prepare_instance(source, True, initial_password=initial.append)
    url = f"https://127.0.0.1:{port}"
    async with service(BINARIES["A"], config):
        password = secrets.token_urlsafe(24)
        first = initial.pop()
        async with login(url, source, first) as client:
            assert success(await client.get("auth/session"))["mustChangePassword"]
            assert (
                await client.post("auth/password", json=dict(currentPassword=first, newPassword=password))
            ).status_code == 200
        async with login(url, source, password) as client:
            identity = success(await client.get("auth/session"))
            record = success(await client.post(ENROLL, json={**host.enrollment(), "label": host.account}))
            assert record["state"] == "online" and record["connectionEpoch"]
            assert success(await client.get("appearance")) == dict(revision=0, settings=None)
            original = await settings(client, 0, 83)
    repo = StateRepository(source / DB)
    for state in STATES:
        operation(repo, record["targetId"], identity["deviceId"], state)
    return identity, record["targetId"], password, original


def offline(source, dest, rust):
    report = run_import(rust, source, dest)
    assert report["sourceSchema"] == report["schema"] == 25 and report["personalCopied"]
    assert report["authorization"] == "isolated" and report["changes"] == ZERO and not report["conflicts"]
    assert inspect_restore(dest) == dict(authorization="isolated")
    old, claims = ledger(source / DB)
    new, recovered = ledger(dest / DB)
    assert old.keys() == new.keys() and claims == recovered
    for ident, before in old.items():
        after = new[ident]
        if before["state"] in PENDING:
            assert after["state"] == "unknown"
            before.update(state="unknown", updated_at=after["updated_at"])
        assert before == after
    assert reconcile_cli(rust, source, dest) == dict(authorization="isolated", conflicts=[], changes=ZERO)
    assert reconcile_cli(rust, source, dest, apply=True) == dict(
        authorization="released", conflicts=[], changes=ZERO
    )
    assert inspect_restore(dest) == dict(authorization="released")


async def reconnect(client, target):
    path = f"targets/{target}/reconnect"
    operation_id = str(uuid4())
    response = await client.post(path, json=dict(operationId=operation_id))
    assert response.status_code == 202 and success(response)["operationId"] == operation_id

    async def ready():
        state = success(await client.get(f"targets/{target}/status"))
        assert state["operationId"] == operation_id and state["state"] != "failed"
        return state["state"] == "online" and state["connectionEpoch"]

    await eventually(ready, 10)


async def use(root, group, host, fixture, exercise, narrow, mode_name="auto"):
    manual = mode_name == "manual"
    entry = len(host.auth)
    identity, target, password, original = fixture
    port = free_port()
    name = "restored" if group in "AB" else "imported"
    dest = root / name
    config = profile(root, name, port)
    if group in "CD":
        assert not (dest / "tls.crt").exists() and not (dest / "tls.key").exists()
        certificate(dest)
        with config.open("a") as stream:
            print("tls_cert='imported/tls.crt'\ntls_key='imported/tls.key'", file=stream)
    if mode_name == "restart":
        assert group in "CD" and exercise
        async with service(BINARIES[group], config):
            async with login(f"https://127.0.0.1:{port}", dest, password) as client:
                await reconnect(client, target)
        assert len(host.auth) == entry + 1
        entry = len(host.auth)
    mode = "python" if group in "AB" else "rust"
    async with service(BINARIES[group], config):
        async with login(f"https://127.0.0.1:{port}", dest, password) as client:
            current = success(await client.get("auth/session"))
            for field in ("user", "workspace"):
                assert identity[field]["id"] == current[field]["id"]
            assert current["deviceId"] != identity["deviceId"]
            grants = success(await client.get("targets"))["items"]
            assert [(item["id"], item["role"]) for item in grants] == [(target, "owner")]
            assert original == success(await client.get("appearance"))
            await settings(client, 1, 84)
            if exercise:
                if manual:
                    assert group in "CD"
                    await reconnect(client, target)
                report = io.StringIO()
                try:
                    with redirect_stdout(report):
                        await probe(
                            mode, port, dest / "tls.crt", password, "fe11_clients_pair.mjs", narrow=narrow
                        )
                except AssertionError:
                    if not report.getvalue() or not json.loads(report.getvalue()).get("failed"):
                        raise
                data = json.loads(report.getvalue())
                status = success(await client.get(f"targets/{target}/status"))
                diagnostic = dict(
                    state=status["state"],
                    policy=status["recoveryPolicy"],
                    manuallyDisconnected=status["manuallyDisconnected"],
                    error=bool(status["errorCode"]),
                    priorVerification=status["lastVerifiedAt"] is not None,
                    authAttempts=len(host.auth) - entry,
                    replays=host.replays,
                    manual=manual,
                    afterManualRestart=mode_name == "restart",
                    responses=len(host.responses),
                    browserLine=int(data.get("line", 0)),
                )
                if not data.get("failed"):
                    host.verify(mode)
                    assert status["state"] == "online" and len(host.auth) > entry
                return data, diagnostic


async def run(root, group, narrow, mode_name):
    reference, server = "AC" if group in "AC" else "BD"
    source, dest, restored, backup = (
        root / name for name in ("python", "imported", "restored", "pre-import")
    )
    async with InteractionTarget(root / "alpha").listen() as host:
        shutil.copyfile(host.root / "known_hosts", root / "known_hosts")
        port = free_port()
        fixture = await baseline(source, profile(root, "python", port), port, host)
        before = counts(source)
        assert before["target_grants"] == before["targets"] == before["approved_bindings"] == 1
        assert before["web_sessions"] and before["central_operations"] == len(STATES)
        assert before["target_passwords"] == before["connection_attempts"] == 1
        shutil.copytree(source, backup)
        with untouched(source), untouched(backup):
            offline(source, dest, BINARIES[server])
            imported = counts(dest)
            assert imported == before | dict(web_sessions=0)
            pair = await use(root, server, host, fixture, group == server, narrow, mode_name)
            shutil.copytree(backup, restored)
            assert counts(restored) == before and ledger(restored / DB) == ledger(backup / DB)
            rollback = await use(root, reference, host, fixture, group == reference, narrow)
            assert (pair is None) != (rollback is None)
            finish()
            observation, connection = pair or rollback
            return dict(
                restored=group,
                pair=observation,
                connection=connection,
                source=before,
                imported=imported,
                rollback=before,
                pendingConverted=len(PENDING),
                testedStates=STATES,
                profileRevisions=[0, 1, 2],
                independentInstances=True,
                authorityUnchanged=True,
            )


if __name__ == "__main__":
    if not (
        __debug__
        and Path.cwd() == Path("/lab")
        and os.environ.get("TMPDIR") == "/r"
        and sys.argv[1] in BINARIES
        and all(BINARIES[g].is_file() for g in ("AC" if sys.argv[1] in "AC" else "ABD"))
    ):
        raise SystemExit("Use rollback_lab.py")
    os.umask(0o077)
    with TemporaryDirectory(dir="/r") as work:
        print(json.dumps(asyncio.run(run(Path(work), sys.argv[1], sys.argv[2] == "touch", sys.argv[3]))))
