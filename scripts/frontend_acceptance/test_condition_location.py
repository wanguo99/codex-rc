"""Only the reviewed, exact deletion-dialog wait may carry its result probe."""

from unittest import TestCase

from condition_assertions import LINKED_LINE, LINKED_TEST, condition_sites, strip_probe


class LinkedLocationTests(TestCase):
    def test_historical_and_current_locations(self):
        path = "frontend/tests/workspace/session-actions.mjs"
        for n in (236, 364):
            source = [""] * (n - 1) + [LINKED_LINE]
            self.assertEqual(condition_sites(LINKED_TEST, source), {n: ("在原终端退出", "linked(dialog)")})
            injected = LINKED_LINE + "; await proof.linked(dialog)"
            self.assertEqual(strip_probe(path, n, injected), LINKED_LINE)
            self.assertEqual(strip_probe(path, n + 1, injected), injected)
            other = injected.replace("dialog.getByText", "unrelated.getByText")
            self.assertEqual(strip_probe(path, n, other), other)

    def test_missing_duplicate_rewritten_and_unreviewed_location(self):
        good = [""] * 235 + [LINKED_LINE]
        for lines in [
            [],
            ["", *good],
            [*good, LINKED_LINE],
            [*good[:-1], LINKED_LINE.replace("waitFor", "count")],
        ]:
            with self.assertRaisesRegex(ValueError, "session-actions"):
                condition_sites(LINKED_TEST, lines)
