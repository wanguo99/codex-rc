"""Bootstrap and shut down only a temporary RC test instance."""

import os
import pty
import secrets
import select
import signal
import socket
import ssl
import subprocess
import time
from contextlib import contextmanager

import httpx
from rust_contract import sync_response


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextmanager
def start(executable, profile):
    master, slave = pty.openpty()
    try:
        process = subprocess.Popen(
            [str(executable), "-c", str(profile)], stdin=slave, stdout=slave, stderr=subprocess.PIPE
        )
    finally:
        os.close(slave)
    try:
        text = b""
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline and b"is available" not in text:
            if select.select([master], [], [], 0.5)[0]:
                try:
                    text += os.read(master, 4096)
                except OSError:
                    break
        if b"is available" not in text:
            raise AssertionError("The isolated CLI did not start")
        lines = [line for line in text.decode().splitlines() if line.startswith("Initial admin password")]
        yield lines[0].split(": ", 1)[1] if lines else None
    finally:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        os.close(master)
        process.stderr.close()
        assert process.returncode == 0, "Rust CLI did not shut down gracefully"


def auth_check(url, root, initial):
    api = f"{url}/api/v2"
    tls = ssl.create_default_context(cafile=str(root / "tls.crt"))
    with httpx.Client(
        verify=tls, trust_env=False, timeout=15, event_hooks={"response": [sync_response]}
    ) as c:
        assert c.get(f"{api}/deployment").json()["coreSessionsOnly"]
        assert c.get(f"{api}/health/ready").json()["status"] == "ready"
        assert c.get(f"{api}/admin/users").status_code == 401
        assert c.get(f"{api}/auth/session?capabilities=browser-login").json()["sharedLogin"]
        assert not c.cookies
        version = c.get(f"{api}/auth/session").json()["loginVersion"]
        body = {"username": "admin", "password": initial}
        assert c.post(f"{api}/auth/login", json=body).status_code == 403
        c.headers.update({"Origin": url, "X-RC-Login": version})
        assert c.post(f"{api}/auth/login", json=body).status_code == 200
        data = c.get(f"{api}/auth/session").json()
        assert data["mustChangePassword"]
        c.headers["X-RC-Device"] = data["deviceId"]
        assert c.get(f"{api}/admin/users").status_code == 403
        password = secrets.token_urlsafe(24)
        assert (
            c.post(
                f"{api}/auth/password", json={"currentPassword": initial, "newPassword": password}
            ).status_code
            == 200
        )
        assert c.get(f"{api}/admin/users").status_code == 401
        del c.headers["X-RC-Device"]
        c.headers["X-RC-Device"] = c.get(f"{api}/auth/session").json()["deviceId"]
        assert len(c.get(f"{api}/admin/users").json()["items"]) == 1
        assert (
            c.post(
                f"{api}/admin/users", json={"username": "tester", "password": secrets.token_urlsafe(32)}
            ).status_code
            == 201
        )
        assert c.post(f"{api}/auth/logout", json={}).status_code == 200
        assert c.get(f"{api}/admin/users").status_code == 401
        assert (
            c.post(f"{api}/auth/login", json={"username": "admin", "password": password}).status_code == 409
        )
    return password


def lan_check(address):
    """Runs entirely inside the fixture's internal Docker network."""
    from pathlib import Path
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "state"
        cfg = Path(tmp) / "lan.toml"
        port = free_port()
        exe = "/usr/local/bin/codex-rc"
        local = f"https://127.0.0.1:{port}"
        lan = f"https://{address}:{port}"
        cfg.write_text(f"config_dir='state'\nport={port}\nlan_host='{address}'\n")
        with start(exe, cfg) as initial:
            tls = ssl.create_default_context(cafile=str(root / "tls.crt"))
            with httpx.Client(verify=tls, trust_env=False, timeout=5) as c:
                for origin in (local, lan):
                    uri = origin + "/api/v2"
                    assert c.get(uri + "/health/ready").status_code == 200
                    assert c.get(uri + "/health/ready", headers={"Host": "other.invalid"}).status_code == 403
                    assert (
                        c.post(uri + "/auth/logout", headers={"Origin": "https://other.invalid"}).status_code
                        == 403
                    )
            auth_check(lan, root, initial)
        other = "192.168.0.99" if address != "192.168.0.99" else "10.20.0.99"
        cfg.write_text(f"config_dir='state'\nport={port}\nlan_host='{other}'\n")
        result = subprocess.run([exe, "-c", cfg, "--check"], capture_output=True, timeout=5)
        assert result.returncode != 0 and b"certificate SAN" in result.stderr
