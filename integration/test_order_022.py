"""The two product reads and independent verification are different evidence."""

import unittest

import order_022 as evidence


class WindowTests(unittest.TestCase):
    def test_page_and_initial_reads(self):
        seq = [
            [0, 1, "request", 1, "H073"],
            [1, 2, "request", 2, "H114"],
            [2, 1, "request", 3, "H114"],
            [3, 1, "request", 4, "H073"],
            [4, 1, "request", 5, "H073"],
            [5, 1, "failed", 5],
        ]
        self.assertEqual(evidence.windows(seq), [[1], [4, 5]])

    def test_extra_read_is_not_a_confirmed_pair(self):
        tags = [
            "INT.ranks.confirmed",
            "INT.ranks.last.200.0213.0213.0213",
            "INT.ranks.revision.1-1.1-1.3-2.3-2.1",
        ]
        row = dict(case="ranks-confirm", state="passed", checks=tags)
        seq = [[0, 1, "request", 1, "H114"], [1, 1, "failed", 1]]
        for n in range(2, 6):
            seq.extend([[2, 1, "request", n, "H073"], [2, 1, "response", n, 200]])
        self.assertEqual(evidence.summary(row, seq)["tail"], seq)
        for broken in (seq + [[3, 1, "request", 6, "H073"]], seq[:-1], seq[:5] + [seq[6], seq[5]] + seq[7:]):
            with self.assertRaises(ValueError):
                evidence.summary(row, broken)
        with self.assertRaises(ValueError):
            evidence.summary(row | dict(checks=tags[:-1]), seq)

    def test_no_pass_from_rejected_mutation_or_wrong_source(self):
        with self.assertRaises(ValueError):
            evidence.summary(dict(case="ranks-reads", state="passed", checks=[]), [])
        self.assertEqual(evidence.summary(dict(case="ranks-reads", state="timeout"), [])["status"], "timeout")
