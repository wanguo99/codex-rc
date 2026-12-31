"""INT-065. Rejected, pending and accepted operations require different direct proofs."""

import json
from pathlib import Path
import unittest

import supplement_018_reconcile as guard
import supplement_018_reconcile_denial as refusal
import supplement_018_reconcile_results as audit


def history(name, batch="016"):
    return [json.loads(line) for line in (audit.BASE.parent / batch / name).read_bytes().splitlines()]


class ReconcileTests(unittest.TestCase):
    def test_015_stale_error_is_not_a_pass(self):
        for name, count in (("reconcile.jsonl", 12), ("reconcile-detail.jsonl", 2)):
            cases = [r for r in history(name, "015") if r["case"] == "reconcile"]
            self.assertEqual(len(cases), count)
            for row in cases:
                self.assertEqual(row["failure"], "FE13.guard.restored")
                self.assertFalse(row["passed"])
                if count == 2:
                    self.assertIn("INT.guard.stale", row["checks"])
                report = {"backend": "python" if row["group"] == "B" else "rust"}
                self.assertFalse(guard.assess(row, report))

    def test_016_requires_all_split_assertions(self):
        old = history("reconcile-detail.jsonl")
        cases = [row for row in old if row["case"] == "reconcile"]
        self.assertEqual(len(cases), 2)
        for row in cases:
            backend = {"backend": "python" if row["group"] == "B" else "rust"}
            self.assertTrue(guard.assess(row, backend))
            self.assertFalse(guard.assess(row, {}))
            markers = row["checks"]
            for key in markers:
                self.assertFalse(guard.assess(dict(row, checks=[m for m in markers if m != key]), backend))
            stale = ["INT.guard.stale" if key == "INT.guard.cleared" else key for key in markers]
            self.assertFalse(guard.assess(dict(row, checks=stale), backend))

    def test_view_or_extra_write_cannot_pass(self):
        post = [1, 1, 42, "H096", 200, None]
        profile = dict(input="touch", viewport=dict(width=390, height=844))
        raw = dict(checks=[profile])
        row = dict(
            case="reconcile",
            errors={},
            view="touch",
            writes=[post],
            http={h: {"200": 4} for h in audit.READS},
        )
        stderr = guard.NATIVE.encode()
        audit.confirm(row, raw, stderr)
        self.assertEqual(
            row["native"], dict(turnStart=[1, 0], turnSteer=[0, 0], operation="unknown", reviewed=False)
        )
        self.assertTrue(row["verified"])
        observed = dict(row, errors={"console": 1})
        audit.confirm(observed, raw, stderr)
        self.assertFalse(observed["verified"])
        for change in (
            dict(view="desktop"),
            dict(errors={"crash": 1}),
            dict(http={"H068": {"200": 4}}),
            dict(writes=[]),
            dict(writes=[post, post]),
            dict(writes=[post, [2, 1, 43, "H069", 200, None]]),
            dict(writes=[[1, 1, 42, "H096", 200, 12]]),
        ):
            with self.assertRaises(ValueError):
                audit.confirm(row | change, raw, stderr)
        for err in (
            b"",
            stderr + b"\n" + stderr,
            stderr.replace(b"unknown", b"rejected"),
            b"INT guard 1 1 0 0 unknown",
        ):
            with self.assertRaises(ValueError):
                audit.confirm(row, raw, err)

    def test_retry_keeps_native_proof_and_distinct_modes(self):
        old = [r for r in history("adjacent.jsonl") if r["case"] in refusal.CASES]
        self.assertEqual(len(old), 24)
        for row in old:
            report = {"backend": "python" if row["group"] == "B" else "rust"}
            self.assertTrue(refusal.assess(row, report))
            other = refusal.CASES[1] if row["case"] == refusal.CASES[0] else refusal.CASES[0]
            self.assertFalse(refusal.assess(dict(row, case=other), report))
            self.assertFalse(refusal.assess(dict(row, checks=row["checks"][:-1]), report))
            self.assertFalse(refusal.assess(dict(row, checks=["FE6.retry.409", *row["checks"][1:]]), report))
            self.assertEqual(audit.native(row, b"")["turnStart"], [int(row["case"] == refusal.CASES[0])])
            with self.assertRaises(ValueError):
                audit.native(row, guard.NATIVE.encode())

    def test_no_native_claim_for_missing_or_unexecuted_rows(self):
        row = dict(case="reconcile", group="D", engine="webkit", view="desktop", state="not-run")
        audit.expand(Path("."), row, guard)
        self.assertNotIn("native", row)
        with self.assertRaises(ValueError):
            audit.expand(Path("."), dict(row, state="passed"), guard)

    def test_public_inputs_provenance_and_native_counts(self):
        published = json.loads((audit.BASE / "reconcile.json").read_bytes(), object_pairs_hook=audit.unique)
        matrix = json.loads(audit.MATRIX.read_bytes())
        self.assertEqual(published["pins"], guard.fixed())
        self.assertEqual(published["batch"], matrix["batch"])
        self.assertEqual(
            published["groups"],
            {g: {k: matrix["groups"][g][k] for k in audit.replay_evidence.PROOF} for g in "BD"},
        )
        self.assertEqual(len({r["attempt"] for r in published["attempts"]}), 4)
        self.assertTrue(published["attempts"][0]["verified"])
        self.assertFalse(published["attempts"][1]["verified"])
        initial_errors = [
            r for r in published["attempts"][1]["rows"] if r["case"] != "clients" and not r["verified"]
        ]
        self.assertEqual(
            [audit.rollup.identity(r) for r in initial_errors], [("B", refusal.CASES[0], "chromium", "touch")]
        )
        self.assertEqual(initial_errors[0]["errors"], {"console": 1})
        self.assertIn([809, 1, "console"], initial_errors[0]["beforeLogin"])
        for tool, run in zip(
            (guard, refusal, audit.console, audit.asset), published["attempts"], strict=True
        ):
            self.assertEqual(run["state"], "finished")
            self.assertEqual(run["batch"], published["batch"])
            self.assertEqual(run["registry"], audit.REGISTRY)
            self.assertEqual(run["count"], len(audit.inputs(tool)))
            self.assertEqual([audit.rollup.identity(row) for row in run["rows"]], audit.inputs(tool))
            self.assertEqual(run["tools"][Path(tool.__file__).name], audit.digest(Path(tool.__file__)))
            for row in run["rows"]:
                self.assertEqual(row["attempt"], run["attempt"])
                self.assertEqual((row["state"], row["nodeExit"], row["exit"]), ("passed", 0, 0))
                check = refusal.assess if tool in (audit.console, audit.asset) else tool.assess
                self.assertTrue(check(row, {"backend": "python" if row["group"] == "B" else "rust"}))
                for label in ("raw", "trace", "stderr"):
                    self.assertRegex(row[label], r"^[a-f0-9]{64}$")
                if row["case"] == "clients":
                    self.assertNotIn("native", row)
                    self.assertEqual(
                        [(r[3], r[4]) for r in row["writes"]], [("H092", n) for n in (200, 200, 409, 200)]
                    )
                    continue
                self.assertEqual(row["verified"], not row["errors"])
                expected = 2 if row["case"] == refusal.CASES[0] else 1
                self.assertEqual([r[3:] for r in row["writes"]], [["H096", 200, None]] * expected)
                self.assertEqual(row["http"]["H096"], {"200": expected})
                self.assertNotIn("H069", row["http"])
                err = guard.NATIVE.encode() if tool is guard else b""
                self.assertEqual(row["native"], audit.native(row, err))


if __name__ == "__main__":
    unittest.main()
