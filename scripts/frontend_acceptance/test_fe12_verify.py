import unittest
from collections import Counter

from fe12_verify import paired, peers, records


class PublishedRuns(unittest.TestCase):
    def test_peer_build_and_delivery(self):
        rows = records("peers")
        self.assertEqual(peers(rows), 12)
        for mutation in ({"backend": "wrong"}, {"checks": rows[0]["checks"][:-1]}):
            with self.assertRaises(ValueError):
                peers([dict(rows[0], **mutation), *rows[1:]])

    def test_distinguish_failures(self):
        rows = records("pairs")
        totals = paired(rows)
        counts = Counter(row["status"] for row in rows if "case" in row)
        self.assertEqual(counts["observed"] + counts["failed"], 216)
        self.assertEqual(sum(v.get("failed", 0) for v in totals.values()), counts["failed"])

    def test_reject_lost_or_substituted_engine(self):
        rows = records("pairs")
        for invalid in (rows[:-1], [*rows[:-1], rows[-2]]):
            with self.assertRaises(ValueError):
                paired(invalid)

    def test_no_partial_success_or_build_substitution(self):
        rows = records("pairs")
        first = next(i for i, row in enumerate(rows) if row.get("status") == "failed")
        for i, change in [(first, {"checks": ["W18-471"]}), (0, {"manifestSha256": "0" * 64})]:
            invalid = rows.copy()
            invalid[i] = dict(rows[i], **change)
            with self.assertRaises(ValueError):
                paired(invalid)
