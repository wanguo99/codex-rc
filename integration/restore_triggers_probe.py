"""Observe H020 and E00 on an isolated ordinary user's own verified loopback target."""

import asyncio
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import sys
import tempfile
from time import monotonic

import httpx

from codex_rc.server.repository import StateRepository
from fixture_tls import certificate
import rust_contract
from rust_cli import free_port
from rust_diff import private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success, workbench
from test_rust_credential_setup import Host
from test_rust_lifecycle import wait_disconnected
from test_rust_python_import import DB, ZERO, inspect_restore, reconcile_cli, run_import, untouched
from test_rust_restore_triggers import ping

ACCOUNT = "fixture-member"
PROGRAM = Path("/rc/service")
WEB = Path("/web/dist")
WAIT = 5.0
QUIET = 0.4


def counts(state):
    with StateRepository.inspect(state / DB) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 25
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        tables = (
            "connection_attempts",
            "target_recovery",
            "target_passwords",
            "target_grants",
            "web_sessions",
        )
        result = {k: db.execute(f"SELECT COUNT(*) FROM {k}").fetchone()[0] for k in tables}
        assert result["target_grants"] == result["target_passwords"] == 1
        return result


async def owner(client):
    view = success(await client.get("auth/session"))
    assert view["authenticated"] and not view["mustChangePassword"]
    assert view["user"]["username"] == ACCOUNT and view["user"]["platformRole"] == "user"
    return view["user"]["id"], view["workspace"]["id"]


async def enrollment(url, state, host, password):
    tls = ssl.create_default_context(cafile=str(state / "tls.crt"))
    async with httpx.AsyncClient(
        base_url=url + "/api/v2/",
        verify=tls,
        trust_env=False,
        event_hooks={"response": [rust_contract.async_response]},
    ) as guest:
        result = await guest.post(
            "auth/register", headers={"Origin": url}, json=dict(username=ACCOUNT, password=password)
        )
        assert result.status_code == 201 and "set-cookie" not in result.headers
    async with login(url, state, password, ACCOUNT) as client:
        identity = await owner(client)
        assert not success(await client.get("targets"))["items"]
        saved = success(await client.post(ENROLL, json=host.enrollment(remember=True)))
        assert saved["state"] == "online" and saved["connectionEpoch"]
        assert len(host.auth) == 1 and host.auth[0][1] == "password"
        return saved, identity


def handoff(source, target):
    report = run_import(PROGRAM, source, target)
    assert report["schema"] == report["sourceSchema"] == 25
    isolated = dict(authorization="isolated", conflicts=[], changes=ZERO)
    assert all(report[k] == v for k, v in isolated.items())
    assert inspect_restore(target) == {"authorization": "isolated"}
    assert reconcile_cli(PROGRAM, source, target) == isolated
    assert reconcile_cli(PROGRAM, source, target, apply=True) == isolated | {"authorization": "released"}
    assert inspect_restore(target) == {"authorization": "released"}
    certificate(target)


def counters(host):
    return len(host.auth), host.channels.opened, len(host.calls("initialize"))


async def status(client, target):
    result = success(await client.get(f"targets/{target}/status"))
    assert result["recoveryPolicy"] == "legacy" and not result["manuallyDisconnected"]
    assert result["lastVerifiedAt"] is not None and result["targetId"] == target
    return result


async def observe(client, host, previous, before, *, connected=False):
    """Use the original 5 s settlement budget. Record a timeout without converting it into a pass."""
    start = monotonic()
    target = previous["targetId"]
    if connected:
        await asyncio.sleep(QUIET)
    reads = 0
    deadline = asyncio.timeout(WAIT)
    try:
        async with deadline:
            while True:
                last = await status(client, target)
                reads += 1
                if last["state"] == "online":
                    break
                await asyncio.sleep(0.04)
    except TimeoutError:
        if not (deadline.expired() and reads):
            raise
    elapsed = monotonic() - start
    auth, dials, initialized = (b - a for a, b in zip(before, counters(host), strict=True))
    online = last["state"] == "online"
    epoch = last.get("connectionEpoch")
    stable = bool(epoch and previous["connectionEpoch"] == epoch)
    fresh = bool(epoch and not stable and last["operationId"] != previous["operationId"])
    ok = (
        online
        and not last["errorCode"]
        and not deadline.expired()
        and (
            (connected and stable and auth == dials == 0)
            or (not connected and fresh and auth == dials == 1 and initialized > 0)
        )
    )
    return last, dict(
        ok=ok,
        state=last["state"],
        error=bool(last["errorCode"]),
        attempts=auth,
        dials=dials,
        initialized=initialized,
        epoch="same" if stable else ("new" if fresh else "none"),
        statusReads=reads,
        timedOut=deadline.expired(),
        waitMs=round(elapsed * 1000),
    )


async def subscribe(client, url, state, host, previous, *, connected=False):
    before = counters(host)
    async with workbench(client, url, state, client.headers["X-RC-Device"]) as ws:
        await ping(ws)
        last, observation = await observe(client, host, previous, before, connected=connected)
        return last, dict(observation, pong=True)


async def member(stack, url, state, password, identity, target):
    client = await stack.enter_async_context(login(url, state, password, ACCOUNT))
    assert await owner(client) == identity
    targets = success(await client.get("targets"))["items"]
    assert [(t["id"], t["role"]) for t in targets] == [(target, "owner")]
    return client


async def exercise(root, case, host):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    state = root / "state"
    config = root / "test.toml"
    public = case == "native"
    config.write_text(
        f"port={port}\nconfig_dir='state'\nssh_known_hosts='known_hosts'\nssh_direct_only=true\n"
        + ("public_registration=true\n" if public else "")
        + ("tls_cert='state/tls.crt'\ntls_key='state/tls.key'\n" if case == "imported" else "")
    )
    config.chmod(0o600)

    def python():
        return start_python(root, port, WEB, public_registration=True)

    def rust():
        return start_rust(root, port, PROGRAM)

    # Only use normal registration and login. No administrator account or stored client is supplied.
    password = secrets.token_urlsafe(24)
    begin = rust if case == "native" else python
    with begin() as (_, certificate_file, _):
        source = certificate_file.parent
        prior, identity = await enrollment(url, source, host, password)
    await wait_disconnected(host)
    original = counts(source)
    assert original["connection_attempts"] == 1
    if case == "python":
        state = source
    service = python if case == "python" else rust
    target = prior["targetId"]
    async with AsyncExitStack() as stack:
        if case == "imported":
            stack.enter_context(untouched(source))
            handoff(source, state)
        initial = counts(state)
        assert initial == (original | {"web_sessions": 0} if case == "imported" else original)
        stages = {}
        before = counters(host)
        with service() as (_, cert, _):
            assert cert.parent == state and counters(host) == before
            client = await member(stack, url, state, password, identity, target)
            after_login, stages["H020"] = await observe(client, host, prior, before)
            last, stages["extraE00"] = await subscribe(
                client, url, state, host, after_login, connected=after_login["state"] == "online"
            )
        await wait_disconnected(host)
        middle = counts(state)
        before = counters(host)
        with service() as (_, cert, _):
            assert cert.parent == state
            response = await client.get("auth/session")
            if response.status_code in (401, 403) or not success(response)["authenticated"]:
                # If the service expires this lab login, follow its contract. Never count it as E00 alone.
                fresh = await member(stack, url, state, password, identity, target)
                now, stages["reauthH020"] = await observe(fresh, host, last, before)
                _, stages["reauthE00"] = await subscribe(
                    fresh, url, state, host, now, connected=now["state"] == "online"
                )
            else:
                assert await owner(client) == identity
                assert response.json()["deviceId"] == client.headers["X-RC-Device"]
                await asyncio.sleep(QUIET)
                idle = await status(client, target)
                assert idle["state"] == "offline" and counters(host) == before
                _, stages["restartE00"] = await subscribe(client, url, state, host, last)
        await wait_disconnected(host)
        final = counts(state)
    assert not host.responses and not host.calls("thread/resume") and not host.calls("turn/start")
    assert all(method == "password" for _, method in host.auth)
    assert len(host.auth) == 1 + sum(item["attempts"] for item in stages.values())
    assert not rust_contract.placeholders
    writes = {(method, path) for method, path in rust_contract.checked if method != "GET"}
    assert writes == {("POST", "/api/v2/" + p) for p in ("auth/login", "auth/register", ENROLL)}
    rust_contract.finish()
    return dict(
        case=case,
        original=original,
        initial=initial,
        middle=middle,
        final=final,
        stages=stages,
        passed="restartE00" in stages and all(s["ok"] for s in stages.values()),
    )


async def run(case):
    assert __debug__ and os.geteuid() and case in {"python", "native", "imported"}
    assert Path.cwd() == Path("/lab") and Path(__file__).resolve() == Path("/lab/restore_triggers_probe.py")
    assert os.environ["TMPDIR"] == "/r" and {name for _, name in socket.if_nameindex()} == {"lo"}
    with tempfile.TemporaryDirectory() as name, private_environment(Path(name)):
        root = Path(name)
        async with Host(root).listen() as host:
            host.loaded.clear()
            result = await exercise(root, case, host)
    print("OBSERVED", json.dumps(result, sort_keys=True))
    return int(not result["passed"])


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(asyncio.run(run(sys.argv[1])))
