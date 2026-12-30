"""Offline checks for D's diagnostic script and scrubbed, ordered receipts."""

from hashlib import sha256
import json
import unittest

import order_observation as obs


def visit():
    return dict(
        polls=3,
        workspace=2,
        store=1,
        elapsedMs=15,
        returned=True,
        timedOut=False,
        screen=dict(visible=True, views=1, distanceToTail=-0.25),
    )


def receipt(case="saved"):
    status = 409 if case == "failed" else 200
    return dict(
        outcome=case,
        visits=[visit(), visit()],
        h114Fetched=status,
        h114Delivered=status,
        browserH074Before=0,
        browserH074After=int(case == "saved"),
        uiComplete=True,
    )


def block(side, case, row, passed=True):
    start = f"{side} {case}\n".encode()
    marker = obs.PREFIX + json.dumps(row).encode() + b"\n"
    return start + marker + (b"PASS " + start if passed else b"")


def full():
    return b"".join(block(side, case, receipt(case)) for side, case in obs.CASES)


class Observation(unittest.TestCase):
    def test_identical_reviewed_sources_preserve_each_assertion_and_existing_coverage_calls(self):
        for batch, (_, _, pin_sha) in obs.BATCHES.items():
            path = obs.ROOT / f"integration/batches/{batch}.json"
            self.assertEqual(obs.digest(path), pin_sha)
            rev = obs.read_pins(path)[obs.BE]
            for name, digest in obs.HELPERS.items():
                self.assertEqual(
                    sha256(obs.git(obs.ROOT, "show", f"{rev}:scripts/{name}")).hexdigest(), digest
                )
            original = obs.git(obs.ROOT, "show", f"{rev}:scripts/{obs.SCRIPT}")
            script = obs.instrument(original)
            with self.assertRaisesRegex(ValueError, "Review changed"):
                obs.instrument(original + b"\n")

            def fixed(source):
                return [
                    line.strip()
                    for line in source.splitlines()
                    if line.strip().startswith(
                        (
                            b"assert.",
                            b"console.log(",
                            b"if (marks.length)",
                            b"await cdp.",
                            b"const deadline =",
                            b"if (failed)",
                        )
                    )
                ]

            self.assertEqual(fixed(script), fixed(original))
            self.assertEqual(script.count(b"Profiler.takePreciseCoverage"), 2)
            self.assertEqual(script.count(b"Date.now() + 5000"), 1)
            self.assertEqual(script.count(b"console.error('INT order_seen "), 1)
            self.assertIn(b"if (asset.url !== workspaceUrl) continue", script)
            self.assertIn(obs.WORKSPACE.encode(), script)
            self.assertIn(b".filter((script) => script.url === coordinatorUrl)", script)
            start, stop = script.index(b"const deadline"), script.index(b"sample.screen =")
            self.assertIn(b"throw error", script[start:stop])
            self.assertIn(b"assert.ok(Date.now() < deadline", script[start:stop])
            self.assertEqual(script[start:stop].count(b"await "), 2)

    def test_complete_chronological_both_sides_and_competing_edit_excluded(self):
        cases = obs.parse(full(), 0)
        self.assertEqual([(r["side"], r["case"]) for r in cases], list(obs.CASES))
        self.assertTrue(all(r["nativePassed"] for r in cases))
        self.assertEqual([r["browser"]["browserH074After"] for r in cases], [1, 1, 0, 0, 0, 0, 0, 0])
        for row in cases[-2:]:
            self.assertEqual(row["browser"]["h114Delivered"], 409)
            self.assertEqual(row["browser"]["browserH074Before"], 0)

    def test_second_visit_timeout_after_six_passes_before_409_delivery(self):
        prefix = full().split(b"Python failed\n")[0]
        row = dict(receipt("failed"), uiComplete=False, h114Delivered=None, browserH074After=None)
        row["visits"][1].update(
            store=0,
            workspace=1,
            polls=73,
            timedOut=True,
            returned=False,
            elapsedMs=5001,
            screen=dict(visible=False, views=1, distanceToTail=47.5),
        )
        raw = prefix + block("Python", "failed", row, False) + b"unexpected private failure detail\n"
        cases = obs.parse(raw, 1)
        self.assertEqual(len(cases), 7)
        self.assertEqual(sum(r["nativePassed"] for r in cases), 6)
        self.assertEqual(cases[-1]["browser"], row)
        self.assertNotIn("private", json.dumps(cases))
        self.assertIsNone(cases[-1]["browser"]["browserH074After"])
        with self.assertRaises(ValueError):
            obs.parse(raw, 0)

    def test_missing_browser_or_native_confirmation_is_never_success(self):
        self.assertEqual(obs.parse(b"", 1), [])
        self.assertIsNone(obs.parse(b"Python saved\n", 1)[0]["browser"])
        raw = block("Python", "saved", receipt(), False)
        self.assertFalse(obs.parse(raw, 1)[0]["nativePassed"])
        for invalid in (
            raw + b"PASS Rust saved\n",
            raw + b"Rust saved\n",
            b"Python saved\nPASS Python saved\n",
            raw + raw.split(b"\n", 1)[1],
            full() + full(),
            full().replace(b"Rust failed", b"Rust saved"),
            full().replace(b'"outcome": "saved"', b'"outcome":"saved","outcome": "saved"'),
        ):
            with self.assertRaises(ValueError):
                obs.parse(invalid, 1)
        with self.assertRaises(ValueError):
            obs.parse(full().rsplit(b"PASS Rust failed", 1)[0], 0)
        # Even an error in the final cross-case checks must keep the nonzero attempt.
        self.assertEqual(len(obs.parse(full(), 1)), 8)

    def test_failing_browser_may_have_unexpected_patch_without_a_false_pass(self):
        row = dict(receipt(), uiComplete=False, browserH074Before=1, browserH074After=2)
        rejected = obs.parse(block("Python", "saved", row, False), 1)
        self.assertEqual(rejected[0]["browser"]["browserH074After"], 2)
        with self.assertRaises(ValueError):
            obs.parse(block("Python", "saved", row), 1)

    def test_no_layer_or_geometry_substitution(self):
        row = receipt()
        row["visits"][0].update(screen=None, workspace=0)
        row["visits"][1]["screen"].update(views=2, distanceToTail=None)
        self.assertEqual(obs.parse(block("Python", "saved", row), 1)[0]["browser"], row)
        for changed in (
            dict(store=0),
            dict(timedOut=True),
            dict(returned=False),
            dict(workspace=True),
            dict(polls=0),
            dict(elapsedMs=-1),
            dict(detail="private"),
            dict(screen=dict(visible=True, views=0, distanceToTail=0)),
            dict(screen=dict(visible=True, views=1, distanceToTail=float("nan"))),
            dict(screen=dict(visible="true", views=1, distanceToTail=0)),
        ):
            row = receipt()
            row["visits"][0].update(changed)
            with self.subTest(fields=changed.keys()), self.assertRaises(ValueError):
                obs.parse(block("Python", "saved", row), 1)

    def test_reject_inconsistent_delivery_malformed_and_private_fields(self):
        for changed in (
            dict(outcome="failed"),
            dict(backend="Python"),
            dict(h114Fetched=409),
            dict(h114Delivered=409),
            dict(browserH074Before=1),
            dict(browserH074After=0),
            dict(browserH074After=True),
            dict(visits=[visit()]),
            dict(visits=[visit()] * 3),
            dict(uiComplete=1),
            dict(h114Delivered=None, uiComplete=False),
        ):
            with self.subTest(fields=changed.keys()), self.assertRaises(ValueError):
                obs.parse(block("Python", "saved", dict(receipt(), **changed), False), 1)
        raw = full().replace(b'"h114Delivered": 409', b'"h114Delivered": 200')
        with self.assertRaises(ValueError):
            obs.parse(raw, 0)


if __name__ == "__main__":
    unittest.main()
