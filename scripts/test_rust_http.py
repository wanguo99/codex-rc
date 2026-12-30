"""P0-02A isolated HTTP wire limits, generic error responses and config precedence."""

import argparse
import asyncio
from contextlib import closing
import os
from pathlib import Path
import secrets
import sqlite3
import ssl
import subprocess
import tempfile
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx

from rust_cli import free_port, start
from rust_diff import API, login, private_environment, start_rust
from rust_diff_python import start_python


def protected(response, hsts=0):
    headers = response.headers
    assert headers["x-frame-options"] == "DENY"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert "no-store" in headers["cache-control"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert "camera=()" in headers["permissions-policy"]
    assert headers.get("strict-transport-security") == (f"max-age={hsts}" if hsts else None)


def failure(response, status, code, hsts=0):
    protected(response, hsts)
    assert response.status_code == status, (response.request.url.path, status, response.status_code)
    body = response.json()
    assert body["code"] == code and UUID(body["requestId"]).version == 4
    assert "private-fixture" not in response.text
    return body


async def declared(port, tls, path, length, client=None):
    # Test the header-only refusal path without ever allocating a 1 GiB body.
    headers = ""
    if client is not None:
        cookie = "; ".join(f"{k}={v}" for k, v in client.cookies.items())
        headers = f"Cookie: {cookie}\r\nX-RC-Device: {client.headers['X-RC-Device']}\r\n"
    async with asyncio.timeout(6):
        reader, writer = await asyncio.open_connection("127.0.0.1", port, ssl=tls)
        try:
            payload = (
                f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"Origin: https://127.0.0.1:{port}\r\nConnection: close\r\n"
                f"{headers}{length}\r\n\r\n"
            )
            writer.write(payload.encode())
            await writer.drain()
            status = int((await reader.readline()).split()[1])
            # Connection: close lets us consume the whole response without
            # sending a request body. Closing after the status line alone can
            # race a separate TLS record carrying the response body.
            while await reader.read(8192):
                pass
            return status
        finally:
            writer.close()
            await writer.wait_closed()


async def check_http(port, initial, cert, path):
    url = f"https://127.0.0.1:{port}"
    tls = ssl.create_default_context(cafile=str(cert))
    base = API + "targets/" + str(uuid4())
    thread = base + "/threads/" + str(uuid4())
    async with httpx.AsyncClient(base_url=url, headers={"Origin": url}, verify=tls, trust_env=False) as c:
        protected(await c.get(API + "deployment"))
        for method in ("OPTIONS", "PUT", "TRACE"):
            failure(await c.request(method, API + "auth/login"), 405, "HTTP_405")
        failure(
            await c.post(API + "auth/login", headers={"Origin": "https://foreign.invalid"}), 403, "HTTP_403"
        )
        failure(
            await c.post(
                API + "auth/login",
                content=b'{"private-fixture"',
                headers={"Content-Type": "application/json"},
            ),
            422,
            "INVALID_REQUEST",
        )
        failure(
            await c.post(
                API + "auth/login",
                content=b" " * 131070 + b"{}",
                headers={"Content-Type": "application/json"},
            ),
            422,
            "INVALID_REQUEST",
        )
        failure(await c.post(API + "auth/login", content=b" " * 131073), 413, "HTTP_413")
        assert await declared(port, tls, API + "auth/login", "Transfer-Encoding: chunked") == 413
        for suffix, maximum in (("/project-files", 1024**3), ("/messages", 18 * 1024**2)):
            for extra, status in ((0, 401), (1, 413)):
                assert (
                    await declared(port, tls, thread + suffix, f"Content-Length: {maximum + extra}") == status
                )
        assert await declared(port, tls, thread + "/messages/more", "Content-Length: 131073") == 413
        assert await declared(port, tls, thread + "/project-files", "Content-Length: 1") == 401
        await login(c, initial)
        # A device in the initial-password flow must not reach a body parser.
        for suffix in ("/messages", "/project-files"):
            assert await declared(port, tls, thread + suffix, "Content-Length: 131073", c) == 403
        changed = await c.post(
            API + "auth/password", json={"currentPassword": initial, "newPassword": secrets.token_urlsafe(24)}
        )
        assert changed.status_code == 200
        del c.headers["X-RC-Device"]
        c.headers["X-RC-Device"] = (await c.get(API + "auth/session")).json()["deviceId"]
        # After rotation, check the directory header before reading the body or looking up the target.
        upload = thread + "/project-files"
        assert await declared(port, tls, upload, "Content-Length: 131073", c) == 422
        header = "X-RC-Project-Directory-Version"
        for versions in (
            (),
            ("private-fixture",),
            ("a" * 63,),
            ("a" * 65,),
            ("A" * 64,),
            ("g" * 64,),
            ("a" * 64,) * 2,
        ):
            headers = [("Content-Type", "application/octet-stream"), ("X-RC-File-Name", "fixture.bin")]
            headers.extend((header, version) for version in versions)
            failure(
                await c.post(upload, params={"connectionEpoch": str(uuid4())}, headers=headers, content=b"x"),
                422,
                "PROJECT_DIRECTORY_VERSION_REQUIRED",
            )
        for endpoint, code in (
            (base + "/batch", "BATCH_ID_REQUIRED"),
            (thread + "/interactions/request/responses", "INTERACTION_VERSION_REQUIRED"),
        ):
            error = failure(await c.post(endpoint, json={}), 422, code)
            assert error["phase"] == "before_dispatch" and error["nextAction"] == "correct"
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT count(*) FROM central_operations").fetchone() == (0,)
            db.executescript("""CREATE TRIGGER reject_creation BEFORE INSERT ON users
                BEGIN SELECT * FROM [private-fixture]; END;""")
            failure(
                await c.post(
                    API + "admin/users", json={"username": "denied", "password": secrets.token_urlsafe(24)}
                ),
                503,
                "HTTP_503",
            )
            assert db.execute("SELECT count(*) FROM users").fetchone() == (1,)
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def check_config(binary, root):
    profile = root / "test.toml"
    state = root / "state"
    port = free_port()
    alt = root / "other"

    def verify(*args, ok=False, **env):
        result = subprocess.run(
            [binary, *args], cwd=root, env=os.environ | env, capture_output=True, timeout=5
        )
        assert (result.returncode == 0) == ok and b"private-fixture" not in result.stderr
        assert not alt.exists()

    trial = root / "invalid.toml"
    for body in (
        "mode='local'",
        "mode='combined'",
        "tls_cert=''",
        "ssh_known_hosts='  '",
        "port=1",
        "max_image_count=11",
        "max_image_source_bytes=0",
        "max_file_count=true",
        "max_text_file_bytes=0",
        "max_project_file_bytes=1073741825",
        "max_message_chars=64001",
        "hsts_seconds=63072001",
        "audit_capacity=99",
        "remember_days=true",
        "password='private-fixture'",
        "origins=['https://ok.invalid,other']",
    ):
        trial.write_text(f"config_dir='other'\n{body}\n")
        verify("-c", trial)
        # A fresh service would also refuse a non-interactive first start.
        # Check each malformed field against an otherwise valid existing store.
        trial.write_text(f"config_dir='state'\n{body}\n")
        verify("--check", "-c", trial)
    existing = ["--check", "--data-dir", state, "-c", profile]
    for key in (
        "MODE",
        "AUTH_MODE",
        "CONFIG_DIR",
        "LOCAL_ENABLED",
        "LOCAL_OWNER_USER_ID",
        "LOCAL_TARGET_SOCKET",
        "LOCAL_LEGACY_DB",
        "LOCAL_TARGET_ALLOWLIST",
        "SOCKET",
    ):
        verify(*existing, **{"CODEX_RC_" + key: "local"})
    verify(*existing, CODEX_RC_CENTRAL_DIR=str(alt))
    verify("--check", CODEX_RC_CENTRAL_DIR=str(state))
    verify(*existing, CODEX_RC_HSTS_SECONDS="-1")
    maxima = dict(
        MESSAGE_CHARS=64000,
        IMAGE_COUNT=10,
        IMAGE_SOURCE_BYTES=20_000_000,
        FILE_COUNT=10,
        TEXT_FILE_BYTES=1048576,
        PROJECT_FILE_BYTES=1073741824,
    )
    for field, maximum in maxima.items():
        key = "CODEX_RC_MAX_" + field
        trial.write_text(f"config_dir='state'\nmax_{field.lower()}={maximum + 1}\n")
        verify("--check", "-c", trial, **{key: "1"})
        for invalid in ("0", "true", str(maximum + 1)):
            verify(*existing, **{key: invalid})
        for value in ("1", str(maximum)):
            verify(*existing, ok=True, **{key: value})
    verify(*existing, ok=True, CODEX_RC_CENTRAL_DIR="./state", CODEX_RC_MODE="central")
    verify(*existing, ok=True, CODEX_RC_CENTRAL_DIR="./HOME/../state")
    alias = root / "linked"
    alias.symlink_to(state, target_is_directory=True)
    verify("--check", "--data-dir", alias)
    verify("--check", "--data-dir", alias, "-c", profile)
    verify(*existing, CODEX_RC_CENTRAL_DIR="linked/../state")
    home = Path.home()
    path = home / "startup.toml"
    path.write_text(f"mode='central'\nconfig_dir='{state}'\n")
    verify("--check", "-c", "~/startup.toml", ok=True)
    pins = home / "known_hosts"
    pins.touch(mode=0o600)
    path.write_text(f"config_dir='{state}'\nssh_known_hosts='known_hosts'\n")
    verify("--check", "-c", path, ok=True)
    verify("--check", "-c", path, ok=True, CODEX_RC_SSH_KNOWN_HOSTS="~/known_hosts")
    verify("--check", "-c", path, CODEX_RC_SSH_KNOWN_HOSTS="missing")
    profile.write_text(
        "config_dir='./state'\nport=6311\nhsts_seconds=1\nmax_image_count=2\nmax_message_chars=900\n"
        "max_project_file_bytes=16384\naudit_capacity=1234\naudit_retention_days=15\n"
    )
    env = {
        "CODEX_RC_PORT": str(port),
        "CODEX_RC_HSTS_SECONDS": "63072000",
        "CODEX_RC_MAX_MESSAGE_CHARS": "1000",
        "CODEX_RC_MAX_IMAGE_COUNT": "3",
        "CODEX_RC_MAX_IMAGE_SOURCE_BYTES": "8192",
        "CODEX_RC_MAX_FILE_COUNT": "5",
        "CODEX_RC_MAX_TEXT_FILE_BYTES": "4096",
        "CODEX_RC_MAX_PROJECT_FILE_BYTES": "2000",
        "CODEX_RC_AUDIT_DAYS": "7",
    }
    url = f"https://127.0.0.1:{port}"
    with patch.dict(os.environ, env), start(binary, profile):
        tls = ssl.create_default_context(cafile=str(state / "tls.crt"))
        with httpx.Client(base_url=url, verify=tls, trust_env=False, headers={"Origin": url}) as c:
            response = c.get(API + "deployment")
            protected(response, 63072000)
            limits = response.json()["messageLimits"]
            assert limits == {
                "messageChars": 1000,
                "imageCount": 3,
                "imageSourceBytes": 8192,
                "fileCount": 5,
                "textFileBytes": 4096,
                "projectFileBytes": 2000,
            }
            failure(c.get("/invalid/private-fixture"), 404, "HTTP_404", 63072000)
            failure(
                c.post(API + "targets/t/threads/k/project-files", content=b"a" * 2001),
                413,
                "HTTP_413",
                63072000,
            )
            failure(
                c.post(API + "targets/t/threads/k/project-files", content=b"a" * 2000),
                401,
                "HTTP_401",
                63072000,
            )
    with closing(sqlite3.connect((state / "central.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("SELECT days,capacity FROM audit_stream").fetchone() == (7, 1234)
    print("PASS configuration precedence, state conflicts, legacy rejection, HSTS and body limits")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for executable in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            root = Path(tmp)
            (root / "known_hosts").touch(mode=0o600)
            port = free_port()
            server = (
                start_rust(root, port, executable)
                if executable
                else start_python(root, port, args.dist.resolve(strict=True))
            )
            with server as (initial, cert, db):
                asyncio.run(check_http(port, initial, cert, db))
            if executable:
                check_config(executable, root)
            print(
                "PASS",
                "Rust" if executable else "Python",
                "HTTP boundaries, protected error shapes and rollback",
            )
