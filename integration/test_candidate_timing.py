"""Validate the exact candidate timing programs without starting a browser or product."""

import json
from hashlib import sha256
import shutil
import subprocess
import unittest

from batch import ROOT, read_pins
import candidate_timing as timing
import candidate_timing_order as edge
import candidate_timing_target as rename


class TimingCandidate(unittest.TestCase):
    def test_exact_attempts_and_same_instrumentation(self):
        pins = read_pins(ROOT / "integration/batches/010.json")
        schedule = {
            name: [dict(mode="initial", exit=1), dict(mode="repeat", exit=0)] for name in timing.MODES
        }
        service = dict(initialFailures=["late", "chat_controls"], attempts=schedule)
        work = timing.schedule(service)
        self.assertEqual(len(work), 8)
        refs = json.loads(timing.SOURCE.read_bytes())
        for (case, mode, _), ref in zip(work, refs, strict=True):
            _, raw, measured = timing.script(pins, case, mode)
            self.assertEqual((case, mode), (ref["case"], ref["mode"]))
            self.assertEqual(sha256(measured).hexdigest(), ref["probe"])
            self.assertEqual(sha256(raw).hexdigest(), ref["original"])
            self.assertEqual(
                raw.count(b"page.setDefaultTimeout("), measured.count(b"page.setDefaultTimeout(")
            )
            self.assertLessEqual(raw.count(b"assert."), measured.count(b"assert."))
        with self.assertRaises(ValueError):
            timing.script(pins, "late", "stable")
        with self.assertRaises(ValueError):
            timing.script(read_pins(ROOT / "integration/batches/001.json"), "late", "timing")
        service["initialFailures"] = ["late"]
        self.assertEqual(len(timing.schedule(service)), 2)
        schedule["late"].pop()
        with self.assertRaisesRegex(ValueError, "Missing original"):
            timing.schedule(service)
        service["initialFailures"] = []
        with self.assertRaisesRegex(ValueError, "No applicable"):
            timing.schedule(service)

    def test_order_audit_is_strictly_additive(self):
        pins = read_pins(ROOT / "integration/batches/010.json")
        _, raw, measured = timing.script(pins, "order_keys", "edge")
        self.assertEqual(raw.count(b"assert."), measured.count(b"assert."))
        self.assertTrue(all(line in measured.splitlines() for line in raw.splitlines() if line.strip()))
        self.assertEqual(measured.count(b"setDefaultTimeout("), raw.count(b"setDefaultTimeout("))
        with self.assertRaises(ValueError):
            edge.script(raw + b" ")
        with self.assertRaises(ValueError):
            timing.script(pins, "order_keys", "timing")
        suite = dict(
            initialFailures=["order_keys"],
            attempts=dict(order_keys=[dict(mode="initial", exit=1), dict(mode="repeat", exit=0)]),
        )
        self.assertEqual(timing.schedule(suite), [("order_keys", "edge", 1), ("order_keys", "edge", 2)])

    def test_order_does_not_attribute_unknown_requests_or_award_incomplete_phases(self):
        stages = "Python cross\n"
        failed = "ArrowDown past the edge must not issue a request\nactual: [ 'GET' ],\nexpected: [],\n"
        actual = edge.result(stages + failed, 1, measured=False)
        self.assertEqual(
            actual, dict(exit=1, complete=0, lastStarted="Python cross", key="ArrowDown", methods=["GET"])
        )
        observed = dict(
            mode="recent", completed=1, writes=0, total=1, counters=[[1, "visible", "GET", "H073"]]
        )

        def inspect(row):
            return edge.result(stages + edge.PREFIX + json.dumps(row) + "\n" + failed, 1)

        self.assertEqual(inspect(observed)["boundaries"], [[observed]])
        for bad in [
            dict(total=0),
            dict(total=True),
            dict(mode="manual"),
            dict(unreviewed=0),
            dict(completed=2),
            dict(counters=[[1, "visible", "GET", "H114"]]),
            dict(counters=[[1, "visible", "GET", "example"]]),
            dict(counters=[[1, "visible", "PATCH", "H114"]]),
        ]:
            with self.assertRaises(ValueError):
                inspect({**observed, **bad})

        def sample(mode):
            return (
                edge.PREFIX + json.dumps(dict(mode=mode, completed=2, writes=0, total=0, counters=[])) + "\n"
            )

        sections = [
            step + "\n" + sample("recent") + sample("manual") + "PASS " + step + "\n" for step in edge.STEPS
        ]
        self.assertEqual(edge.result("".join(sections), 0)["complete"], 4)
        for bad in [
            "".join(reversed(sections)),
            "".join(sections[:-1]),
            sections[0].replace(sample("manual"), ""),
        ]:
            with self.assertRaises(ValueError):
                edge.result(bad, 0)

    @unittest.skipUnless(shutil.which("node"), "Node required to exercise the edge counter")
    def test_order_listener_classifies_local_events_but_still_rejects_any_request(self):
        pins = read_pins(ROOT / "integration/batches/010.json")
        source = timing.script(pins, "order_keys", "edge")[2].decode()
        code = source[source.index("async function boundaries") : source.index("async function press")]
        fixture = """
import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
const origin = 'https://127.0.0.1:12345'
const writes = 0
const rows = page => ({
  nth: index => ({ press: async () => {
    if (index !== 1) return
    for (const [method, path] of [
      ['GET','/api/v2/targets/example/preferences?ignored=yes'],
      ['GET','/api/v2/targets/example/threads'],
      ['GET','/assets/mock.mjs'],
      ['PATCH','/api/v2/session-order'],
      ['GET','/unmatched'],
    ]) page.emit('request', {method: () => method, url: () => origin + path})
  }})
})
async function visible() {}
const page = new EventEmitter()
page.waitForLoadState = async () => {}
await assert.rejects(boundaries(page, {}, 'recent'), assert.AssertionError)
assert.equal(page.listenerCount('request'), 0)
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-"],
            input=code + fixture,
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
        )
        row = json.loads(result.stderr.strip().removeprefix(edge.PREFIX))
        edge.check(row, "recent")
        self.assertEqual(
            [sample[3] for sample in row["counters"]], ["H073", "H080", "asset", "H114", "other"]
        )
        self.assertTrue(all(sample[:2] == [1, "press"] for sample in row["counters"]))
        self.assertNotIn("example", result.stderr)

    def test_cannot_drop_unknown_or_repeated_phase(self):
        phases = timing.STEPS["late"]
        ok = "\n".join(phases)
        self.assertEqual(timing.counts("late", "timing", ok, 0), dict(exit=0, complete=2))
        for value in (phases[0], phases[1], "\n".join(reversed(phases)), ok + "\n" + phases[0]):
            with self.assertRaises(ValueError):
                timing.counts("late", "timing", value, 0)
        self.assertEqual(
            timing.counts("late", "timing", phases[0], 1), dict(exit=1, complete=1, otherFailure=True)
        )
        state = dict(response=0, fulfilled=1, failed=0, timeout=1)
        label = phases[0] + "\nlate switch timing "
        failed = timing.counts("late", "timing", label + json.dumps(state), 1)
        self.assertEqual(failed["counts"], state)
        self.assertEqual(failed["complete"], 1)
        with self.assertRaises(ValueError):
            timing.counts("late", "timing", label + json.dumps({**state, "unknown": 0}), 1)

    def test_rename_never_reconsumes_response_or_infers_progress(self):
        pins = read_pins(ROOT / "integration/batches/010.json")
        _, raw, measured = timing.script(pins, "target_browser", "rename")
        for op in (
            b"assert.",
            b".json()",
            b".click()",
            b".fill(",
            b"waitForResponse(",
            b"setDefaultTimeout(",
        ):
            self.assertEqual(raw.count(op), measured.count(op))
        if shutil.which("node"):
            subprocess.run(
                ["node", "--input-type=module", "--check", "-"], input=measured, check=True, timeout=5
            )
        ok = dict(step=11, patch=200, read=200, error="none", atRename=0)
        fail = dict(step=10, patch=200, read=200, error="response-body", atRename=1)
        start = rename.PREFIX + json.dumps(ok) + "\n" + rename.STEPS[0] + "\n"
        stopped = "Connection panel check failed at rename (Error)\n"
        original = rename.result(rename.STEPS[0] + "\n" + stopped, 1, measured=False)
        self.assertEqual(original, dict(exit=1, complete=1, step="rename"))
        row = rename.result(start + stopped + rename.PREFIX + json.dumps(fail), 1)
        self.assertEqual(row["rename"], [ok, fail])
        self.assertEqual(row["complete"], 1)
        self.assertEqual(rename.result(start + start.replace("Python", "Rust"), 0)["complete"], 2)
        for bad in [dict(error="other"), dict(patch=409), dict(read=0), dict(read=True), dict(location=1)]:
            with self.assertRaises(ValueError):
                rename.result(start.replace(json.dumps(ok), json.dumps({**ok, **bad})), 1)
        with self.assertRaises(ValueError):
            rename.result(start + rename.STEPS[1], 0)

    def test_control_checks_require_each_completed_native_receipt(self):
        phases = timing.STEPS["chat_controls"]
        simple = "\n".join(phases)
        with self.assertRaisesRegex(ValueError, "control checks"):
            timing.counts("chat_controls", "hit", simple, 0)
        native = "PASS two Chromium devices, 4 synced revisions, no native writes\n"
        full = "\n".join(native + s for s in phases)
        self.assertEqual(timing.counts("chat_controls", "stable", full, 0)["complete"], 4)
        partial = native + phases[0] + "\n"
        self.assertEqual(timing.counts("chat_controls", "hit", partial, 1)["complete"], 1)
        with self.assertRaises(ValueError):
            timing.counts(
                "chat_controls", "hit", partial + "menu to plan and back to the same menu timing {}", 1
            )


if __name__ == "__main__":
    unittest.main()
