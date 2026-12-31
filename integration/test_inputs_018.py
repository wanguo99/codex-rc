"""Reject positive reports missing the decisive directory or subscription assertions."""

import unittest

import directory_018 as paths
import discovery_018 as watch


class CurrentInputs(unittest.TestCase):
    def test_directory(self):
        checks = sorted(paths.CHECKS)
        for view, key, other in (("touch", "W11-040", "W11-039"), ("desktop", "W11-039", "W11-040")):
            row = dict(case="filtered-paths", view=view, checks=checks + [key])
            self.assertTrue(paths.assess(row, {}))
            for missing in checks:
                self.assertFalse(
                    paths.assess(dict(row, checks=[k for k in row["checks"] if k != missing]), {})
                )
            for invalid in (
                checks + [other],
                checks + [key, key],
                row["checks"] + ["W11-044.cursorMismatch"],
            ):
                self.assertFalse(paths.assess(dict(row, checks=invalid), {}))

    def test_subscription_requires_quiet_before_third(self):
        case = "subscription-watch"
        ids = watch.catalog.ASSERTIONS["catalog-watch"]
        self.assertTrue(watch.assess(dict(case=case, checks=ids), {}))
        for invalid in (watch.catalog.LEGACY["legacy-discovery-watch"], ids[:-1], ids + ids[-1:]):
            self.assertFalse(watch.assess(dict(case=case, checks=invalid), {}))

    def test_backoff(self):
        ids = watch.catalog.ASSERTIONS["catalog-backoff"]
        self.assertTrue(watch.assess(dict(case="subscription-backoff", checks=ids), {}))
        self.assertFalse(watch.assess(dict(case="subscription-backoff", checks=ids[:-2] + ids[-1:]), {}))
        self.assertFalse(watch.assess(dict(case="catalog-unknown", checks=ids), {}))
