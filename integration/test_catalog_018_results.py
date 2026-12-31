"""An early POST or a same-path response from a different page must fail."""

import unittest

from catalog_018_results import before_submit
from creation_018 import assess


class CreationOrder(unittest.TestCase):
    def test_response_must_precede_post_on_same_page(self):
        seq = []
        for i, key in enumerate(["H045", "H070", "H067", "H081"]):
            seq.extend([[i * 2, 1, "request", i, key], [i * 2 + 1, 1, "response", i, 200]])
        self.assertEqual(len(before_submit(seq)), 4)
        for bad in [
            seq[:5] + [seq[6], seq[5], seq[7]],
            seq[:5] + [[5, 2, "response", 2, 200]] + seq[6:],
            seq[:5] + [[5, 1, "response", 2, 403]] + seq[6:],
            seq + [seq[5]],
        ]:
            with self.assertRaises(ValueError):
                before_submit(bad)

    def test_first_and_latest_conditions_are_independent(self):
        checks = [
            "INT.create.window.beforeDispatch.1",
            "INT.create.window.last.1",
            "INT.create.preflight.1",
            "INT.create.posts.1",
            "INT.create.rejected",
            "W10-029",
            "W10-039",
            "FE11.creation.native",
            "FE3.account.scope",
            *("INT.create.window." + h + ".1.1.1" for h in ("H045", "H070", "H067")),
        ]
        self.assertTrue(assess(dict(case="creation-window", checks=checks), {}))
        for key in checks:
            self.assertFalse(assess(dict(case="creation-window", checks=[s for s in checks if s != key]), {}))
