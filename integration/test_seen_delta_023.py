"""Pin the diagnostic changes and reject unrelated failures or unsafe timing payloads."""

from copy import deepcopy
import json
import unittest

from batch import BE, ROOT, git, read_pins
import seen_delta_023 as driver
import seen_delta_023_results as reader


class SeenDiagnostic(unittest.TestCase):
    def test_delta_is_diagnostic_only(self):
        pins = read_pins(driver.original.CONFIG)
        old = git(ROOT, "show", pins[BE] + ":scripts/rust_order_seen.mjs")
        new = driver.change(pins)
        start = b"if (Date.now() >= deadline) {"
        end = b"assert.fail('visible reply did not reach markSeen in ' + coordinator.path)"
        self.assertEqual(old.split(start)[0], new.split(start)[0])
        self.assertEqual(old.split(end)[1], new.split(end)[1])
        self.assertIn(b"const deadline = Date.now() + 5000", new)
        with self.assertRaises(ValueError):
            driver.change(pins | {BE: driver.DELTA})
        path = ":scripts/rust_update_polling.mjs"
        old, new = (git(ROOT, "show", ref + path) for ref in (pins[BE], driver.DELTA))
        for a, b in (
            (b"let identityFailures", b"let blocked = false"),
            (b"  const display = await page", b"  const blockedWrite"),
        ):
            new = new[: new.index(a)] + new[new.index(b, new.index(a)) :]
        self.assertEqual(old, new)

    def setUp(self):
        self.payload = dict(
            masked=1,
            version="100.0.123.4",
            diagnostic=dict(
                outcome="failed",
                visit=0,
                scripts=1,
                offsets=[0, 123],
                visible=True,
                bottom=0,
                reads=[dict(kind="targets", end=10, status=200), dict(kind="transcript", end=12, status=200)],
            ),
        )

    def lines(self, obj):
        return ["Rust failed", reader.PREFIX + json.dumps(obj), reader.MISSED + "test.js", reader.STOP]

    def test_requires_actual_coverage_and_expected_assertion(self):
        valid = self.lines(self.payload)
        self.assertEqual(reader.diagnostic(valid, "test.js"), self.payload)
        for lines in (
            self.lines(self.payload | {"masked": 0}),
            self.lines(self.payload | {"masked": True}),
            valid[:-1],
            valid + ["PASS Rust failed"],
            valid[:1] + valid,
            valid[:2] + valid[3:],
            ["Python failed"] + valid[1:],
        ):
            with self.assertRaises(ValueError):
                reader.diagnostic(lines, "test.js")

    def test_rejects_unexpected_fields_operations_and_timing(self):
        for change in (
            dict(url="redacted"),
            dict(kind="unknown"),
            dict(end=5),
            dict(status=404),
            dict(status=True),
        ):
            invalid = deepcopy(self.payload)
            invalid["diagnostic"]["reads"][1].update(change)
            with self.assertRaises(ValueError):
                reader.diagnostic(self.lines(invalid), "test.js")
        for change in (dict(offsets=[1, 1]), dict(visit=1), dict(visible=False), dict(bottom=70)):
            invalid = deepcopy(self.payload)
            invalid["diagnostic"].update(change)
            with self.assertRaises(ValueError):
                reader.diagnostic(self.lines(invalid), "test.js")
