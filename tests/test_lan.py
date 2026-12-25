"""Explicit LAN listeners retain the loopback endpoint and authentication."""

import ipaddress
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from browser_client import PREFIX
from browser_client import BrowserClient as TestClient
from starlette.websockets import WebSocketDisconnect
from codex_rc.__main__ import tcp_listeners

LAN = "192.168.100.23"
PASSWORD = "synthetic-lan-fixture-password"


class LANConfigTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.env = patch.dict(os.environ, {"CODEX_RC_CENTRAL_DIR": str(self.root)}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.certificate([LAN, "127.0.0.1"])

    def certificate(self, ips):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "LAN fixture")])
        now = datetime.now(timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(
                x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip)) for ip in ips]),
                critical=False,
            )
            .sign(key, hashes.SHA256())
        )
        (self.root / "tls.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        path = self.root / "tls.key"
        path.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
        path.chmod(0o600)

    def test_central_explicit_port_and_lan(self):
        from codex_rc.central.config import CentralConfig, initialize_private_directory
        from codex_rc.central.web import create_central_app
        from codex_rc.central.auth import hash_password

        initialize_private_directory(self.root)
        with patch.dict(
            os.environ,
            {
                "CODEX_RC_PORT": "6901",
                "CODEX_RC_LAN_HOST": LAN,
                "CODEX_RC_ORIGINS": "https://127.0.0.1:6901",
            },
        ):
            config = CentralConfig.from_env()
            origin = f"https://{LAN}:6901"
            self.assertEqual(config.port, 6901)
            self.assertEqual(config.host, "127.0.0.1")
            self.assertEqual(config.lan_host, LAN)
            self.assertEqual(config.origins, {"https://127.0.0.1:6901", origin})
            app = create_central_app(config)
            app.state.repository.bootstrap_admin("fixture-admin", hash_password(PASSWORD))
            disconnected = Event()

            async def observe_disconnect(scope, receive, send):
                await app(scope, receive, send)
                if scope["type"] == "websocket":
                    disconnected.set()

            observe_disconnect.state = app.state
            with TestClient(observe_disconnect, base_url=origin) as web:
                self.assertEqual(web.get("/api/v2/targets").status_code, 401)
                with (
                    self.assertRaises(WebSocketDisconnect),
                    web.websocket_connect(
                        origin.replace("https:", "wss:") + PREFIX + "/events", headers={"Origin": origin}
                    ),
                ):
                    pass
                response = web.post(
                    "/api/v2/auth/login",
                    json={"username": "fixture-admin", "password": PASSWORD},
                    headers={"Origin": origin},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(web.get("/api/v2/targets").json()["items"], [])
                disconnected.clear()
                with web.websocket_connect(
                    origin.replace("https:", "wss:") + PREFIX + "/events",
                    headers={"Origin": origin},
                    subprotocols=[
                        "codex-rc-v2",
                        "device." + web.get("/api/v2/auth/session").json()["deviceId"],
                    ],
                ) as stream:
                    self.assertEqual(stream.receive_json()["targets"], {})
                    # Let the ASGI handler finish disconnect cleanup before TestClient cancels its task.
                    stream.close()
                    self.assertTrue(disconnected.wait(timeout=5))
            self.certificate(["127.0.0.1"])
            with self.assertRaisesRegex(ValueError, "IP SAN"):
                CentralConfig.from_env()

    def test_central_default_port_is_independent_of_local(self):
        from codex_rc.central.config import CentralConfig, initialize_private_directory

        initialize_private_directory(self.root)
        with patch.dict(os.environ, {"CODEX_RC_LAN_HOST": LAN}):
            config = CentralConfig.from_env()
            self.assertEqual(config.port, 6202)
            self.assertEqual(
                config.origins, {"https://127.0.0.1:6202", "https://localhost:6202", f"https://{LAN}:6202"}
            )


class TCPListenerTests(unittest.TestCase):
    def test_same_port_and_conflict_cleanup(self):
        # Two loopback fixture addresses, never exposing the test to the LAN.
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            port = reserved.getsockname()[1]
        hosts = ("127.0.0.1", "127.0.0.2")
        with tcp_listeners(hosts, port, 16) as listeners:
            self.assertEqual([s.getsockname() for s in listeners], [(h, port) for h in hosts])
            for host in hosts:
                with socket.create_connection((host, port), timeout=1):
                    pass
        self.assertTrue(all(s.fileno() == -1 for s in listeners))
        with socket.socket() as conflict:
            conflict.bind(("127.0.0.2", port))
            conflict.listen(1)
            with self.assertRaisesRegex(OSError, f"127.0.0.2:{port}"):
                with tcp_listeners(hosts, port, 16):
                    self.fail("A partial listener set must never start")
            with socket.socket() as released:
                released.bind(("127.0.0.1", port))

    def test_initial_certificate_supports_multiple_hosts_without_overwrite(self):
        script = Path(__file__).resolve().parents[1] / "scripts/init-dev-config.py"
        with tempfile.TemporaryDirectory() as directory:
            args = [sys.executable, str(script), "--config-dir", directory]
            initial = subprocess.run(
                args + ["--public-host", LAN, "--public-host", "rc.fixture.example"],
                check=True,
                capture_output=True,
            )
            self.assertNotIn(b"access token:", initial.stdout.lower())
            self.assertEqual(set(os.listdir(directory)), {"tls.crt", "tls.key"})
            token = Path(directory) / "access-token"
            token.write_bytes(b"untouched")
            path = Path(directory) / "tls.crt"
            before = path.read_bytes()
            san = (
                x509.load_pem_x509_certificate(before)
                .extensions.get_extension_for_class(x509.SubjectAlternativeName)
                .value
            )
            self.assertIn(ipaddress.ip_address(LAN), san.get_values_for_type(x509.IPAddress))
            self.assertIn("rc.fixture.example", san.get_values_for_type(x509.DNSName))
            subprocess.run(args + ["--public-host", "other.fixture.example"], check=True, capture_output=True)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(token.read_bytes(), b"untouched")
            path.unlink()
            incomplete = subprocess.run(args, capture_output=True)
            self.assertNotEqual(incomplete.returncode, 0)
            self.assertIn(b"Incomplete existing certificate pair", incomplete.stderr)
            self.assertFalse(path.exists())
            self.assertEqual(token.read_bytes(), b"untouched")
