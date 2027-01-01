"""Run P0-01A against a disposable Rust binary. No non-loopback listeners."""

import argparse
import asyncio
from contextlib import ExitStack
import json
from pathlib import Path
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time

import httpx

from rust_cli import free_port, start
from rust_diff import API, ROOT, private_environment, rotate
from rust_fixture import workbench


def config_checks(binary, root):
    state = root / "state"
    profile = root / "config.toml"
    implicit = state / "central.toml"

    def check(*args, ok=False, message=b""):
        result = subprocess.run(
            [binary, "--check", "--data-dir", state, *args], capture_output=True, timeout=8
        )
        assert (result.returncode == 0) == ok and message in result.stderr

    implicit.write_text("invalid toml")
    implicit.chmod(0o600)
    check(message=b"TOML")
    check("-c", profile, ok=True)
    implicit.write_text("config_dir='other'")
    check(message=b"must agree")
    implicit.unlink()
    implicit.symlink_to(root / "missing")
    check(message=b"link")
    implicit.unlink()
    lan = "192.168.50.20"
    subprocess.run(
        [
            sys.executable,
            "-B",
            ROOT / "scripts/init-dev-config.py",
            "--config-dir",
            root / "test-tls",
            "--public-host",
            lan,
        ],
        check=True,
        capture_output=True,
        timeout=10,
    )
    implicit.write_text(f"lan_host='{lan}'\n")
    implicit.chmod(0o600)
    check(message=b"explicit TLS")
    pair = "tls_cert='tls.crt'\ntls_key='tls.key'\n"
    implicit.write_text(f"lan_host='{lan}'\n" + pair)
    check(message=b"certificate SAN")
    implicit.write_text(f"lan_host='{lan}'\n" + pair.replace("tls.", str(root / "test-tls") + "/tls."))
    check(ok=True)
    implicit.write_text(implicit.read_text().replace(lan, "192.168.50.21"))
    check(message=b"certificate SAN")
    implicit.write_text(f"tls_cert='{root / 'test-tls' / 'tls.crt'}'\ntls_key='tls.key'\n")
    check()
    print("PASS private implicit config, explicit precedence, LAN certificate pair and SAN")


async def web_checks(state, port, initial, tls):
    url = f"https://127.0.0.1:{port}"
    public = "https://rc.example"
    forwarded = {"X-Forwarded-Host": "rc.example", "Forwarded": "host=rc.example;proto=https"}
    limits = httpx.Limits(max_keepalive_connections=0)
    async with httpx.AsyncClient(
        base_url=url, verify=tls, trust_env=False, limits=limits, timeout=10
    ) as client:
        path = API + "health/ready"
        response = await client.get(path, headers={"Host": "RC.example"})
        assert response.status_code == 200
        assert "wss://rc.example" in response.headers["content-security-policy"]
        for host in ("bad.invalid", f"localhost:{port}"):
            response = await client.get(path, headers={"Host": host, **forwarded})
            assert response.status_code == 400
        for origins in ([], [public, url], ["https://bad.invalid"], ["null"]):
            response = await client.post(
                API + "auth/login",
                headers=[("Origin", v) for v in origins] + list(forwarded.items()),
                json={},
            )
            assert response.status_code == 403
        client.headers["Origin"] = public
        await rotate(client, initial, secrets.token_urlsafe(24))
        print("PASS trusted proxy origin, Host, duplicate Origin, spoofed forwarded headers")
        device = client.headers["X-RC-Device"]
        ping = json.dumps({"type": "workbench.ping", "sequence": 1})
        async with workbench(client, url, state, device) as ws:
            assert json.loads(await ws.recv())["type"] == "targets.changed"
            await asyncio.to_thread(capacity, port, tls)
            await asyncio.wait_for(await ws.ping(), 3)

            async def fragments():
                # The transport accepts the first 128 KiB before the business
                # handler can see a complete message. One more byte exceeds it.
                yield ping.ljust(128 * 1024)
                await asyncio.wait_for(await ws.ping(), 3)
                yield " "

            await ws.send(fragments())
            await asyncio.wait_for(ws.wait_closed(), 6)
        for size in (2048, 2049, 128 * 1024, 128 * 1024 + 1):
            async with asyncio.timeout(6), workbench(client, url, state, device) as ws:
                assert json.loads(await ws.recv())["type"] == "targets.changed"
                await ws.send(ping.ljust(size))
                if size == 2048:
                    assert json.loads(await ws.recv())["type"] == "workbench.pong"
                else:
                    await ws.wait_closed()
        print("PASS WSS workbench bound and oversized transport refusal")


def capacity(port, tls):
    # Keep a partial request open on every socket, including the last one.
    def open_stream():
        s = socket.create_connection(("127.0.0.1", port), timeout=3)
        return tls.wrap_socket(s, server_hostname="127.0.0.1")

    if sys.platform == "linux" and shutil.which("ss"):
        rows = subprocess.check_output(["ss", "-Hln4t", "sport", "=", str(port)], text=True)
        assert any(row.split()[2] == "128" and f"127.0.0.1:{port}" in row for row in rows.splitlines())
        print("PASS Linux kernel listen backlog 128")
    with ExitStack() as stack:
        streams = []
        for _ in range(127):
            stream = stack.enter_context(open_stream())
            stream.sendall(b"GET /api/v2/health/ready HTTP/1.1\r\n")
            streams.append(stream)
        try:
            with open_stream():
                raise AssertionError("accepted an excess TLS connection")
        except (ConnectionResetError, ssl.SSLEOFError):
            pass
        streams.pop().close()
        for _ in range(20):
            try:
                with open_stream() as stream:
                    stream.sendall(
                        f"GET /api/v2/health/ready HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode()
                    )
                    assert stream.recv(1024).startswith(b"HTTP/1.1 200")
                break
            except (ConnectionResetError, ssl.SSLEOFError):
                time.sleep(0.05)
        else:
            raise AssertionError("no permit returned after disconnect")
    print("PASS 127 TLS streams and 1 WSS, refusal and release")


def run(binary, root):
    port = free_port()
    state = root / "state"
    profile = root / "config.toml"
    profile.write_text(
        f"config_dir='state'\nport={port}\norigins=['https://127.0.0.1:{port}', ' HTTPS://RC.example/ ']\n"
    )
    with ExitStack() as pending:
        with start(binary, profile) as initial:
            tls = ssl.create_default_context(cafile=str(state / "tls.crt"))
            asyncio.run(web_checks(state, port, initial, tls))
            # Leave an in-flight HTTP request blocked reading a body during SIGINT.
            s = socket.create_connection(("127.0.0.1", port), timeout=8)
            stream = pending.enter_context(tls.wrap_socket(s, server_hostname="127.0.0.1"))
            stream.sendall(
                (
                    f"POST /api/v2/auth/login HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                    f"Origin: https://127.0.0.1:{port}\r\nContent-Type: application/json\r\n"
                    "Content-Length: 10\r\n\r\n{"
                ).encode()
            )
            time.sleep(0.2)
            before = time.monotonic()
        elapsed = time.monotonic() - before
        assert 4.5 <= elapsed < 6.5, elapsed
        print(f"PASS graceful shutdown with a stalled request in {elapsed:.2f}s")
    config_checks(binary, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        run(parser.parse_args().binary.resolve(strict=True), Path(tmp))
