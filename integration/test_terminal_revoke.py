"""Offline checks for 014 FE13 #27. No product or browser execution."""

from copy import deepcopy
import json
import unittest

from scripts.build.common import read
import terminal_revoke as base
import terminal_revoke_probe as probe
import terminal_revoke_results as result


class RevokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = read(result.PATH)
        cls.lanes = cls.record["lanes"]
        cls.observer = cls.lanes["observer"]
        cls.rows = cls.observer["first"]["results"]
        cls.late = cls.rows["B-chromium-late"]["evidence"]

    def test_sources_and_scope(self):
        result.validate(self.record)
        self.assertFalse(self.record["runtime"])
        self.assertFalse(self.record["engineeringFirst"]["responseOrderKnown"])
        with self.assertRaises(ValueError):
            result.validate(self.record | {"runtime": True})
        with self.assertRaises(ValueError):
            result.validate(self.record | {"engineeringFirst": result.FIRST | {"responseOrderKnown": True}})
        changed = deepcopy(self.record)
        changed["source"]["terminal"][base.SUITE] = "0" * 64
        with self.assertRaises(ValueError):
            result.validate(changed)
        changed = deepcopy(self.record)
        changed["source"]["engineering"]["report"] = "0" * 64
        with self.assertRaises(ValueError):
            result.validate(changed)

    def test_one_original_case_per_process(self):
        labels = base.profiles(base.LANE)
        self.assertEqual(len(labels), 9)
        self.assertEqual(len(probe.profiles(probe.LANE)), 12)
        self.assertEqual(set(self.lanes["original"]["first"]["results"]), set(labels))
        for label in labels:
            engine, command = base.arguments(base.LANE, label)
            self.assertEqual(engine, label.split("-")[1])
            self.assertEqual(command[-1], str(base.FE / base.SUITE))
            self.assertIn("--test-concurrency=1", command)
            self.assertEqual(
                len([v for v in command if v.startswith("--test-name-pattern=^") and v.endswith("revoked$")]),
                1,
            )
        for name in ("B-firefox-late", "D-chromium-original1", "B-chromium-original4"):
            with self.assertRaises(ValueError):
                base.arguments(base.LANE, name)

    def test_observer_original_checks_and_timeouts(self):
        source = base.original(base.SUITE)
        for mode in probe.MODES:
            test = probe.suite(mode)
            self.assertEqual(source.count(b"assert."), test.count(b"assert."))
            for marker in (
                b"page.setDefaultTimeout(6000)",
                b"AbortSignal.timeout(9000)",
                b"assert.equal(fresh.manageable, change !== 'revoked')",
                b"check([open, 'close'])",
            ):
                self.assertIn(marker, test)
            self.assertLess(test.index(b"check([open, 'close'])"), test.index(b"throw originalFailure"))
            self.assertNotEqual(test, source)
        with self.assertRaises(ValueError):
            probe.suite("other")

    def test_single_tap_title_and_no_unrelated_output(self):
        text = "\n".join(
            (
                "TAP version 13",
                "ok 1 - " + base.TITLE,
                "1..1",
                "# tests 1",
                "# pass 1",
                "# fail 0",
                "# cancelled 0",
                "# skipped 0",
                "# todo 0",
                "# unrelated-note",
            )
        )

        def parse(s):
            return result.parse("original", "B-chromium-original1", 0, s, {})

        self.assertEqual(parse(text), dict(result="passed"))
        for wrong in (
            text.replace("revoked", "restricted"),
            text.replace("1..1", "1..2"),
            text.replace("# pass 1", "# pass 0").replace("# skipped 0", "# skipped 1"),
            text + "\n# Error: unhandledRejection",
            text + "\n# REVOKE {}",
        ):
            with self.assertRaises(ValueError):
                parse(wrong)

    def test_first_mismatch_not_overridden_by_successful_cleanup(self):
        text = "\n".join(
            (
                "TAP version 13",
                "# REVOKE " + json.dumps(self.late),
                "not ok 1 - " + base.TITLE,
                "  code: 'ERR_ASSERTION'",
                "  expected: false",
                "  actual: true",
                "  operator: 'strictEqual'",
                "  revoke-late.test.mjs:106:20",
                "1..1",
                "# tests 1",
                "# pass 0",
                "# fail 1",
                "# cancelled 0",
                "# skipped 0",
                "# todo 0",
            )
        )

        def parse(s):
            return result.parse("observer", "B-chromium-late", 1, s, {})

        entry = parse(text)
        self.assertTrue(entry["evidence"]["detached"])
        self.assertEqual(entry["result"], "assertion-failed")
        for bad in (
            text.replace("106:20", "100:20"),
            text.replace("actual: true", "actual: false"),
            text + "\n# REVOKE {}",
        ):
            with self.assertRaises(ValueError):
                parse(bad)

    def test_no_merging_original_and_retry(self):
        for broken in (
            {"first": self.observer["first"]},
            {"first": self.observer["retry"], "retry": self.observer["first"]},
            {"first": self.observer["first"], "retry": self.observer["first"]},
        ):
            with self.assertRaises(ValueError):
                result.validate_attempts("observer", broken)
        for change in (
            {"log": "0" * 64},
            {"exit": 0, "result": "passed"},
            {"start": "2025-01-01T00:00:00+00:00"},
        ):
            changed = deepcopy(self.observer)
            changed["retry"]["results"]["B-webkit-late"].update(change)
            with self.assertRaises(ValueError):
                result.validate_attempts("observer", changed)

    def test_response_order_and_selected_flag(self):
        matched = self.rows["B-chromium-matched"]["evidence"]
        for ev, change in (
            (self.late, {"selected": len(self.late["observations"])}),
            (self.late, {"selectedGrant": False}),
            (self.late, {"mismatched": False}),
            (self.late, {"changedAt": self.late["closedAt"]}),
            (self.late, {"observations": self.late["observations"][:-1]}),
            (matched, {"selected": matched["held"]}),
        ):
            with self.assertRaises(ValueError):
                result.observation(ev["mode"], ev | change)
        for change in (
            {"status": 503},
            {"grant": 1},
            {"revision": 2},
            {"delivery": 1},
            {"online": False},
            {"extra": "unused"},
        ):
            data = deepcopy(self.late)
            data["observations"][data["held"] - 1].update(change)
            with self.assertRaises(ValueError):
                result.observation("late", data)

    def test_closed_socket_is_not_enough(self):
        for change in (
            {"socketClosed": 2},
            {"sameEpoch": False},
            {"panes": 1},
            {"writes": 1},
            {"scans": 1},
            {"checked": False},
            {"detached": False},
            {"writes": False},
            *(
                {"traffic": self.late["traffic"] | {key: 2 if key != "total" else 3}}
                for key in self.late["traffic"]
            ),
        ):
            with self.assertRaises(ValueError):
                result.observation("late", self.late | change)


if __name__ == "__main__":
    unittest.main()
