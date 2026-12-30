"""Split observations do not authorize writes, change assertions or replace missing data."""

import unittest
import review_016_detail as extra
import review_016 as src


class Details(unittest.TestCase):
    def test_no_other_change(self):
        name = src.ENTRY + ".mjs"
        body = src.git(src.ROOT, "show", src.FRONT + ":" + src.PREFIX + name)
        for group in "BD":
            diagnostic = extra.fixture(name, body, group)
            self.assertEqual(diagnostic.replace(extra.EXTRA.encode(), b""), src.fixture(name, body, group))
            for op in ("activate(", "fetch(", "dispatchEvent(", "click("):
                self.assertNotIn(op, extra.EXTRA)

    def test_partial(self):
        def report(flag, passed):
            return dict(
                case="reconcile",
                passed=passed,
                checks=src.CHECKS[:5]
                + extra.DETAIL
                + ["INT.guard." + flag]
                + (src.CHECKS[5:] if passed else []),
            )

        extra.verify_result(report("stale", False))
        extra.verify_result(report("cleared", True))
        for flag in ("unknown", "stale"):
            with self.assertRaises(ValueError):
                extra.verify_result(report(flag, True))
