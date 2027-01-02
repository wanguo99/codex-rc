"""Negative controls for P1 transport evidence and legacy gap handling."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import priority_018_results as results
import priority_018_web as web


class ResultsTests(unittest.TestCase):
    def test_scope_profiles_require_their_own_pilot_and_both_viewports(self):
        rows = [
            dict(group="A", case=case, engine="chromium", view=view)
            for case in ("clients", *results.SCOPE)
            for view in ("desktop", "touch")
        ]
        results.validate_inputs("A", "scope", rows, {})
        for profile, changed in (
            ("scope", rows[:-1]),
            ("scope", rows[::-1]),
            ("repeat", rows[1:]),
            ("full", rows),
        ):
            with self.assertRaises(ValueError):
                results.validate_inputs("A", profile, changed, {})
        with self.assertRaises(ValueError):
            results.validate_inputs(
                "C", "repeat", [dict(r, group="C", case="early-current") for r in rows], {}
            )

    def test_web_filter_preserves_exact_names_and_rejects_skips(self):
        self.assertEqual(sum(map(len, web.SUITES.values())), 18)
        for key, cases in web.SUITES.items():
            n = len(cases)
            text = "".join(f"ok {i} - {name}\n" for i, name in enumerate(cases, 1))
            text += f"# tests {n}\n# pass {n}\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
            self.assertEqual(web.outcome(key, text, 0)["pass"], n)
            for bad in (
                text.replace(cases[0], cases[-1]),
                text.replace(cases[0], cases[0] + " # SKIP"),
                text.split("\n", 1)[1],
            ):
                with self.assertRaises(ValueError):
                    web.outcome(key, bad, 0)

    def test_request_identity_survives_reverse_delivery_and_body_failure(self):
        events = [
            [1, 1, "request", 1, "H096"],
            [2, 1, "request", 2, "H096"],
            [3, 1, "response", 2, 202],
            [4, 1, "response", 1, 200],
            [5, 1, "failed", 1],
            [6, 2, "request", 3, "H068"],
        ]
        view = results.transport(results.replay_trace.check(events))
        self.assertEqual(view["http"], {"H096": {"200-failed": 1, "202": 1}, "H068": {"pending": 1}})
        self.assertEqual(view["writes"], [[1, 1, 1, "H096", 200, 5], [2, 1, 2, "H096", 202, None]])
        self.assertEqual(view["signals"], [events[0], events[3], events[4]])
        with self.assertRaises(ValueError):
            results.replay_trace.check([*events, [7, 1, "response", 3, 200]])

    def test_partial_wrong_device_or_duplicate_dispatch(self):
        probe = dict(checks=[dict(input="touch", viewport={"width": 390, "height": 844})])
        observed = dict(writes=[[11, 1, 2, "H096", 200, None]])
        self.assertTrue(results.additional("receipt-first-start", "touch", probe, observed))
        self.assertFalse(results.additional("receipt-first-start", "desktop", probe, observed))
        self.assertFalse(results.additional("detached", "touch", probe, observed))
        observed["writes"] *= 2
        self.assertFalse(results.additional("receipt-first-start", "touch", probe, observed))
        observed["writes"].append([12, 1, 3, "H069", 200, None])
        self.assertFalse(results.additional("hold-beta-same", "touch", probe, observed))
        for count, cancelled, valid in ((0, False, False), (1, True, False), (1, False, True)):
            row = dict(observed, secondAuto=count, heldAborted=cancelled)
            self.assertEqual(results.additional("hold-beta-same", "touch", probe, row), valid)

    def test_target_and_scope_cannot_leak_from_report(self):
        scope = "alpha 自动 H068 次数 2，H069 后 beta 取消 false，保留 beta 未决与 alpha 新草稿，两端各发一条合成消息"
        checks = [dict(id="FE6.parallel.probe", scope=scope)]
        self.assertEqual(results.automatic(checks, True), dict(held="beta", secondAuto=2, heldAborted=False))
        with self.assertRaises(ValueError):
            results.automatic(checks, False)
        for value in (checks * 2, [dict(checks[0], scope=scope + " private")]):
            with self.assertRaises(ValueError):
                results.automatic(value, True)

    def test_old_gap_and_skips_cannot_count_as_success(self):
        with TemporaryDirectory() as folder:
            sample = dict(group="A", case="early-end", engine="chromium", view="touch")
            skipped = results.expand(Path(folder), dict(sample, state="not-run"))
            self.assertFalse(skipped["verified"])
            self.assertEqual(skipped["unconfirmed"], list(results.EARLY_IDS))
            old = results.expand(Path(folder), dict(sample, state="failed", checks=results.EARLY_IDS))
            self.assertFalse(old["verified"])
            with self.assertRaises(ValueError):
                results.expand(Path(folder), dict(sample, state="passed", checks=results.EARLY_IDS))


if __name__ == "__main__":
    unittest.main()
