"""The replay matrix must keep engines and service variants separate."""

import argparse
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe11_replay import choose, jobs, run
from pair_evidence import Scenario, read_reports


class ReplayTests(unittest.TestCase):
    def test_one_oracle_per_distinct_input(self):
        queue = jobs()
        self.assertEqual(len(queue), len({(c, e) for c, e, _ in queue}))
        self.assertEqual(len(queue), len({c.name + "-" + e for c, e, _ in queue}))
        for service, size in (("rust", 2283), ("python", 2556)):
            args = argparse.Namespace(backend=service, entries=None, engine=None, start=0, limit=None)
            subset = choose(queue, args)
            self.assertEqual(len(subset), size)
            self.assertTrue(all(c.backend == service and evidence for c, _, evidence in subset))
            args.engine = "webkit"
            args.entries = ["connection_pair"]
            args.limit = 1
            (chosen,) = choose(queue, args)
            self.assertEqual((chosen[0].entry, chosen[1]), ("connection_pair", "webkit"))
            for invalid in (dict(limit=0), dict(start=-1), dict(start=size), dict(entries=["unknown"])):
                with self.assertRaises(ValueError):
                    choose(queue, argparse.Namespace(**(vars(args) | invalid)))

    @patch("fe11_replay.exercise")
    def test_failed_jobs_remain_in_the_report(self, exercise):
        job = (Scenario("connection_pair", "python"), "chromium", [])
        other = (job[0], "firefox", [])
        exercise.side_effect = [("one", "ValueError"), ("two", "pass")]
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            self.assertEqual(run([job, other], Path(folder), None, {}, 1), 1)
            rows = read_reports(Path(folder) / "results.jsonl")
            self.assertEqual(
                {row["name"]: row["status"] for row in rows}, {"one": "ValueError", "two": "pass"}
            )
            with self.assertRaises(FileExistsError):
                run([job], Path(folder), None, {}, 1)
