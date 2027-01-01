"""Check the Python one-file build with the same FE1 browser and asset probe as Rust.

Pass an isolated candidate built from this checkout. No daemon or live service is used.
"""

import argparse
import asyncio
from contextlib import closing
import os
from pathlib import Path
import runpy
import secrets
import socket
import ssl
import subprocess
import tempfile

import httpx

from runtime_pair import probe


async def exercise(executable, home):
    # Reuse the release harness for the console. All console text stays in memory.
    bundle = runpy.run_path(str(Path(__file__).resolve().parents[1] / "portable-bundle-smoke.py"))
    with closing(socket.socket()) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    origin = f"https://127.0.0.1:{port}"
    state = home / "state"
    cert = state / "tls.crt"
    env = dict(
        HOME=str(home),
        PATH=str(home),
        TMPDIR=str(home),
        LANG="C.UTF-8",
        CODEX_RC_PORT=str(port),
        CODEX_RC_UPDATE_CHECKS="0",
        CODEX_RC_CENTRAL_DIR=str(state),
    )
    with bundle["native_console"]() as (read, keyboard, display):
        proc = subprocess.Popen(
            [executable],
            cwd=home,
            env=env,
            stdin=keyboard,
            stdout=display,
            stderr=display,
            **bundle["process_options"],
        )
        try:
            initial = bundle["initial_password"](proc, read)
            tls = ssl.create_default_context(cafile=str(cert))
            password = secrets.token_urlsafe(24)
            with httpx.Client(
                base_url=origin, verify=tls, trust_env=False, headers={"Origin": origin}
            ) as client:
                bundle["await_readiness"](proc, client)
                api, _ = bundle["fixture_protocol"](client)
                assert api == "/api/v2"
                assert client.get(api + "/targets").status_code == 401
                assert bundle["fixture_login"](client, initial).is_success
                assert bundle["bind_device"](client, api)["mustChangePassword"]
                result = client.post(
                    api + "/auth/password",
                    json={
                        "currentPassword": initial,
                        "newPassword": password,
                        "remember": False,
                    },
                )
                assert result.is_success
                del client.headers["X-RC-Device"]
                assert not bundle["bind_device"](client, api)["mustChangePassword"]
            await probe("python", port, cert, password, "runtime_pair.mjs")
        finally:
            bundle["stop_bundle"](proc)
        # The one-file parent forwards SIGTERM. As in the Linux package smoke
        # test, verify graceful worker shutdown in the private console.
        bundle["check_service_log"](read())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    options = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error("Run with assertions enabled as a non-root user")
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(exercise(options.executable.resolve(strict=True), Path(tmp)))
