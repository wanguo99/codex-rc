"""Synthetic Codex RC identity and static assets for integration tests."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from codex_rc.server.auth import hash_password
from codex_rc.server.config import ServerConfig
from codex_rc.server.repository import StateRepository

ORIGIN = "https://localhost:7002"
HEADERS = {"Origin": ORIGIN}
FIXTURE_PASSWORD = "synthetic-central-fixture-password"
USERNAME = "fixture-admin"


class WebAccountFixture(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "index.html").write_text("<html>fixture shell</html>")
        (root / "sw.js").write_text("// fixture worker")
        (root / "manifest.webmanifest").write_text('{"name":"Codex RC","id":"/","start_url":"/","scope":"/"}')
        common = dict(
            origins=frozenset({ORIGIN}),
            tls_cert=root / "cert",
            tls_key=root / "key",
            frontend=root,
            port=7002,
        )
        self.config = ServerConfig(root / "central.db", b"f" * 32, **common)
        self.repository = StateRepository(self.config.database)
        self.owner = self.repository.bootstrap_admin(USERNAME, hash_password(FIXTURE_PASSWORD))["id"]
