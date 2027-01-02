"""Keep both attempt indices in an observation change."""

import unittest

from archive_triage import Oracle
from rust_replay_delta import compare


class ReplayDelta(unittest.TestCase):
    def setUp(self):
        self.name = "job-rust-firefox"
        self.jobs = {self.name: Oracle("job", "source:6", ("W16-214",), (), (), "desktop")}

        def item(status, run=1):
            return dict(job=self.name, engine="firefox", status=status, run=run)

        self.first = {self.name: [(7, item("observed"))]}
        self.failure = {self.name: [(4, item("failed")), (9, item("failed", 2))]}
        self.recovered = {self.name: [(4, item("failed")), (9, item("observed", 2))]}

    def test_both_directions_and_recovery(self):
        rows, stats = compare("D", self.first, self.failure, self.jobs)
        self.assertEqual(rows[0][4:], ["7", "观察", "4|9", "失败|失败", "本次未取得", "W16-214"])
        self.assertEqual(stats, {(True, False): 1})
        rows, stats = compare("C", self.failure, self.recovered, self.jobs)
        self.assertEqual(rows[0][-3:-1], ["失败|观察", "本次取得"])
        self.assertEqual(stats, {(False, True): 1})
        self.assertEqual(compare("D", self.recovered, self.first, self.jobs), ([], {(True, True): 1}))

    def test_reject_incomplete_or_changed(self):
        for group, after in (("A", self.failure), ("D", {}), ("C", {self.name: self.failure[self.name][:1]})):
            with self.assertRaises(ValueError):
                compare(group, self.first, after, self.jobs)
        self.failure[self.name][0][1]["engine"] = "webkit"
        with self.assertRaises(ValueError):
            compare("C", self.first, self.failure, self.jobs)
