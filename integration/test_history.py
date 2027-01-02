"""Tests for historical browser selection, replay boundaries and redacted evidence."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from history_lab import plan, red_parts, selections
from history_results import digest, exception, pointers, read_selection, receipt


class History(unittest.TestCase):
    def test_replay_schedule_is_exactly_the_first_failures(self):
        with TemporaryDirectory() as root:
            lab = Path(root)
            file = lab / ".local/record-webkit-first/attempts.jsonl"
            file.parent.mkdir(parents=True)
            file.write_text(
                "".join(json.dumps(dict(engine="webkit", part=i, status=i % 2)) + "\n" for i in range(1, 5))
            )
            self.assertEqual(red_parts(lab, "webkit", range(4)), [1, 3])
            with self.assertRaises(ValueError):
                red_parts(lab, "webkit", range(5))

    def test_select_every_overlapping_path_once(self):
        names = ["a.test.mjs", "layout-a.test.mjs", "b.test.mjs", "system-update.test.mjs"]
        batches = selections(names)
        self.assertEqual(batches[0], ["system-update.test.mjs"])
        self.assertEqual(plan(batches, [2], "units"), [("2-1", names[:2]), ("2-2", [names[2]])])
        for bad in ([0], [1, 1], [3]):
            with self.assertRaises(ValueError):
                plan(batches, bad, "units")
        with self.assertRaises(ValueError):
            selections(names + ["../a.test.mjs"])

    def test_labels_cannot_upgrade_failed_hits(self):
        records = {"a": {"number": 3}, "b": {"number": 4}}
        runs = {
            "a": dict(eligible=True, engine="webkit", observedLines={"webkit": 1}),
            "b": dict(eligible=False, engine="webkit", observedLines={"webkit": 1}),
        }
        row = dict(ineligibleHits={"case": [["b", "test:6"]]}, level="间接")
        self.assertEqual(pointers(row, records, runs, "webkit"), ("仅失败或跳过", [], [], ["4"], []))
        valid = dict(row, hits={"case": [["a", "test:6"]]}, level="直接", direct=["case"])
        self.assertEqual(pointers(valid, records, runs, "webkit"), ("直接", ["3"], ["3"], ["4"], []))
        with self.assertRaises(ValueError):
            pointers(valid, records, runs, "chromium")
        runs["b"]["eligible"] = True
        with self.assertRaises(ValueError):
            pointers(row, records, runs, "webkit")

    def test_transport_alone_and_support(self):
        runs = {"a": dict(eligible=False, engine="firefox", observedLines={"firefox": 2})}
        row = dict(transportOnly={"H014": ["a"]}, level="触发")
        self.assertEqual(pointers(row, {"a": {"number": 7}}, runs, "firefox"), ("触发", [], [], [], ["7"]))
        with self.assertRaises(ValueError):
            pointers(dict(row, level="直接"), {"a": {"number": 7}}, runs, "firefox")

    def test_allowlist_exceptions(self):
        raw = dict(
            title="private",
            error="private",
            status="fail",
            outputLine="9",
            no="4",
            source="docs/web-feature-inventory/tests/entry.test.mjs:51:9",
            stop="/private/work/fixture.ts:13",
            registration="frontend/tests/../unsafe.js:4",
        )
        self.assertEqual(exception(raw), dict(status="fail", no=4, line=9, source=raw["source"]))

    def test_red_tap_requires_problems_but_exports_no_log(self):
        record = dict(
            number=4,
            engine="chromium",
            lane="repeat",
            part=2,
            files=9,
            seconds=1.0,
            receipt="f" * 64,
            status=1,
        )
        meta = dict(
            filtered=True,
            suite="history",
            sha256="f" * 64,
            engine="chromium",
            exitCode=1,
            seconds=1.0,
            state="failed",
            eligible=False,
            observedLines={"chromium": 42},
            inputSha256="b" * 64,
            titlesSha256="a" * 64,
            totals={"tests": 5, "pass": 4, "fail": 1, "cancelled": 0, "skipped": 0, "todo": 0},
            exceptions=[dict(no="1", status="fail", title="private", outputLine="2")],
            logs="private",
        )
        row = receipt(meta, record, 2)
        self.assertEqual(row["parent"], 2)
        self.assertNotIn("private", json.dumps(row))
        for override in (
            dict(exceptions=[]),
            dict(eligible=True),
            dict(engine="webkit"),
            dict(inputSha256=""),
        ):
            with self.assertRaises(ValueError):
                receipt(meta | override, record, 2)

    @patch("history_results.ENGINES", ("webkit",))
    @patch("history_results.entries", return_value=[["test.test.mjs"]])
    def test_same_selection_no_omitted_retest(self, _entries):
        with TemporaryDirectory() as folder:
            lab = Path(folder)
            local = lab / ".local"
            binding = dict(sha256="e" * 64)
            for n, lane in enumerate(("first", "repeat", "units"), 1):
                name = "fe-history-example" + str(n)
                dest = local / name
                dest.mkdir(parents=True)
                raw = dest / "run.json"
                status = int(n == 1)
                raw.write_text(
                    json.dumps(
                        dict(
                            suite="history",
                            assets=binding["sha256"],
                            exitCode=status,
                            seconds=3,
                            engine="webkit",
                            owner=None,
                            priority=False,
                            cases=True,
                            probes=True,
                            jobs=1,
                            match="test.test.mjs",
                            files=["test.test.mjs"],
                        )
                    )
                )
                rec = dict(
                    run=name,
                    part=1 if n < 3 else "1-1",
                    engine="webkit",
                    files=1,
                    receipt=digest(raw),
                    status=status,
                    seconds=3,
                )
                path = local / ("record-webkit-" + lane) / "attempts.jsonl"
                path.parent.mkdir()
                path.write_text(json.dumps(rec) + "\n")
            records, parents = read_selection(lab, binding, "units", False)
            self.assertEqual(len(records), 3)
            self.assertEqual(list(parents.values()), ["fe-history-example1"] * 2)
            with self.assertRaisesRegex(ValueError, "omitted"):
                read_selection(lab, binding, "repeat", False)
            path.write_text(json.dumps(rec | {"part": "2-1"}) + "\n")
            with self.assertRaisesRegex(ValueError, "selection"):
                read_selection(lab, binding, "units", False)
