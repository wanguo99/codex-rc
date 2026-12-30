"""Independent service tests must retain negative cases, both routes and the observed exit status."""

import json
import unittest

from models_lab import BASE08, BE, FE, MODEL_WEB, REFRESH_MAIN, REVIEWED, reviewed_sources, validate
from reference_lab import CASES, parse


class ReferenceEvidence(unittest.TestCase):
    def test_model_inputs(self):
        sources = {BE: BASE08, FE: MODEL_WEB, "main": REFRESH_MAIN}
        reviewed_sources(sources)
        reviewed_sources({BE: REVIEWED})
        for branch in sources:
            with self.subTest(branch=branch), self.assertRaisesRegex(ValueError, "Review new fixtures"):
                reviewed_sources({**sources, branch: "f" * 40})

    def test_direct(self):
        data = {
            f"__main__.{group}.test_{name}": "ok" for group, names in CASES.items() for name in names.split()
        }
        self.assertEqual(len(data), 17)

        def summary():
            return "Ran 17 tests in 0.1s\nDIRECT " + json.dumps(data, sort_keys=True) + "\n"

        cases, counts = parse(summary(), 0)
        self.assertEqual(counts, {"ok": 17})
        self.assertEqual(len({r["feature"] for r in cases.values()}), 14)
        failure = "__main__.DirectReads.test_F19_007_empty_name"
        data[failure] = "failure"
        cases, counts = parse(summary(), 1)
        self.assertEqual(counts, {"ok": 16, "failure": 1})
        self.assertEqual(cases[failure.removeprefix("__main__.")], dict(feature="F19-007", status="failure"))
        with self.assertRaises(ValueError):
            parse(summary(), 0)
        for bad in (
            summary() * 2,
            summary().replace("17 tests", "16 tests"),
            summary() + "ignored",
            summary().replace("failure", "skip"),
        ):
            with self.assertRaises(ValueError):
                parse(bad, 1)
        del data[failure]
        with self.assertRaises(ValueError):
            parse(summary(), 0)

    def test_model_routes(self):
        yes = dict(status=200, native=2, items=2, empty=0)
        no = dict(status=200, native=2, items=3, empty=1)
        cycle = dict(status=409, native=2)

        def make(kind, a, b):
            return dict(group="C", variant=kind, models=dict(H065=a, H097=b))

        for kind, row in (("normal", yes), ("cycle", cycle), ("empty", yes)):
            self.assertTrue(validate(make(kind, row, row), "C", kind))
        for a, b in ((yes, no), (no, no), (no, yes)):
            self.assertFalse(validate(make("empty", a, b), "C", "empty"))
        for wrong in (cycle, no, dict(yes, native=1), dict(yes, empty=False), dict(yes, debug="raw")):
            with self.assertRaises(ValueError):
                validate(make("normal", wrong, yes), "C", "normal")
        record = make("normal", yes, yes)
        with self.assertRaises(ValueError):
            validate(record, "D", "normal")
        with self.assertRaises(ValueError):
            validate(record, "C", "empty")
        del record["models"]["H097"]
        with self.assertRaises(ValueError):
            validate(record, "C", "normal")
