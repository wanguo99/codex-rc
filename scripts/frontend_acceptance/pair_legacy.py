"""W24-788 and W24-794 on the Python H015/H016 endpoints with a disposable private store."""

import unittest

from catalog_fixture import CatalogFixture
from test_personal_sync import APPEARANCE, MENU_ORDER, SETTINGS


class LegacyPreferences(CatalogFixture):
    async def test_omitted_fields_survive_valid_conflicting_and_invalid_requests(self):
        async def save(revision, settings, expected=200):
            body = {"revision": revision, "settings": settings}
            response = await self.a.put(APPEARANCE, json=body)
            self.assertEqual(response.status_code, expected)
            return response.json()

        async def read():
            response = await self.a.get(APPEARANCE)
            self.assertEqual(response.status_code, 200)
            return response.json()

        first = await save(0, SETTINGS)
        self.assertEqual(first["settings"]["planStageOrder"], "reverse")
        self.assertEqual(first["settings"]["chatSwipeLeft"], "plan")
        self.assertEqual(first["settings"]["chatButtons"], ["plan", "terminal", "planMode"])
        layout = {
            "sessionMenuActions": ["children", "plan"],
            "sessionMenuOrder": list(reversed(MENU_ORDER)),
            "planStageOrder": "unfinished",
            "chatSwipeLeft": "menu",
            "chatButtons": [],
        }
        await save(1, {**SETTINGS, **layout})
        original = await read()
        self.assertEqual(original, {"revision": 2, "settings": {**first["settings"], **layout}})
        # A previous client writes only its own controls and loses a race to this layout.
        legacy = {**SETTINGS, "chatWidth": 68}
        await save(1, legacy, 409)
        self.assertEqual(await read(), original)
        await save(2, legacy)
        current = await read()
        self.assertEqual(current, {"revision": 3, "settings": {**original["settings"], **legacy}})

        for bad in (
            {"planStageOrder": "unexpected"},
            {"planStageOrder": None},
            {"chatSwipeLeft": "terminal"},
            {"chatSwipeLeft": None},
            {"chatButtons": ["unknown"]},
            {"chatButtons": ["plan", "plan"]},
            {"chatButtons": ["plan", "terminal", "planMode", "plan"]},
            {"chatButtons": None},
            {"chatButtons": "plan"},
        ):
            with self.subTest(bad=bad):
                await save(3, {**SETTINGS, **bad}, 422)
                self.assertEqual(await read(), current)
        self.assertEqual((await self.b.get(APPEARANCE)).json(), {"revision": 0, "settings": None})


if __name__ == "__main__":
    unittest.main()
