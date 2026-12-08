"""Exercise the Windows Central bundle in the ordinary-account CI fixture."""

import argparse
import io
import os
import re
import signal
import socket
import ssl
import subprocess
import tempfile
from contextlib import closing, redirect_stdout
from pathlib import Path
from time import monotonic, sleep

import httpx

from codex_rc import portable
from codex_rc.config_file import configuration_environment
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


def verify(executable, root):
    with closing(socket.socket()) as port_reservation:
        port_reservation.bind(("127.0.0.1", 0))
        port = port_reservation.getsockname()[1]
    state, profile = root / "state", root / "profile.toml"
    profile.write_text(f"port = {port}\n", encoding="utf-8")
    host.ensure_private_directory(state)
    with (
        configuration_environment(profile, "central", data_dir=state),
        host.lock_state_directories(state),
        redirect_stdout(io.StringIO()) as initial,
    ):
        portable._prepare_instance(state, interactive=True)
    match = re.search(r"Initial password for admin \(shown once\): (\S+)", initial.getvalue())
    if not match:
        raise RuntimeError("The isolated first-run fixture did not create its initial account.")

    url = f"https://127.0.0.1:{port}"
    tls = ssl.create_default_context(cafile=str(state / "tls.crt"))
    env = {key: value for key, value in os.environ.items() if not key.startswith("CODEX_RC_")}
    env.update(TEMP=str(root), TMP=str(root))
    diagnostic = root / "fixture-runtime.log"
    with diagnostic.open("wb") as log:
        proc = subprocess.Popen(
            [executable, "-c", profile, "--data-dir", state],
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
            assert client.get("/api/v2/targets").status_code == 401
            page = client.get("/")
            assert page.is_success and "Codex RC" in page.text
            script = re.search(r'/assets/[^" ]+\.js', page.text)
            assert script and client.get(script[0]).is_success
            login = client.post(
                "/api/v2/auth/login", json={"username": "admin", "password": match[1], "remember": False}
            )
            assert login.is_success
            assert client.get("/api/v2/auth/session").json()["mustChangePassword"]
            change = client.post(
                "/api/v2/auth/password",
                json={
                    "currentPassword": match[1],
                    "newPassword": "synthetic-account-password-rotated",
                    "remember": False,
                },
            )
            assert change.is_success and client.get("/api/v2/targets").is_success
    except (RuntimeError, AssertionError, httpx.HTTPError):
        lines = diagnostic.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in lines[-12:]:
            if "password" not in line.lower():
                print(line, flush=True)
        raise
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
        verify(args.executable.resolve(strict=True), Path(directory.name))
        print("PASS Windows portable Central HTTPS, bundled assets, login and forced password change")
    finally:
        clean_fixture(directory)


if __name__ == "__main__":
    main()
