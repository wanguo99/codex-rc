"""Measure the missing operation and exercise independent fixtures after the stock smoke gate stops.

Only accepts a binary, never an existing server. This does not replace the stock compatibility check.
"""

import argparse
import asyncio
import json
from pathlib import Path
import re
import runpy
import ssl
import subprocess
import tempfile
from uuid import uuid4

import httpx
from rust_cli import auth_check, free_port, start
from rust_contract import finish, verify_test_store
from rust_fixture import (
    PIN_SETTING,
    TURN,
    Fixture,
    approval,
    connection_check,
    recovery_check,
    restart_check,
    session_check,
)

ROOT = Path(__file__).resolve().parents[2]
HARNESS = runpy.run_path(str(ROOT / "scripts/test-rust-server.py"))


async def observe_routes(url, root):
    """Compare anonymous responses on a clean instance against the full current OpenAPI."""
    paths = json.loads((ROOT / "docs/api-v2.json").read_text(encoding="utf-8"))["paths"]
    public = {"deployment", "auth/session", "health/ready", "health/live"}
    tls = ssl.create_default_context(cafile=str(root / "tls.crt"))
    deviations = {}
    tested = 0
    async with httpx.AsyncClient(base_url=url, verify=tls, trust_env=False, headers={"Origin": url}) as c:
        for path, verbs in paths.items():
            for method in verbs:
                if method not in {"get", "put", "patch", "post", "delete", "head", "options"}:
                    continue
                sample = re.sub(r"{[^}]+}", str(uuid4()), path)
                reply = await c.request(method, sample, json=None if method == "get" else {})
                expected = 401
                if method == "get" and path.removeprefix("/api/v2/") in public:
                    expected = 200
                elif method == "post" and path == "/api/v2/auth/login":
                    expected = 422
                if reply.status_code != expected:
                    deviations[method.upper() + " " + path] = reply.status_code
                tested += 1
        assert (await c.get("/api/v2/no-such-endpoint")).status_code == 404
        assert (await c.post("/api/v2/health/live")).status_code == 405
    print(json.dumps(dict(tested=tested, deviations=deviations), sort_keys=True))
    assert deviations == {"PATCH /api/v2/session-order": 405}


async def probe(binary):
    with tempfile.TemporaryDirectory() as tmp:
        parent = Path(tmp)
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        root = parent / "isolated"
        profile = parent / "test.toml"
        profile.write_text(
            f"port={port}\nconfig_dir='isolated'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n",
            encoding="utf-8",
        )
        profile.chmod(0o600)
        stubs = json.loads(subprocess.check_output([binary, "--list-stubs"], timeout=10))["routes"]
        async with Fixture(parent).listen() as host:
            with start(binary, profile) as initial:
                password = auth_check(url, root, initial)
            # Match the stock harness. Its first process is only for bootstrap checks.
            with start(binary, profile) as active:
                assert not active
                await observe_routes(url, root)
                path, epoch = await connection_check(host, url, root, password)
                await session_check(host, url, root, password, path, epoch, stubs)
                host.running = True
                await host.emit("turn/started", turn={"id": TURN, "status": "inProgress", "items": []})
                host.pending = {**approval(), "id": 43}
                host.pending["params"]["itemId"] = "browser-request"
                await host.broadcast(host.pending)
                await HARNESS["browser_check"](url=url, password=password)
                assert host.responses[-1]["result"] == {"decision": "decline"}
                assert host.calls("turn/steer")[-1]["input"] == [
                    {"type": "text", "text": "Interactive fixture"}
                ]
                epoch = await recovery_check(host, url, root, password, path)
            verify_test_store(root, host, password)
            with start(binary, profile) as restarted:
                assert not restarted
                await restart_check(host, url, root, password, path, epoch)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--native", action="store_true", help="Exercise an isolated local CLI")
    parser.add_argument("--proxies", action="store_true", help="Also exercise isolated Docker proxy fixtures")
    args = parser.parse_args()
    executable = args.binary.resolve(strict=True)
    asyncio.run(probe(executable))
    asyncio.run(HARNESS["self_binding"](executable))
    if args.native:
        asyncio.run(HARNESS["native_smoke"](executable))
    if args.proxies:
        asyncio.run(HARNESS["proxy_smoke"](executable, True))
    finish()
