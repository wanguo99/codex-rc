"""A page-wide count may never fill the gap left by a particular API request."""

import unittest

from navigation_counts import DOC, counts, read


def sample(*extra, cancelled=1, failed=0, sent=1):
    return counts(
        dict(events=dict(requestCancelled=cancelled, requestFailed=failed), timing=dict(cancelled=sent)),
        [[2, 1, "request", 1, "H096"], [3, 1, "response", 1, 200], [4, 1, "request", 2, "H086"], *extra],
    )


class NavigationCountTests(unittest.TestCase):
    def test_same_residual_with_or_without_control_headers(self):
        gap = sample()
        complete = sample([5, 1, "response", 2, 200])
        self.assertEqual(gap["difference"], complete["difference"])
        self.assertEqual(gap["noResponseOrFailure"], [[2, "H086"]])
        self.assertEqual(complete["noResponseOrFailure"], [])
        self.assertNotIn("failed", gap["controlsAfterAck"][0])

    def test_failure_after_headers_remains_counted(self):
        data = sample([5, 1, "response", 2, 200], [6, 1, "failed", 2], cancelled=1, failed=1)
        self.assertEqual(data["apiFailed"], [2])
        self.assertEqual(data["difference"], 1)
        self.assertEqual(data["controlsAfterAck"][0]["failed"], 6)

    def test_unrelated_same_route_cannot_set_status(self):
        data = sample([6, 1, "request", 3, "H086"], [7, 1, "response", 3, 200], sent=0)
        self.assertEqual(data["difference"], 1)
        self.assertEqual(data["noResponseOrFailure"], [[2, "H086"]])
        self.assertNotIn("headers", data["controlsAfterAck"][0])

    def test_reject_bad_count_or_wrong_request(self):
        with self.assertRaises(ValueError):
            sample(cancelled=True)
        with self.assertRaises(ValueError):
            sample([5, 1, "failed", 3])

    def test_reviewed_comparisons(self):
        data = read(DOC / "navigation-counts.json")
        self.assertEqual(data["observed"], [[0, 0, 8], [1, 1, 12]])
        rows = [r for r in data["rows"] if r["sent204"]]
        self.assertEqual(len(rows), 12)
        self.assertEqual(sum(not r["noResponseOrFailure"] for r in rows), 9)
        missing = [r for r in rows if any(label == "H086" for _, label in r["noResponseOrFailure"])]
        self.assertEqual([r["profile"] for r in missing], ["A-nav-cut-firefox-touch"])
        self.assertEqual(missing[0]["apiFailed"], [94, 95, 32])
        self.assertEqual(missing[0]["noResponseOrFailure"], [[96, "H086"]])


if __name__ == "__main__":
    unittest.main()
