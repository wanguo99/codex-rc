"""Reject unrelated error signatures, missing calls and accidental fixture changes."""

from copy import deepcopy
import unittest

from batch import BE, ROOT, git, read_pins
import input_023_exact as narrowed
import input_023_results as reader


class BrowserInput(unittest.TestCase):
    def test_first_failure_cannot_start_the_rust_half(self):
        lines = [
            "route.continue: Route is already handled!",
            "    at scripts/rust_input_browser.mjs:57:30 {",
            "rust_diff.CheckFailed: Chromium input limits",
        ]
        state = reader.classify(lines, 1)
        self.assertEqual((state["Python"], state["Rust"]), ("failed", "not-run"))
        second = reader.classify([reader.PASS[0], *lines], 1)
        self.assertEqual((second["Python"], second["Rust"]), ("passed", "failed"))
        for other in (
            [],
            lines[:-1],
            lines[:1] + lines,
            [lines[0], lines[1].replace("57:30", "55:24"), lines[2]],
        ):
            self.assertEqual(reader.classify(other, 1)["failure"], "unclassified")
        self.assertEqual(reader.classify([*reader.PASS, reader.FINISH], 0)["Rust"], "passed")
        for invalid in (lines, reader.PASS, [*reversed(reader.PASS), reader.FINISH]):
            with self.assertRaises(ValueError):
                reader.classify(invalid, 0)

    def test_four_distinct_completion_orders(self):
        rows = [
            dict(mode=k, version="158.0.1.2", requests=1, gets=1, handled=1, events=v.split())
            for k, v in reader.EXPECTED.items()
        ]
        reader.check_control(rows)
        for edit in (
            dict(handled=0),
            dict(requests=2),
            dict(gets=True),
            dict(events=rows[3]["events"]),
            dict(events=rows[0]["events"][:-1]),
        ):
            changed = deepcopy(rows)
            changed[0].update(edit)
            with self.assertRaises(ValueError):
                reader.check_control(changed)
        with self.assertRaises(ValueError):
            reader.check_control(rows[:-1])

    def test_exact_h101_preserves_all_checks(self):
        pins = read_pins(narrowed.original.locked.CONFIG)
        raw = git(ROOT, "show", pins[BE] + ":scripts/rust_input_browser.mjs")
        changed = narrowed.exact(raw)
        self.assertEqual(changed.replace(narrowed.AFTER, narrowed.BEFORE), raw)
        delta = [
            i
            for i, (a, b) in enumerate(zip(raw.splitlines(), changed.splitlines(), strict=True), 1)
            if a != b
        ]
        self.assertEqual(delta, [91])
        self.assertIn(b"new URLSearchParams({ connectionEpoch: epoch })", changed.splitlines()[90])
        with self.assertRaises(ValueError):
            narrowed.exact(changed)
