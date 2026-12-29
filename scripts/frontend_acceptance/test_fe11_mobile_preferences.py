"""Negative controls for the FE11 6cf115d1 evidence reader. No browser or service."""

import unittest

from fe11_mobile_preferences import check_hits, check_probes, check_tap


class EvidenceTests(unittest.TestCase):
    def test_missing_skipped_failed_or_duplicate_title(self):
        log = """ok 1 - first
ok 2 - second
# tests 2
# pass 2
# fail 0
# cancelled 0
# skipped 0
# todo 0
"""
        self.assertEqual(check_tap(log, 2), ["first", "second"])
        for before, after in (
            ("second", "first"),
            ("ok 2", "not ok 2"),
            ("skipped 0", "skipped 1"),
            ("pass 2", "pass 1"),
            ("ok 1", "ok 3"),
        ):
            with self.subTest(before), self.assertRaises(ValueError):
                check_tap(log.replace(before, after), 2)

    def test_unreached_assertion_or_under_count(self):
        hits = {"probe:11": 1, "probe:12": 2}
        check_hits(hits, "probe", [11], {12: 2})
        with self.assertRaises(ValueError):
            check_hits(hits, "probe", [13])
        with self.assertRaises(ValueError):
            check_hits(hits, "probe", [11], {12: 3})

    def test_incomplete_observation(self):
        rows = [
            dict(
                probe="H073",
                visibleByMs=609,
                requests={"east": 2, "west": 3},
                confirmedPins=2,
                timeoutNotices=1,
                delays=[15000] * 3,
                retries=[2000] * 2,
            ),
            dict(probe="list", inset=None, gap=26, padding=34, scroll=26, approval=True, tapped=True),
            dict(probe="anchors", gaps=[64] * 5 + [8]),
            dict(probe="keyboard", edges=[8, 8]),
        ]
        for row in rows:
            row.update(engine="firefox", writes=0)
        check_probes("firefox", rows)
        with self.assertRaises(ValueError):
            check_probes("firefox", rows[:-1])
        with self.assertRaises(ValueError):
            check_probes("chromium", [dict(row, engine="chromium") for row in rows])
        for index, change in [
            (0, dict(writes=1)),
            (0, dict(requests={"east": 3, "west": 3})),
            (0, dict(timeoutNotices=2)),
            (0, dict(delays=[5000] * 3)),
            (0, dict(retries=[100] * 2)),
            (0, dict(confirmedPins=1)),
            (1, dict(tapped=False)),
            (1, dict(approval=False)),
            (1, dict(scroll=8)),
            (1, dict(inset=34)),
            (2, dict(gaps=[64] * 6)),
            (3, dict(edges=[8])),
            (3, dict(edges=[8, 64])),
        ]:
            with self.subTest(change), self.assertRaises(ValueError):
                check_probes("firefox", [row | change if i == index else row for i, row in enumerate(rows)])


if __name__ == "__main__":
    unittest.main()
