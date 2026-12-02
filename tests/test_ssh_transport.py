"""SSH-only transport tests: real TLS over a private Unix socket, no real Codex or SSH credentials."""

import asyncio
import json
import os
import pwd
import socket
import ssl
import stat
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

import httpx
import uvicorn
from fastapi.testclient import TestClient
from websockets.asyncio.client import unix_connect

from codex_rc.auth import Auth
from codex_rc.config import Config
from codex_rc.ssh_transport import private_web_listener, SameUserHTTPProtocol
from codex_rc.web import create_app, COOKIE

ORIGIN = "https://localhost:6201"
SECRET = "synthetic-internal-cookie-secret-not-real"
HEADERS = {"Origin": ORIGIN}


class SSHModeTests(unittest.TestCase):
    def test_cannot_enable_ssh_mode_without_private_listener(self):
        config = Config(
            Path("/unused"),
            SECRET,
            frozenset({ORIGIN}),
            Path("/unused"),
            Path("/unused"),
            Path("/unused"),
            auth_mode="ssh",
            ssh_web_socket=Path("/unused/web.sock"),
        )
        with self.assertRaises(ValueError):
            create_app(config, autostart=False)

    def test_legacy_mode_does_not_trust_headers_or_ssh_endpoint(self):
        config = Config(
            Path("/unused"), SECRET, frozenset({ORIGIN}), Path("/unused"), Path("/unused"), Path("/unused")
        )
        with TestClient(create_app(config, autostart=False), base_url=ORIGIN) as client:
            result = client.post("/api/v1/auth/ssh", json={}, headers=HEADERS | {"X-Forwarded-User": "root"})
            self.assertEqual(result.status_code, 403)
            self.assertFalse(client.get("/api/v1/auth/session").json()["authenticated"])
            self.assertEqual(
                client.post("/api/v1/auth/login", json={"password": SECRET}, headers=HEADERS).status_code, 200
            )

    def test_ssh_identity_is_bound_to_mode_and_uid(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.db"
            legacy = Auth(SECRET, path)
            token = legacy.login(SECRET, remember=True)
            legacy.close()
            auth = Auth(SECRET, path, mode="ssh")
            self.addCleanup(auth.close)
            auth.ssh_principal = lambda: (1234, "fixture")
            self.assertIsNone(auth.identity(token))
            ssh_token = auth.issue_ssh()
            identity = auth.identity(ssh_token)
            self.assertEqual(identity.auth_method, "ssh")
            self.assertEqual(identity.unix_uid, 1234)
            auth.ssh_principal = lambda: (1235, "other")
            self.assertIsNone(auth.identity(ssh_token))
            self.assertFalse(auth.device_active(identity.device_id))


@unittest.skipUnless(hasattr(socket, "SO_PEERCRED") and os.geteuid() != 0, "Requires non-root Linux")
class PrivateTransportTests(unittest.TestCase):
    def test_private_listener_permissions_and_collision(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            path = parent / "web.sock"
            with private_web_listener(path) as listener:
                self.assertEqual(listener.sock.family, socket.AF_UNIX)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                with self.assertRaises(ValueError), private_web_listener(path):
                    pass
                self.assertTrue(path.exists())
            self.assertFalse(path.exists())
            path.write_text("fixture")
            with self.assertRaises(ValueError), private_web_listener(path):
                pass
            self.assertEqual(path.read_text(), "fixture")
            path.unlink()
            parent.chmod(0o755)
            with self.assertRaises(ValueError), private_web_listener(path):
                pass
            parent.chmod(0o700)

    def test_tls_http_and_websocket_over_actual_private_socket(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key, cert = root / "key.pem", root / "cert.pem"
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-days",
                    "1",
                    "-subj",
                    "/CN=localhost",
                    "-addext",
                    "subjectAltName=DNS:localhost",
                    "-keyout",
                    str(key),
                    "-out",
                    str(cert),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            daemon_path, web_path = root / "codex.sock", root / "web.sock"
            with socket.socket(socket.AF_UNIX) as daemon, private_web_listener(web_path) as listener:
                daemon.bind(str(daemon_path))
                config = Config(
                    daemon_path,
                    SECRET,
                    frozenset({ORIGIN}),
                    cert,
                    key,
                    Path("/unused"),
                    session_db=root / "state.db",
                    auth_mode="ssh",
                    ssh_web_socket=web_path,
                )
                app = create_app(config, autostart=False, ssh_listener=listener)
                server = uvicorn.Server(
                    uvicorn.Config(
                        app,
                        http=SameUserHTTPProtocol,
                        loop="asyncio",
                        proxy_headers=False,
                        ssl_certfile=str(cert),
                        ssl_keyfile=str(key),
                        log_level="critical",
                        access_log=False,
                        timeout_graceful_shutdown=2,
                    )
                )
                worker = threading.Thread(target=server.run, kwargs={"sockets": [listener.sock]}, daemon=True)
                worker.start()
                try:
                    deadline = time.monotonic() + 5
                    while worker.is_alive() and not server.started and time.monotonic() < deadline:
                        time.sleep(0.02)
                    self.assertTrue(server.started, "Isolated Unix Web server failed to start")
                    context = ssl.create_default_context(cafile=str(cert))
                    transport = httpx.HTTPTransport(uds=str(web_path), verify=context)
                    with httpx.Client(
                        transport=transport, base_url=ORIGIN, trust_env=False, timeout=4
                    ) as client:
                        session = client.get("/api/v1/auth/session")
                        self.assertEqual(session.json(), {"authenticated": False, "authMode": "ssh"})
                        self.assertEqual(client.get("/api/v1/state").status_code, 401)
                        self.assertEqual(
                            client.post(
                                "/api/v1/auth/ssh", json={}, headers={"Origin": "https://invalid.example"}
                            ).status_code,
                            403,
                        )
                        self.assertEqual(
                            client.post("/api/v1/auth/ssh", json={"uid": 0}, headers=HEADERS).status_code, 422
                        )
                        self.assertEqual(
                            client.post(
                                "/api/v1/auth/login", json={"password": SECRET}, headers=HEADERS
                            ).status_code,
                            403,
                        )
                        self.assertEqual(
                            client.post(
                                "/api/v1/auth/pair", json={"code": "fixture"}, headers=HEADERS
                            ).status_code,
                            403,
                        )
                        logged = client.post("/api/v1/auth/ssh", json={}, headers=HEADERS)
                        self.assertEqual(logged.status_code, 200)
                        cookie = logged.headers["set-cookie"].lower()
                        self.assertIn("httponly", cookie)
                        self.assertIn("secure", cookie)
                        self.assertIn("samesite=strict", cookie)
                        identity = client.get("/api/v1/auth/session").json()
                        self.assertEqual(identity["authMethod"], "ssh")
                        self.assertEqual(identity["linuxUid"], os.geteuid())
                        self.assertEqual(identity["linuxUser"], pwd.getpwuid(os.geteuid()).pw_name)
                        self.assertEqual(identity["role"], "owner")
                        self.assertEqual(client.get("/api/v1/state").status_code, 200)
                        self.assertEqual(
                            client.post(
                                "/api/v1/devices/pairings",
                                json={"role": "read", "label": "fixture"},
                                headers=HEADERS,
                            ).status_code,
                            403,
                        )
                        self.assertEqual(
                            client.post("/api/v1/auth/ssh", json={}, headers=HEADERS).status_code, 200
                        )
                        self.assertEqual(len(app.state.auth.devices()), 1)

                        async def read_event():
                            async with unix_connect(
                                str(web_path),
                                uri="wss://localhost:6201/api/v1/events",
                                ssl=context,
                                origin=ORIGIN,
                                additional_headers={"Cookie": f"{COOKIE}={client.cookies.get(COOKIE)}"},
                                proxy=None,
                                open_timeout=3,
                            ) as ws:
                                msg = json.loads(await asyncio.wait_for(ws.recv(), 3))
                                self.assertEqual(msg["type"], "state.snapshot")

                        asyncio.run(read_event())
                        # A direct ASGI/TCP-like request cannot benefit from the
                        # listener merely existing; the kernel transport must match.
                        outsider = TestClient(app, base_url=ORIGIN)
                        try:
                            response = outsider.post(
                                "/api/v1/auth/ssh", json={}, headers=HEADERS | {"X-Forwarded-User": "fixture"}
                            )
                            self.assertEqual(response.status_code, 403)
                        finally:
                            outsider.close()
                        client.post("/api/v1/auth/logout", json={}, headers=HEADERS).raise_for_status()
                        self.assertFalse(client.get("/api/v1/auth/session").json()["authenticated"])
                        client.post("/api/v1/auth/ssh", json={}, headers=HEADERS).raise_for_status()
                        daemon_path.unlink()
                        self.assertFalse(client.get("/api/v1/auth/session").json()["authenticated"])
                finally:
                    server.should_exit = True
                    worker.join(timeout=8)
                    self.assertFalse(worker.is_alive())
