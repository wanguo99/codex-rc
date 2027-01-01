"""Web entry, owner workspace and activity route checks in a synthetic ASGI app."""

from pathlib import Path
import tempfile
import unittest

import httpx

from catalog_fixture import CatalogFixture
from codex_rc.server.config import ServerConfig
from codex_rc.server.web import create_app
from test_sessions import T


class PublicFiles(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.dist = Path.cwd() / "frontend/dist"

    def page(self, frontend):
        origin = "https://localhost:6202"
        config = ServerConfig(
            self.root / "test.db", b"t" * 32, frozenset({origin}), self.root, self.root, frontend
        )
        app = create_app(config)
        self.addAsyncCleanup(app.state.connections.close)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin)

    async def test_built_files(self):
        async with self.page(self.dist) as client:
            for url in ("/", "/login", "/central/", "/central/login"):
                page = await client.get(url)
                self.assertEqual(page.status_code, 200)
                self.assertEqual(page.content, (self.dist / "index.html").read_bytes())
            for url in (
                "/manifest.webmanifest",
                "/central/sw.js",
                "/sw.js",
                "/icons/icon.svg",
                "/icons/icon-192.png",
                "/icons/icon-512.png",
                "/assets/boot.js",
                "/assets/pele-license.txt",
                "/assets/xterm-license.txt",
            ):
                resource = await client.get(url)
                self.assertEqual(resource.status_code, 200, url)
                self.assertEqual(
                    resource.content, (self.dist / url.removeprefix("/central").lstrip("/")).read_bytes()
                )
            self.assertEqual((await client.get("/icons/other.png")).status_code, 404)

    async def test_missing_build(self):
        async with self.page(self.root) as client:
            for url in ("/", "/login", "/central/", "/central/login"):
                self.assertEqual((await client.get(url)).status_code, 503)
            for url in ("/manifest.webmanifest", "/sw.js", "/central/sw.js", "/icons/icon.svg"):
                self.assertEqual((await client.get(url)).status_code, 404)


class Workspace(CatalogFixture):
    async def test_identity_workspace_matches_separate_listing(self):
        for web in (self.a, self.b):
            login = await web.get("/api/v2/auth/session")
            listing = await web.get("/api/v2/workspaces")
            self.assertEqual(login.status_code, 200)
            self.assertEqual(listing.status_code, 200)
            self.assertEqual(listing.json()["items"], [login.json()["workspace"]])

    async def test_scoped_turn_activity(self):
        target = self.ids[0]
        await self.runtime.active[target].manager.scan()
        wire = self.wires["alpha"]
        wire.history_item = {
            "id": "command",
            "type": "commandExecution",
            "command": "fixture",
            "aggregatedOutput": "isolated output",
        }
        wire.calls.clear()
        url = f"/api/v2/targets/{target}/threads/{T}/turns/turn/activity"
        current = await self.a.get(url, params={"limit": 2})
        self.assertEqual(current.status_code, 200)
        page = current.json()
        self.assertIsNone(page["nextCursor"])
        self.assertEqual(
            [(item["id"], item["output"]) for item in page["items"]], [("command", "isolated output")]
        )
        reads = [params for method, params in wire.calls if method == "thread/items/list"]
        self.assertEqual(len(reads), 1)
        self.assertEqual(reads[0]["threadId"], T)
        self.assertEqual(reads[0]["turnId"], "turn")
        self.assertNotIn("deferOutput", reads[0])
        self.assertEqual((await self.b.get(url)).status_code, 404)
        self.assertEqual((await self.a.get(url, params={"limit": 51})).status_code, 422)
        self.assertEqual(len([k for k, _ in wire.calls if k == "thread/items/list"]), 1)
