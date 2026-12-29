"""Do not turn one service's results or a partial run into a two-sided WSS finding."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from channel_results import close_status, paired_cases
from explain import ACCOUNT_NOTICE, observe_cycles, reference_notice
from explain import NOTICE_429, NOTICE_IDS, PROMPT_CASES, PROMPT_IDS, additional_observation
from paired import CLIENTS, EVENTS, summarize
from service_lab import select_engine


class Channels(unittest.TestCase):
    def test_error_after_replacement_never_counts_as_clean_close(self):
        p = "Python replacement\nINT replacement 1 0 1\nPASS Python replacement\n"
        r = "Rust replacement\nINT replacement 0 1 1\nPASS Rust replacement\n"
        self.assertEqual(close_status(p + r)["Rust"], dict(clean=False, errors=1, closed=True))
        for raw in (
            p,
            r,
            p + p + r,
            p + r.replace("0 1 1", "1 1 1"),
            p + r.replace("0 1 1", "0 1 0"),
            r + p.splitlines()[1],
        ):
            with self.assertRaises(ValueError):
                close_status(raw)

    def test_one_side_can_never_prove_both(self):
        py = "Python reconnect\nPASS Python reconnect\n"
        rs = py.replace("Python", "Rust")
        self.assertEqual(paired_cases("live_reconnect", py + rs), ["reconnect"])
        for wrong in (
            py,
            rs,
            py + py,
            rs + rs,
            py + rs.replace("PASS Rust", "PASS Python"),
            py + "PASS Rust reconnect",
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                paired_cases("live_reconnect", wrong)
        self.assertEqual(
            paired_cases("live_reconnect", py + "Rust reconnect", interrupted=True),
            dict(beforeFailure={"Python": ["reconnect"], "Rust": []}, lastStarted=["Rust", "reconnect"]),
        )

    def test_short_labels_also_require_distinct_service_starts(self):
        py = "Python scope\nPASS scope\nPython pending\nPASS pending\nPython abrupt\nPASS abrupt\n"
        self.assertEqual(len(paired_cases("live_scope", py + py.replace("Python", "Rust"))), 3)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            paired_cases("live_scope", py + py)

    def test_browser_must_validate_frame_and_native_sequence(self):
        checks = CLIENTS | EVENTS

        def report(names):
            return summarize(
                dict(engine="chromium", backend="rust", publicFiles=4, checks=[dict(id=k) for k in names]),
                0,
                "chromium",
                "C",
                "events",
                4,
            )["passed"]

        self.assertTrue(report(checks))
        for missing in checks:
            self.assertFalse(report(checks - {missing}))

    def test_original_notice_checks_cannot_replace_current_or_incomplete_runs(self):
        for scenario, (_, _, ids) in ACCOUNT_NOTICE.items():

            def valid(group, checks):
                return summarize(
                    dict(
                        engine="webkit", backend="python", publicFiles=4, checks=[dict(id=k) for k in checks]
                    ),
                    0,
                    "webkit",
                    group,
                    scenario,
                    4,
                )["passed"]

            self.assertTrue(valid("A", ids))
            self.assertFalse(valid("B", ids))
            for missing in ids:
                self.assertFalse(valid("A", ids - {missing}))
            with self.assertRaisesRegex(ValueError, "separately"):
                reference_notice(Path(), ["clients", scenario], "D")
            with self.assertRaisesRegex(ValueError, "separately"):
                reference_notice(Path(), ["clients", scenario, "registry-deadline"], "A")

    def test_recovery_and_prompt_edits_need_the_specific_observations(self):
        def accepted(scenario, ids):
            return summarize(
                dict(engine="webkit", backend="python", publicFiles=4, checks=[dict(id=k) for k in ids]),
                0,
                "webkit",
                "B",
                scenario,
                4,
            )["passed"]

        for case in (NOTICE_429, *PROMPT_CASES):
            keys = list(NOTICE_IDS) if case == NOTICE_429 else list(PROMPT_IDS) + ["FE3.account.scope"] * 2
            if case in ("prompt-initial", "prompt-server"):
                keys.extend(["INT.prompt.first.1", "INT.prompt.first.2"])
            with self.subTest(case):
                self.assertTrue(accepted(case, keys))
                for i in range(len(keys)):
                    self.assertFalse(accepted(case, keys[:i] + keys[i + 1 :]))
                if case in PROMPT_CASES:
                    self.assertFalse(accepted(case, keys + ["INT.prompt.lost.1"]))
                with self.assertRaisesRegex(ValueError, "Separate"):
                    additional_observation(Path(), ["clients", case, "events"])
                with self.assertRaisesRegex(ValueError, "Separate"):
                    additional_observation(Path(), [case])
        with self.assertRaisesRegex(ValueError, "Separate"):
            additional_observation(Path(), ["clients", *PROMPT_CASES])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "scripts/frontend_acceptance/fe13_prompt_pair.mjs"
            path.parent.mkdir(parents=True)
            path.write_text("new source")
            with self.assertRaisesRegex(ValueError, "Review"):
                additional_observation(Path(tmp), ["clients", "prompt-initial"])

    def test_unsupported_js_and_mixed_experiments_are_rejected(self):
        for engine in ("chromium", "firefox", "webkit"):
            with self.assertRaisesRegex(ValueError, "Review"):
                select_engine("terminal_browser", b"chromium", engine)
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "separate"):
                observe_cycles(Path(tmp), ["clients", "trace-activity-history", "activity-history"])
            path = Path(tmp) / "scripts/frontend_acceptance/activity_history_pair.mjs"
            path.parent.mkdir(parents=True)
            path.write_text("different implementation")
            with self.assertRaisesRegex(ValueError, "Review"):
                observe_cycles(Path(tmp), ["clients", "trace-activity-history"])


if __name__ == "__main__":
    unittest.main()
