"""FE13 A and B share the exact touch-cancel sequence at two reviewed coordinates."""

import unittest
from condition_assertions import condition_sites, strip_probe

NAME = "workspace/mobile-interactions"
PATH = f"frontend/tests/{NAME}.mjs"
BLOCK = [
    "        else assert.ok(await page.locator('.sessions').isVisible())",
    "        await transcript.dispatchEvent('touchcancel')",
    "        await settled()",
]


class MobileConditionLocation(unittest.TestCase):
    def test_only_exact_calls_at_either_known_start_are_removed(self):
        for start in (287, 288):
            with self.subTest(start=start):
                sites = condition_sites(NAME, [""] * (start - 1) + BLOCK)
                self.assertEqual(
                    sites,
                    {
                        start: ("else assert.ok", "captureCancel(page)"),
                        start + 2: ("await settled()", "cancelled(page, input, menu)"),
                    },
                )
                for number, (_, call) in sites.items():
                    original = BLOCK[number - start]
                    instrumented = original + "; await proof." + call
                    self.assertEqual(strip_probe(PATH, number, instrumented), original)
                    for bad in (
                        instrumented.lstrip(),
                        instrumented.replace("page", "different"),
                        instrumented + " ",
                    ):
                        self.assertEqual(strip_probe(PATH, number, bad), bad)
                    self.assertEqual(strip_probe(PATH, number + 2, instrumented), instrumented)

    def test_missing_ambiguous_wrong_event_and_unreviewed_moves_are_rejected(self):
        for lines in (
            [],
            [""] * 285 + BLOCK,
            [""] * 288 + BLOCK,
            [""] * 286 + BLOCK + BLOCK,
            [""] * 286 + [BLOCK[0], BLOCK[1].replace("touchcancel", "touchend"), BLOCK[2]],
            [""] * 286 + [BLOCK[0].replace(".sessions", ".chat"), *BLOCK[1:]],
            [""] * 286 + BLOCK[:2] + ["        await settled(other)"],
        ):
            with self.assertRaisesRegex(ValueError, "mobile-interactions"):
                condition_sites(NAME, lines)


if __name__ == "__main__":
    unittest.main()
