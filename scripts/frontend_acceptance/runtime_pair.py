"""Private FE1 browser pair. Run once per browser and backend from the repository root.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/runtime_pair.py
Pass --rust-binary PATH for the isolated local Rust CLI embedding this same frontend/dist.
"""

import argparse
import asyncio
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import tempfile
from unittest.mock import patch

import httpx
from codex_rc.passwords import hash_password
from codex_rc.server.config import ServerConfig
from codex_rc.server.web import create_app
from fixture_tls import certificate
from obs03_page import serve

HERE = Path(__file__).resolve().parent
DIST = HERE.parents[1] / "frontend" / "dist"


async def verify_dist(origin, cert):
    """Check public files and compare negotiated, encoded bytes to the build."""
    digest = hashlib.sha256()
    encoded = hashlib.sha256()
    copies = {"br": 0, "gzip": 0}
    count = 0
    tls = ssl.create_default_context(cafile=str(cert))
    async with httpx.AsyncClient(
        base_url=origin, verify=tls, trust_env=False, headers={"Accept-Encoding": "identity"}
    ) as client:
        for path in sorted(DIST.rglob("*")):
            if not path.is_file() or path.suffix in {".br", ".gz"}:
                continue
            name = path.relative_to(DIST).as_posix()
            if name not in {"index.html", "sw.js", "manifest.webmanifest"} and not name.startswith(
                ("assets/", "icons/")
            ):
                continue
            content = path.read_bytes()
            for route in ("/", "/login") if name == "index.html" else ("/" + name,):
                response = await client.get(route)
                if response.status_code != 200 or response.content != content:
                    raise AssertionError(f"FE1-DIST mismatch: {route}")
            digest.update(name.encode() + b"\0" + hashlib.sha256(content).digest())
            for coding, suffix in (("br", ".br"), ("gzip", ".gz")):
                variant = path.with_name(path.name + suffix)
                if not variant.is_file():
                    continue
                headers = {"Accept-Encoding": coding}
                async with client.stream("GET", "/" + name, headers=headers) as stream:
                    raw = b"".join([chunk async for chunk in stream.aiter_raw()])
                    if (
                        stream.status_code != 200
                        or stream.headers.get("content-encoding") != coding
                        or raw != variant.read_bytes()
                    ):
                        raise AssertionError(f"Public asset encoding mismatch: {name} {coding}")
                encoded.update((name + suffix).encode() + b"\0" + hashlib.sha256(raw).digest())
                copies[coding] += 1
            count += 1
    if count < 2 or not (DIST / "index.html").is_file():
        raise AssertionError("FE1-DIST missing frontend build")
    return {
        "publicFiles": count,
        "manifestSha256": digest.hexdigest(),
        "compressedFiles": copies,
        "compressedSha256": encoded.hexdigest(),
    }


async def probe(mode, port, cert, password, script, *, narrow=False, synthetic_ssh=None):
    dist = await verify_dist(f"https://127.0.0.1:{port}", cert)
    process = await asyncio.create_subprocess_exec(
        "node",
        HERE / script,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        data = {"port": port, "password": password, "mode": mode, "narrow": narrow}
        if synthetic_ssh is not None:
            data["syntheticSSH"] = synthetic_ssh
        payload = json.dumps(data).encode()
        output, _ = await asyncio.wait_for(process.communicate(payload), 120)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    # Playwright errors can contain form values. Only the controlled report may be printed.
    if not output:
        raise AssertionError(f"{mode} browser produced no runtime report")
    result = json.loads(output)
    print(json.dumps(dict(result, backend=mode, **dist), ensure_ascii=False), flush=True)
    if process.returncode or result.get("failed") or not result.get("checks"):
        raise AssertionError(f"{mode} runtime pair failed")


async def python_pair(home, script="runtime_pair.mjs", prepare=None, *, public_registration=False):
    cert, key = certificate(home)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        config = ServerConfig(
            home / "private.sqlite3",
            os.urandom(32),
            frozenset({f"https://127.0.0.1:{port}"}),
            cert,
            key,
            DIST,
            port=port,
            public_registration=public_registration,
        )
        app = create_app(config)
        password = secrets.token_urlsafe(24)
        admin = app.state.repository.bootstrap_admin("admin", hash_password(password))
        if prepare:
            prepare(home, admin)
        async with serve(app, listener, cert, key):
            await probe("python", port, cert, password, script)


async def rust_pair(home, binary, script="runtime_pair.mjs", *, public_registration=False):
    from rust_cli import auth_check, free_port, start

    port = free_port()
    profile = home / "fixture.toml"
    registration = "public_registration=true\n" if public_registration else ""
    profile.write_text(f"port={port}\nconfig_dir='private'\nssh_direct_only=true\n{registration}")
    profile.chmod(0o600)
    root = home / "private"
    # Only the local binary inherits the private HOME. The browser uses its installed engine.
    with ExitStack() as stack:
        with patch.dict(os.environ, {"HOME": str(home), "PATH": os.environ["PATH"]}, clear=True):
            initial = stack.enter_context(start(binary, profile))
        if not initial:
            raise AssertionError("Expected a fresh isolated Rust instance")
        password = await asyncio.to_thread(auth_check, f"https://127.0.0.1:{port}", root, initial)
        await probe("rust", port, root / "tls.crt", password, script)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fe1-runtime-") as directory:
        home = Path(directory)
        if options.rust_binary:
            asyncio.run(rust_pair(home, options.rust_binary.resolve(strict=True)))
        else:
            asyncio.run(python_pair(home))
