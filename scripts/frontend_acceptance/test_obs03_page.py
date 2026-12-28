"""Local native observer controls. No HTTP service or actual target."""

from unittest import IsolatedAsyncioTestCase, main

from obs03_page import NativeChecks
from soak_fixture import SyntheticWire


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
