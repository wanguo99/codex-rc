"""Keep the original timeout, connection change and source controls independent."""

from pathlib import Path
import unittest
import quota_023_source as source
import quota_023_trace as trace


class Quota(unittest.TestCase):
    def test_assignment_by_request_not_by_url(self):
        rows = trace.project(
            [
                [0, 1, "request", 1, "H064"],
                [1, 1, "request", 2, "H064"],
                [2, 1, "response", 2, 200],
                [3, 1, "response", 1, 200],
                [4, 1, "failed", 1],
            ]
        )
        self.assertEqual([r["headers"] for r in rows], [3, 2])
        self.assertEqual(rows[0]["failed"], 4)
        self.assertNotIn("failed", rows[1])
        with self.assertRaises(ValueError):
            trace.project([[0, 1, "request", 1, "H064"], [1, 2, "failed", 1]])

    def test_distinct_browser_inputs_and_original_fixture_lock(self):
        self.assertEqual(trace.nav.CASES, ("nav-cut", "nav-disconnect"))
        cut, observation = (trace.nav.history.CASES[key] for key in trace.nav.CASES)
        self.assertIn("--cut-limits-body --reload-ms 950", cut)
        self.assertEqual(observation, cut + " --observe-reconnect")
        record = source.receipt.reader.load(source.receipt.DOC / "quota-source.json")
        self.assertEqual(source.SHA, record["fixture"])
        self.assertEqual(record["runner"], source.digest(Path(source.__file__)))
        self.assertEqual(record["tests"], source.TITLES)

    def test_repeated_and_missing_tap_are_refused(self):
        names = [f"ok {i} - {name}" for i, name in enumerate(source.TITLES, 1)]
        footer = "1..18\n# tests 18\n# pass 18\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        self.assertEqual(source.observations("\n".join(names + [footer]), 0)["pass"], 18)
        for bad in [names[:-1], names[::-1], names + [names[-1]], names + [footer]]:
            with self.assertRaises(ValueError):
                source.observations("\n".join(bad + [footer]), 0)

    def test_extra_read_requires_observed_new_document_and_socket(self):
        events = dict(installed=2, pagehide=1, connections=2, disconnected=1, quotaReads=2, reloadStarted=1)
        stream = [
            [0, 1, "socket", 1],
            [1, 1, "request", 2, "H064"],
            [2, 1, "close", 1],
            [3, 1, "socket", 3],
            [4, 1, "request", 4, "H064"],
            [5, 1, "close", 3],
            [6, 1, "socket", 5],
            [7, 1, "request", 6, "H064"],
        ]
        self.assertEqual(trace.quota_phases(stream, events)["afterReload"], [6])
        for broken in [stream[:-1], stream[:4] + stream[5:], stream + [[8, 1, "request", 7, "H064"]]]:
            with self.assertRaises(ValueError):
                trace.quota_phases(broken, events)
        with self.assertRaises(ValueError):
            trace.quota_phases(stream, events | dict(installed=1))
