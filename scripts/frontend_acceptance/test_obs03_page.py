"""Local native observer controls. No HTTP service or actual target."""

import asyncio
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, main
from unittest.mock import patch

from obs03_page import HERE, NativeChecks, start_browser
from soak_fixture import SyntheticWire


class BrowserSource(IsolatedAsyncioTestCase):
    async def test_selected_checkout_supplies_its_own_browser(self):
        root = Path(self.enterContext(TemporaryDirectory(prefix="web #")))
        here = root / "scripts/frontend_acceptance"
        here.mkdir(parents=True)
        copyfile(HERE / "obs03_page.mjs", here / "obs03_page.mjs")
        self.enterContext(patch("obs03_page.HERE", here))

        def fixture(web):
            module = root / web / "tests/fixture-browser.mjs"
            module.parent.mkdir(parents=True)
            # Stop at module load. Never start a browser or bind a listener.
            module.write_text(
                "import { writeSync } from 'node:fs'\n"
                f"export const engine = '{web}', launchFixtureBrowser = null\n"
                "writeSync(1, engine)\nprocess.exit(0)\n"
            )

        async def check(web):
            node = await start_browser(root / web)
            try:
                output, _ = await asyncio.wait_for(node.communicate(b""), 5)
            finally:
                if node.returncode is None:
                    node.kill()
                    await node.wait()
            self.assertEqual(node.returncode, 0)
            self.assertEqual(output.decode().strip(), web)

        fixture("rust-frontend")
        await check("rust-frontend")
        fixture("frontend")
        await check("rust-frontend")
        await check("frontend")


class ActivationChecks(IsolatedAsyncioTestCase):
    async def test_cold_catalog_row_cannot_be_counted_as_an_active_subscription(self):
        checks = NativeChecks(True)
        observe = checks.observe(SyntheticWire.request)
        wire = SyntheticWire("fixture", 3)
        catalog = await observe(wire, "thread/list", {"currentAccountOnly": True})
        loaded = await observe(wire, "thread/loaded/list", {"limit": 10})
        cold = catalog["data"][0]
        self.assertEqual(cold["status"]["type"], "notLoaded")
        self.assertNotIn(cold["id"], loaded["data"])
        self.assertEqual(len(loaded["data"]), 2)

        async def subscribe(thread):
            await observe(
                wire,
                "thread/resume",
                {
                    "threadId": thread,
                    "excludeTurns": True,
                    "initialTurnsPage": {"itemsView": "notLoaded", "sortDirection": "desc", "limit": 1},
                },
            )

        await subscribe(loaded["data"][0])
        self.assertEqual(
            checks.summary(["fixture"]), {"loadedSubscriptions": 1, "coldCatalogs": 1, "unsafeNative": 0}
        )
        with self.assertRaisesRegex(AssertionError, "Unloaded thread activation"):
            await subscribe(cold["id"])
        # A channel may catch the RPC rejection. The final audit must still fail.
        with self.assertRaises(AssertionError):
            checks.summary(["fixture"])


if __name__ == "__main__":
    main()
