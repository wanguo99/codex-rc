"""Static source, provenance and distinction checks for D-only diagnostics."""

from copy import deepcopy
import unittest

import d_only as probe
import d_only_expiry as expiry
import d_only_review as review


class DOnly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = review.reference()

    def test_only_eight_archive_inputs_and_two_runs(self):
        self.assertEqual(
            [i["line"] for i, _, _ in self.items], [1011, 1017, 1023, 1892, 2209, 2210, 2212, 2520]
        )
        actual = [(rows[0]["failure"], rows[1].get("sourceLine")) for _, rows, _ in self.items]
        self.assertEqual(
            actual,
            [("timeout", 194)] * 3
            + [("timeout", 214)]
            + [("different-oracle", None)] * 3
            + [("assertion", 35)],
        )
        self.assertEqual(self.items[-1][0]["source"]["D"], "2243|3883")

    def test_no_service_or_timeout_change(self):
        for name in probe.FIXTURES:
            original = probe.original(name)
            for driver in (probe, expiry):
                updated = driver.project(name)
                self.assertEqual(original.count(b"\n"), updated.count(b"\n"))
                for item in (
                    b"assert.",
                    b"check(",
                    b"setDefaultTimeout(",
                    b"waitForResponse(",
                    b".waitFor(",
                    b"clearCookies(",
                    b"await stage(",
                ):
                    self.assertEqual(original.count(item), updated.count(item))
                if name.endswith(".py"):
                    self.assertEqual(original, updated)
        self.assertEqual(
            probe.original("registry_fixture.mjs").splitlines()[48], b"  context.setDefaultTimeout(10000)"
        )

    def test_original_arguments_and_groups(self):
        self.assertEqual(len(probe.CASES), 6)
        self.assertEqual(expiry.LABELS, ["D-upload", "C-upload"])
        for label, (engine, entry, case, narrow) in probe.CASES.items():
            kind, command = probe.args(label)
            self.assertEqual(kind, engine)
            self.assertEqual(command[-2:], ["--rust-binary", "candidate"])
            self.assertEqual("--narrow" in command, narrow)
            self.assertEqual(command[4], case)
            self.assertTrue(command[2].endswith(entry + ".py"))
            task = entry + "-case-" + case + ("-narrow" if narrow else "")
            self.assertIn((task, engine), [i["key"] for i, _, _ in self.items])
        with self.assertRaises(KeyError):
            probe.args("A-upload")

    def test_no_count_normalization_outside_its_scope(self):
        oracle = self.items[4][2]
        row = deepcopy(oracle)
        entry = row["checks"][1]
        entry["scope"] = entry["scope"].replace("拦截 2 次", "拦截 1 次")
        review.panel(row, oracle)
        for field, value in (("scope", "unrelated"), ("input", "touch"), ("check", "another.mjs:44")):
            changed = deepcopy(row)
            changed["checks"][1][field] = value
            with self.assertRaises(ValueError):
                review.panel(changed, oracle)
        with self.assertRaises(ValueError):
            review.panel(oracle, oracle)

    def test_no_silent_upload_or_authenticated_inference(self):
        observed = dict(
            control=0,
            control401=0,
            files=0,
            files401=0,
            sessions=1,
            login=True,
            admitted=False,
            eventsAfter=1,
            filesAfter=0,
            workspacesAfter=0,
        )
        self.assertEqual(
            review.observed("D-upload", "first", dict(observed=observed)), ("W16-214", 35, "assertion")
        )
        for change in (
            dict(admitted=True),
            dict(files=1, files401=1),
            dict(anonymous=True),
            dict(eventsAfter=True),
        ):
            with self.assertRaises(ValueError):
                review.observed("D-upload", "first", dict(observed=observed | change))
        routes = [["GET", k, 401] for k in ("preferences", "threads")] + [["GET", "session", 200]]
        control = dict(observed=observed | dict(replies=routes))
        review.observed("C-upload", "control", control)
        with self.assertRaises(ValueError):
            review.observed("D-upload", "control", control)

    def test_login_marker_does_not_establish_a_login_failure(self):
        state = dict(login=True, offline=True, aborted=True, waiting=True, queries=0, replies=0, ok=0)
        for label in ("D-401", "D-403", "D-404"):
            self.assertEqual(review.observed(label, "first", dict(observed=state)), ("login", 194, "timeout"))
        for change in (dict(login=False), dict(queries=1), dict(verified=True)):
            with self.assertRaises(ValueError):
                review.observed("D-401", "first", dict(observed=state | change))


if __name__ == "__main__":
    unittest.main()
