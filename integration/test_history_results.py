"""Check same-batch browser history exports using published matrices and synthetic receipts."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import history_results as lab


def inputs(number):
    pins = lab.read_pins(lab.ROOT / "integration/batches" / f"{number}.json")
    matrix = json.loads((lab.ROOT / "docs/acceptance" / number / "matrix.json").read_bytes())
    return pins, dict(
        group="A",
        commit=pins[lab.FE],
        main=pins["main"],
        batch=matrix["batch"],
        run=matrix["groups"]["A"]["run"],
        sha256=matrix["groups"]["A"]["frontendSha256"],
        web=matrix["sources"]["frontend"]["tree"],
        python=matrix["sources"]["backend"]["tree"],
    )


def sample(binding):
    source = dict(
        group="A",
        checkout=binding["commit"],
        matrixSha256=lab.LEDGER,
        tree=binding["web"],
        backend=binding["main"],
        backendTree=binding["python"],
    )
    records, runs = {}, {}
    for i, lane in enumerate(lab.LANES, 1):
        failed = int(lane == "first")
        records[lane] = dict(
            number=i,
            engine="chromium",
            lane=lane,
            part="1-1" if lane == "units" else 1,
            files=1,
            seconds=1,
            status=failed,
            receipt=str(i) * 64,
        )
        runs[lane] = dict(
            suite="history",
            filtered=True,
            engine="chromium",
            sha256=records[lane]["receipt"],
            exitCode=failed,
            seconds=1,
            state="failed" if failed else "complete",
            eligible=not failed,
            observedLines={"chromium": 1},
            inputSha256="a" * 64,
            titlesSha256="b" * 64,
            totals={"tests": 1, "pass": 1 - failed, "fail": failed, "skipped": 0, "cancelled": 0, "todo": 0},
            exceptions=[dict(no=1, outputLine=2, status="fail")] if failed else [],
        )
    runs["repeat"]["replayOf"] = "first"
    data = {scope: [dict(id="W11-044", level="未测")] for scope in lab.SCOPES}
    data["chromium"][0].update(
        level="直接",
        direct=["case"],
        hits={"case": [["repeat", "test:1"], ["units", "test:1"]]},
        ineligibleHits={"case": [["first", "test:1"]]},
    )
    report = dict(
        selected=True,
        source=source,
        runs=runs,
        summary={scope: {rows[0]["level"]: 1} for scope, rows in data.items()},
        sha256={scope: "c" * 64 for scope in data},
    )
    return records, {"repeat": "first", "units": "first"}, report, data


class HistoryResults(unittest.TestCase):
    def test_only_current_interaction_ids_cross_batches(self):
        old, old_binding = inputs("001")
        new, binding = inputs("007")
        expected, origin = lab.active_interactions("001", old, old_binding)
        self.assertIsNone(origin)
        self.assertEqual(len(expected), 7152)
        index = lab.ROOT / "docs/comparison/001"
        with patch.object(lab, "definitions", wraps=lab.definitions) as definitions:
            ids, mapping = lab.active_interactions("007", new, binding)
            definitions.assert_called_once_with(index, include_units=False)
        self.assertEqual(ids, expected)
        self.assertEqual(mapping["number"], "001")
        self.assertEqual(mapping["batch"], old_binding["batch"])
        self.assertEqual(mapping["fields"], ["W", "替换终点"])
        self.assertEqual(mapping["sha256"], lab.digest(index / "interactions.tsv"))
        self.assertEqual(mapping["inventory"]["commit"], new["main"])

    def test_reject_foreign_pin_group_or_build(self):
        old, old_binding = inputs("001")
        pins, binding = inputs("007")
        for number, source, candidate in (
            ("007", old, old_binding),
            ("001", pins, binding),
            ("007", pins, old_binding),
            ("006", pins, binding),
        ):
            with self.assertRaises(ValueError):
                lab.active_interactions(number, source, candidate)
        for key in binding:
            with self.subTest(key=key), self.assertRaises(ValueError):
                lab.active_interactions("007", pins, binding | {key: "other"})

    def test_export_keeps_red_first_and_separate_replays(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            for number in ("001", "007"):
                pins, binding = inputs(number)
                _, mapping = lab.active_interactions(number, pins, binding)
                out = Path(tmp) / number
                lab.publish(out, binding, *sample(binding), False, "units", {"W11-044"}, mapping=mapping)
                report = json.loads((out / "summary.json").read_bytes())
                self.assertEqual(report["binding"], binding)
                self.assertEqual("mapping" in report, number == "007")
                self.assertEqual(report.get("mapping"), mapping)
                self.assertEqual(report["counts"]["chromium"]["first"]["fail"], 1)
                self.assertEqual(report["counts"]["chromium"]["repeat"]["pass"], 1)
                rows = list(map(json.loads, (out / "attempts.jsonl").read_bytes().splitlines()))
                self.assertEqual([r["parent"] for r in rows], [None, 1, 1])
                self.assertEqual([r["eligible"] for r in rows], [False, True, True])
                text = (out / "interactions.tsv").read_text()
                self.assertIn("W11-044\tchromium\t直接\t2|3\t2|3\t1\t", text)
                self.assertEqual(len(text.splitlines()), len(lab.SCOPES) + 1)

    def test_missing_engine_or_mispaired_run_aborts_before_export(self):
        _, binding = inputs("007")
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "result"
            for fault in ("scope", "run", "parent", "retired"):
                records, parents, report, data = sample(binding)
                if fault == "scope":
                    del data["node"]
                elif fault == "run":
                    del report["runs"]["units"]
                elif fault == "parent":
                    report["runs"]["repeat"]["replayOf"] = "units"
                else:
                    data["webkit"][0]["id"] = "other"
                with self.subTest(fault=fault), self.assertRaises(ValueError):
                    lab.publish(out, binding, records, parents, report, data, False, "units", {"W11-044"})
                self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
