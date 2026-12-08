"""Exercise the Windows Central bundle in the ordinary-account CI fixture."""

import argparse
import json
import os
import re
import signal
import socket
import ssl
import subprocess
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path
from time import monotonic, sleep

import httpx
import win32console
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect as connect_events

from codex_rc.central.tab_sessions import COOKIE
from codex_rc.platform import host


def await_readiness(proc, client):
    deadline = monotonic() + 45
    while proc.poll() is None and monotonic() < deadline:
        try:
            if client.get("/api/v2/health/ready").status_code == 200:
                return
        except httpx.ConnectError:
            pass
        sleep(0.15)
    raise RuntimeError("The packaged Central HTTPS listener did not become ready.")


def screen_text(screen):
    state = screen.GetConsoleScreenBufferInfo()
    width = state["Size"].X
    count = width * (state["CursorPosition"].Y + 1)
    return screen.ReadConsoleOutputCharacter(count, win32console.PyCOORDType(0, 0))


@contextmanager
def native_console():
    # This process runs only as the disposable standard Windows test account.
    win32console.FreeConsole()
    win32console.AllocConsole()
    try:
        screen = win32console.CreateConsoleScreenBuffer()
        try:
            screen.SetConsoleActiveScreenBuffer()
            with open("CONIN$", "rb") as keyboard, open("CONOUT$", "wb") as display:
                yield screen, keyboard, display
        finally:
            screen.Close()
    finally:
        win32console.FreeConsole()


def initial_password(proc, screen):
    deadline = monotonic() + 45
    while proc.poll() is None and monotonic() < deadline:
        text = screen_text(screen)
        if "Codex RC is available at " in text:
            passwords = re.findall(r"Initial password for admin \(shown once\): ([\w-]+)", text, re.ASCII)
            if len(passwords) == 1 and len(passwords[0]) == 32:
                return passwords[0]
            raise RuntimeError("The packaged first run did not display a single valid initial password.")
        sleep(0.15)
    # Never emit the complete first-run console or credential in CI output.
    lines = screen_text(screen)
    for match in re.finditer(r"(?:[A-Za-z.]+Error:|codex-rc: error:)[^\r\n]+", lines):
        summary = match[0].split("  ", 1)[0]
        if "password" not in summary.lower() and len(summary) < 180:
            print(summary, flush=True)
    raise RuntimeError(f"The packaged interactive first run did not start (exit: {proc.poll()}).")


def stop_bundle(proc):
    if proc.poll() is not None:
        return
    try:
        proc.send_signal(signal.CTRL_BREAK_EVENT)
        proc.wait(timeout=12)
    except (OSError, subprocess.TimeoutExpired):
        if proc.poll() is None:
            subprocess.run(
                ["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"], check=True, capture_output=True
            )
            proc.wait(timeout=10)


def clean_fixture(directory):
    deadline = monotonic() + 10
    while True:
        try:
            directory.cleanup()
            return
        except PermissionError:
            if monotonic() >= deadline:
                raise
            # Windows may release a mapped binary just after its process exits.
            sleep(0.2)


def verify_events(client, url, tls):
    identity = client.get("/api/v2/auth/session").json()
    assert identity["authenticated"] and not identity["mustChangePassword"]
    cookie = client.cookies[COOKIE]
    options = {
        "ssl": tls,
        "origin": url,
        "additional_headers": {"Cookie": f"{COOKIE}={cookie}"},
        "open_timeout": 5,
        "close_timeout": 3,
        "proxy": None,
    }
    endpoint = url.replace("https:", "wss:", 1) + "/api/v2/events"
    try:
        with connect_events(endpoint, subprotocols=["codex-rc-v2", "device.fixture-foreign"], **options):
            raise AssertionError("The packaged event stream accepted another device.")
    except InvalidStatus as exc:
        assert exc.response.status_code == 403
    with connect_events(
        endpoint, subprotocols=["codex-rc-v2", f"device.{identity['deviceId']}"], **options
    ) as ws:
        assert ws.subprotocol == "codex-rc-v2" and json.loads(ws.recv(timeout=5))["targets"] == {}


def verify(executable, root, screen, keyboard, display):
    with closing(socket.socket()) as port_reservation:
        port_reservation.bind(("127.0.0.1", 0))
        port = port_reservation.getsockname()[1]
    state = root / "state"
    url = f"https://127.0.0.1:{port}"
    env = {key: value for key, value in os.environ.items() if not key.startswith("CODEX_RC_")}
    env.update(TEMP=str(root), TMP=str(root), CODEX_RC_CENTRAL_DIR=str(state), CODEX_RC_PORT=str(port))
    command = [executable]
    assert not state.exists()
    proc = subprocess.Popen(
        command,
        cwd=root,
        env=env,
        stdin=keyboard,
        stdout=display,
        stderr=display,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    try:
        password = initial_password(proc, screen)
        tls = ssl.create_default_context(cafile=str(state / "tls.crt"))
        new_password = "synthetic-account-password-rotated"
        with httpx.Client(base_url=url, verify=tls, headers={"Origin": url}, trust_env=False) as client:
            await_readiness(proc, client)
            assert client.get("/api/v2/targets").status_code == 401
            page = client.get("/")
            assert page.is_success and "Codex RC" in page.text
            script = re.search(r'/assets/[^" ]+\.js', page.text)
            assert script and client.get(script[0]).is_success
            login = client.post(
                "/api/v2/auth/login", json={"username": "admin", "password": password, "remember": False}
            )
            assert login.is_success
            assert client.get("/api/v2/auth/session").json()["mustChangePassword"]
            change = client.post(
                "/api/v2/auth/password",
                json={
                    "currentPassword": password,
                    "newPassword": new_password,
                    "remember": False,
                },
            )
            assert change.is_success and client.get("/api/v2/targets").is_success
            verify_events(client, url, tls)
    finally:
        stop_bundle(proc)

    diagnostic = root / "fixture-restart.log"
    with diagnostic.open("wb") as log:
        proc = subprocess.Popen(
            command,
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    try:
        with httpx.Client(base_url=url, verify=tls, headers={"Origin": url}, trust_env=False) as client:
            await_readiness(proc, client)
            login = client.post(
                "/api/v2/auth/login", json={"username": "admin", "password": new_password, "remember": False}
            )
            assert login.is_success and client.get("/api/v2/targets").is_success
        assert "Initial password for admin" not in diagnostic.read_text(encoding="utf-8", errors="replace")
    finally:
        stop_bundle(proc)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    host.require_unprivileged()
    scratch = host.default_state_directory().parent.parent / "codex-rc-tests"
    host.ensure_private_directory(scratch, parents=True, exist_ok=True)
    directory = tempfile.TemporaryDirectory(prefix="bundle-", dir=scratch)
    try:
        with native_console() as console:
            verify(args.executable.resolve(strict=True), Path(directory.name), *console)
        print("PASS Windows portable interactive first run, HTTPS/WSS, password change and restart")
    finally:
        clean_fixture(directory)


if __name__ == "__main__":
    main()
