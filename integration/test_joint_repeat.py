"""The replay schedule covers each failed input once and tracks client setup separately."""

from collections import Counter
import unittest

import joint
import joint_repeat as repeat


def row(key, passed=False):
    return dict(zip(("group", "case", "engine", "view"), key, strict=True), passed=passed, batch="a", run="b")


class Repeat(unittest.TestCase):
    def test_sparse_cases_and_prior(self):
        suite = joint.Inputs("wait blank", "AC", ("chromium", "firefox"), ("desktop", "touch"))

        def k(g, name, engine="chromium", view="desktop"):
            return g, name, engine, view

        failed = {
            k("A", "wait"),
            k("A", "wait", "firefox"),
            k("A", "blank", view="touch"),
            k("C", "clients"),
            k("C", "wait"),
            k("C", "blank", "firefox", "touch"),
        }
        prior = {k("C", "wait"), k("C", "clients")}
        jobs = repeat.schedule("example", suite, failed, prior)
        seen = Counter(key for _, job in jobs for key in job.scope())
        self.assertEqual({key for key in seen if key[1] != "clients"}, failed - prior)
        self.assertEqual(set(seen.values()), {1})
        self.assertNotIn(k("C", "clients"), seen)
        self.assertEqual(repeat.schedule("example", suite, set(), set()), [])
        with self.assertRaises(ValueError):
            repeat.schedule("bad", suite, {k("D", "wait")}, set())
        with self.assertRaises(ValueError):
            repeat.schedule("bad", suite, set(), {k("C", "unknown")})

    def test_prior_control_and_client_only(self):
        suite = joint.Inputs("wait", "B", ("firefox",), ("touch",))
        inputs = sorted(suite.scope())
        client, task = map(row, inputs)
        jobs = repeat.schedule("one", suite, {inputs[0]}, set())
        self.assertEqual(jobs[0][1].scope(), {inputs[0]})
        control = dict(client, passed=True)
        result = repeat.review([client, task], [client], [control, dict(task, passed=True)])
        self.assertEqual([v["source"] for v in result["compared"]], ["prior", "repeat"])
        self.assertEqual([v["passed"] for v in result["compared"]], [False, True])
        self.assertEqual(len(result["extra"]), 1)
        self.assertEqual(result["extra"][0]["line"], 1)

    def test_inconsistent_and_unnecessary_replays(self):
        client = row(("B", "clients", "webkit", "touch"), True)
        task = dict(client, case="wait", passed=False)
        for first, prior, new in [
            ([client, task], [], []),
            ([client, task], [], [task, task]),
            ([client, task], [task], [task]),
            ([client, task], [], [dict(task, run="c")]),
            ([client, task], [], [dict(client, batch="c"), task]),
            ([client, task], [], [dict(task, group="D")]),
            ([client, task, task], [], [task]),
            ([client, dict(task, passed=True)], [], [task]),
        ]:
            with self.assertRaises(ValueError):
                repeat.review(first, prior, new)
