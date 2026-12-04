#!/usr/bin/env python3
"""Launch two immutable release trees against isolated private TLS/config fixtures."""

from __future__ import annotations

import argparse
import asyncio
import ipaddress
import json
import os
import socket
import ssl
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from websockets.asyncio.server import unix_serve

from codex_rc.central.config import initialize_private_directory
from codex_rc.central.repository import CentralRepository
from codex_rc.local_account import write_local_account
from codex_rc.passwords import hash_password

PASSWORD = "synthetic-dual-install-fixture"


def port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def certificate(root):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "isolated fixture")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    key_path, cert_path = root / "tls.key", root / "tls.crt"
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    key_path.chmod(0o600)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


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
        repo.bootstrap_admin("fixture-central", hash_password(PASSWORD))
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
    parser.add_argument("--ports", type=int, nargs=2, metavar=("LOCAL", "CENTRAL"))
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
