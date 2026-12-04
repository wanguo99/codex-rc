#!/usr/bin/env python3
"""Launch two immutable release trees against isolated private TLS/config fixtures."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
from contextlib import closing
import sqlite3
import ssl
import tempfile
from pathlib import Path
from uuid import uuid4

import httpx
from websockets.asyncio.client import connect
from websockets.asyncio.server import unix_serve

from codex_rc.central.config import initialize_private_directory
from codex_rc.central.repository import CentralRepository
from codex_rc.local_account import write_local_account
from codex_rc.passwords import hash_password

from fixture_tls import certificate

PASSWORD = "synthetic-dual-install-fixture"


def port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


async def stop(process):
    if process and process.returncode is None:
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 10)
        except TimeoutError:
            process.kill()
            await process.wait()


async def check(args):
    with tempfile.TemporaryDirectory(prefix="codex-rc-dual-install-") as directory:
        root = Path(directory)
        local, central = root / "local", root / "central"
        local.mkdir(mode=0o700)
        initialize_private_directory(central)
        token = local / "access-token"
        token.write_text("synthetic-local-token-0123456789")
        token.chmod(0o600)
        write_local_account(local / "local-account.json", "fixture-local", PASSWORD)
        repo = CentralRepository(central / "central.sqlite3")
        owner = repo.bootstrap_admin("fixture-central", hash_password(PASSWORD))["id"]
        cert, key = certificate(root)
        if args.ports:
            local_port, central_port = args.ports
        else:
            local_port, central_port = port(), port()
            while central_port == local_port:
                central_port = port()
        path = root / "app-server.sock"
        calls = []

        async def wire(ws):
            async for raw in ws:
                msg = json.loads(raw)
                if "id" not in msg:
                    continue
                method = msg["method"]
                calls.append(method)
                if method == "initialize":
                    data = {}
                elif method in {"thread/list", "thread/loaded/list"}:
                    data = {"data": [], "nextCursor": None}
                else:
                    raise AssertionError("Unexpected native mutation or method: " + method)
                await ws.send(json.dumps({"id": msg["id"], "result": data}))

        env = {
            "HOME": str(root),
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "CODEX_HOME": str(root / "isolated-codex"),
            "CODEX_RC_TLS_CERT": str(cert),
            "CODEX_RC_TLS_KEY": str(key),
        }

        async def launch(mode, release, port_number, configured=None):
            mode_env = env | {
                "PYTHONPATH": str(release / "backend"),
                "CODEX_RC_MODE": configured or mode,
                "CODEX_RC_PORT": str(port_number),
                "CODEX_RC_ORIGINS": f"https://127.0.0.1:{port_number}",
            }
            if mode == "local":
                mode_env |= {
                    "CODEX_RC_CONFIG_DIR": str(local),
                    "CODEX_RC_SOCKET": str(path),
                    "CODEX_RC_AUTH_MODE": "password",
                }
            else:
                mode_env |= {"CODEX_RC_CENTRAL_DIR": str(central)}
            return await asyncio.create_subprocess_exec(
                str(release / ".venv/bin/python"),
                "-B",
                "-m",
                "codex_rc",
                "--mode",
                mode,
                cwd=release,
                env=mode_env,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )

        async def ready(client, version, process):
            async with asyncio.timeout(20):
                while True:
                    if process.returncode is not None:
                        raise RuntimeError(
                            f"Isolated service stopped during startup on port {client.base_url.port}"
                        )
                    try:
                        if (await client.get(f"/api/v{version}/health/ready")).status_code == 200:
                            return
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.2)

        ctx = ssl.create_default_context(cafile=str(cert))
        lo, ce = (f"https://127.0.0.1:{p}" for p in (local_port, central_port))
        lp = cp = None
        async with (
            unix_serve(wire, str(path)),
            httpx.AsyncClient(base_url=lo, verify=ctx, trust_env=False, headers={"Origin": lo}) as lc,
            httpx.AsyncClient(
                base_url=lo,
                verify=ctx,
                trust_env=False,
                headers={"Origin": lo},
                limits=httpx.Limits(max_keepalive_connections=0),
            ) as shared,
            httpx.AsyncClient(base_url=ce, verify=ctx, trust_env=False, headers={"Origin": ce}) as cc,
        ):
            try:
                lp = await launch("local", args.local_release, local_port)
                cp = await launch("central", args.central_release, central_port)
                await asyncio.gather(ready(lc, 1, lp), ready(cc, 2, cp))
                assert (await lc.get("/api/deployment")).json()["mode"] == "local"
                assert (await cc.get("/api/deployment")).json()["mode"] == "central"
                assert (await lc.get("/")).content == (
                    args.local_release / "frontend/dist/index.html"
                ).read_bytes()
                assert (await cc.get("/")).content == (
                    args.central_release / "frontend/dist/index.html"
                ).read_bytes()
                assert (
                    await lc.post(
                        "/api/v1/auth/login",
                        json={"username": "fixture-local", "password": PASSWORD, "remember": True},
                    )
                ).status_code == 200
                assert (
                    await cc.post(
                        "/api/v2/auth/login",
                        json={"username": "fixture-central", "password": PASSWORD, "remember": True},
                    )
                ).status_code == 200
                assert (await lc.get("/api/v1/auth/session")).json()["authenticated"]
                assert (await cc.get("/api/v2/auth/session")).json()["authenticated"]
                # Port does not scope browser cookies. Mode-specific names are mandatory.
                async with httpx.AsyncClient(verify=ctx, trust_env=False) as no_identity:
                    lc_cookie = lc.cookies.get("codex_rc_session")
                    cc_cookie = cc.cookies.get("codex_rc_central_session")
                    assert not (
                        await no_identity.get(
                            ce + "/api/v2/auth/session", headers={"Cookie": "codex_rc_session=" + lc_cookie}
                        )
                    ).json()["authenticated"]
                    assert not (
                        await no_identity.get(
                            lo + "/api/v1/auth/session",
                            headers={"Cookie": "codex_rc_central_session=" + cc_cookie},
                        )
                    ).json()["authenticated"]
                mismatch = await launch("central", args.central_release, central_port, "local")
                try:
                    assert await asyncio.wait_for(mismatch.wait(), 10) != 0
                finally:
                    await stop(mismatch)
                conflict = await launch("central", args.central_release, central_port)
                try:
                    assert await asyncio.wait_for(conflict.wait(), 10) != 0
                finally:
                    await stop(conflict)
                assert (await cc.get("/api/v2/health/ready")).status_code == 200
                await stop(lp)
                lp = None
                assert path.exists()
                assert (await cc.get("/api/v2/health/ready")).status_code == 200
                lp = await launch("local", args.local_release, local_port)
                await ready(lc, 1, lp)
                assert calls.count("initialize") >= 2
                assert set(calls) <= {"initialize", "thread/list", "thread/loaded/list"}
                await stop(cp)
                cp = None
                assert (await lc.get("/api/v1/health/ready")).status_code == 200
                if args.combined:
                    await stop(lp)
                    lp = None
                    config_dir = root / ".config/codex-rc"
                    config_dir.mkdir(parents=True, mode=0o700)
                    combined = config_dir / "combined.toml"
                    combined.write_text(
                        f'local = "local.toml"\ncentral = "central.toml"\nlocal_owner_user_id = "{owner}"\n'
                    )
                    combined.chmod(0o600)
                    for name, directory in (("local", local), ("central", central)):
                        profile = config_dir / f"{name}.toml"
                        values = {"mode": name, "port": local_port, "config_dir": str(directory)}
                        if name == "local":
                            values["socket"] = str(path)
                        profile.write_text("".join(f"{k} = {json.dumps(v)}\n" for k, v in values.items()))
                        profile.chmod(0o600)

                    async def combined_command(module, *arguments, release=None):
                        process_env = env if release else env | {"CODEX_RC_MODE": "combined"}
                        release = release or args.local_release
                        return await asyncio.create_subprocess_exec(
                            str(release / ".venv/bin/python"),
                            "-B",
                            "-m",
                            module,
                            *arguments,
                            env=process_env | {"PYTHONPATH": str(release / "backend")},
                            cwd=release,
                            stdout=asyncio.subprocess.DEVNULL,
                            stderr=asyncio.subprocess.DEVNULL,
                        )

                    async def assert_exits(process, success):
                        try:
                            assert (await asyncio.wait_for(process.wait(), 12) == 0) == success
                        finally:
                            await stop(process)

                    command = ("--mode", "combined", "--config", str(combined))
                    # A bound legacy listener holds no directory lock. Refuse before journal recovery.
                    target = repo.add_placeholder(owner, "fixture")
                    with repo.db(write=True) as db:
                        db.execute(
                            """INSERT INTO central_operations
                            (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at)
                            SELECT ?,workspace_id,?,'fixture-op','fixture-thread','resume','fixture','submitting',0,0
                            FROM targets WHERE id=?""",
                            (target, owner, target),
                        )

                    def operation_state():
                        with repo.db() as db:
                            return db.execute(
                                "SELECT state FROM central_operations WHERE operation_id='fixture-op'"
                            ).fetchone()[0]

                    with socket.socket() as legacy:
                        legacy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        legacy.bind(("127.0.0.1", local_port))
                        legacy.listen()
                        await assert_exits(await combined_command("codex_rc", *command), False)
                        assert operation_state() == "submitting"

                    lp = await combined_command("codex_rc", *command)
                    await asyncio.gather(ready(lc, 1, lp), ready(lc, 2, lp))
                    assert operation_state() == "unknown"
                    assert (
                        await shared.post(
                            "/api/v2/auth/login", json={"username": "fixture-central", "password": PASSWORD}
                        )
                    ).status_code == 200
                    assert (await shared.get("/api/v1/auth/session")).json()["authMethod"] == "central"
                    with repo.db(write=True) as db:
                        db.execute(
                            "UPDATE central_operations SET state='awaiting_confirmation' WHERE operation_id='fixture-op'"
                        )
                    for mode, release in (("local", args.local_release), ("central", args.central_release)):
                        await assert_exits(await launch(mode, release, central_port), False)
                    await assert_exits(await combined_command("codex_rc", *command, "--check"), True)
                    await assert_exits(
                        await combined_command("codex_rc.cli", "doctor", "--mode", "combined"), True
                    )
                    assert operation_state() == "awaiting_confirmation"
                    if args.previous_local_release:
                        await stop(lp)
                        lp = await combined_command(
                            "codex_rc",
                            "--mode",
                            "combined",
                            "--config",
                            str(config_dir / "local.toml"),
                            "--central-config",
                            str(config_dir / "central.toml"),
                            "--local-owner-user-id",
                            owner,
                            release=args.previous_local_release,
                        )
                        await asyncio.gather(ready(shared, 1, lp), ready(shared, 2, lp))
                        assert (await shared.get("/api/v1/auth/session")).json()["authMethod"] == "central"
                        assert (await shared.get("/api/v2/auth/session")).json()["authenticated"]
                    print(
                        "Combined shared login, both readiness probes, legacy-port handoff, startup locks and read-only doctor passed."
                    )
                if args.unified_local:
                    await stop(lp)
                    await stop(cp)
                    lp = cp = None
                    snapshot = root / "central-before-unified.sqlite3"
                    with (
                        closing(sqlite3.connect(central / "central.sqlite3")) as source,
                        closing(sqlite3.connect(snapshot)) as destination,
                    ):
                        source.backup(destination)
                    snapshot.chmod(0o600)
                    profile = root / "unified.toml"
                    profile.write_text(
                        "\n".join(
                            [
                                'mode = "central"',
                                'config_dir = "central"',
                                f"port = {local_port}",
                                f'origins = ["{lo}"]',
                                f'local_owner_user_id = "{owner}"',
                                f'local_socket = "{path.name}"',
                                'local_session_db = "local/remember-sessions.sqlite3"',
                            ]
                        )
                    )
                    profile.chmod(0o600)
                    lp = await asyncio.create_subprocess_exec(
                        str(args.central_release / ".venv/bin/python"),
                        "-B",
                        "-m",
                        "codex_rc",
                        "--mode",
                        "central",
                        "--config",
                        str(profile),
                        cwd=args.central_release,
                        env=env | {"PYTHONPATH": str(args.central_release / "backend")},
                    )
                    await ready(shared, 2, lp)
                    assert (await shared.get("/api/deployment")).json()["mode"] == "central"
                    assert (await shared.get("/?mode=local")).content == (
                        await shared.get("/central/")
                    ).content
                    assert (await shared.get("/api/v1/auth/session")).status_code == 404
                    assert (
                        await shared.post(
                            "/api/v2/auth/login",
                            json={"username": "fixture-central", "password": PASSWORD, "remember": True},
                        )
                    ).status_code == 200
                    native = len(calls)
                    response = await shared.post(
                        "/api/v2/local-target/connect", json={"operationId": str(uuid4())}
                    )
                    assert response.status_code == 202, response.text
                    target = response.json()["id"]
                    async with asyncio.timeout(5):
                        while True:
                            state = (await shared.get("/api/v2/targets/" + target)).json()["connectionState"]
                            assert state != "failed"
                            if state == "online":
                                break
                            await asyncio.sleep(0.1)
                    assert "initialize" in calls[native:]
                    assert (await shared.get("/api/v2/threads")).json()["items"][0]["targetId"] == target
                    cookie = shared.cookies.get("codex_rc_central_session")
                    async with connect(
                        lo.replace("https:", "wss:") + "/api/v2/events",
                        origin=lo,
                        ssl=ctx,
                        proxy=None,
                        additional_headers={"Cookie": "codex_rc_central_session=" + cookie},
                    ) as watcher:
                        async with asyncio.timeout(5):
                            changed = json.loads(await watcher.recv())
                            assert changed["type"] == "targets.changed" and target in changed["targets"]
                            assert (
                                await shared.post("/api/v2/local-target/disconnect", json={})
                            ).status_code == 200
                            while target in changed["targets"]:
                                changed = json.loads(await watcher.recv())
                    assert (await shared.get("/api/v2/health/ready")).status_code == 200
                    print("PASS: Central-only HTTPS, verified Local Unix target and legacy entry handoff")
                    await stop(lp)
                    lp = None
                    snapshot.replace(central / "central.sqlite3")
                if args.previous_local_release and args.previous_central_release:
                    await stop(lp)
                    lp = None
                    lp = await launch("local", args.previous_local_release, local_port)
                    cp = await launch("central", args.previous_central_release, central_port)
                    await asyncio.gather(ready(lc, 1, lp), ready(cc, 2, cp))
                    assert (await lc.get("/api/v1/auth/session")).json()["authenticated"]
                    assert (await cc.get("/api/v2/auth/session")).json()["authenticated"]
                    assert (await lc.get("/api/deployment")).json()["mode"] == "local"
                    assert (await cc.get("/api/deployment")).json()["mode"] == "central"
                    assert (await lc.get("/")).content == (
                        args.previous_local_release / "frontend/dist/index.html"
                    ).read_bytes()
                    assert (await cc.get("/")).content == (
                        args.previous_central_release / "frontend/dist/index.html"
                    ).read_bytes()
                    assert set(calls) <= {"initialize", "thread/list", "thread/loaded/list"}
                    print(
                        "PASS: previous release rollback with the same isolated private data and daemon fixture"
                    )
                print(
                    "PASS: independent installed local/central HTTPS, isolated authentication, conflict refusal and restart; native fixture only"
                )
            finally:
                await stop(lp)
                await stop(cp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-release", type=Path, required=True)
    parser.add_argument("--central-release", type=Path, required=True)
    parser.add_argument("--previous-local-release", type=Path)
    parser.add_argument("--previous-central-release", type=Path)
    parser.add_argument(
        "--combined",
        action="store_true",
        help="Exercise the combined service against the same isolated data.",
    )
    parser.add_argument("--ports", type=int, nargs=2, metavar=("LOCAL", "CENTRAL"))
    parser.add_argument(
        "--unified-local", action="store_true", help="Verify Central-only Local Socket enrollment."
    )
    args = parser.parse_args()
    if args.ports and (
        len(set(args.ports)) != 2 or any(not 1024 <= number <= 65535 for number in args.ports)
    ):
        parser.error("Choose two distinct, non-privileged TCP ports.")
    if bool(args.previous_local_release) != bool(args.previous_central_release):
        parser.error("Both previous release trees are required for rollback rehearsal.")
    for name in ("local_release", "central_release", "previous_local_release", "previous_central_release"):
        release = getattr(args, name)
        if release is None:
            continue
        root = release.resolve()
        if not (root / "frontend/dist/index.html").is_file() or not (root / ".venv/bin/python").is_file():
            parser.error("Release is not built.")
        setattr(args, name, root)
    asyncio.run(check(args))


if __name__ == "__main__":
    main()
