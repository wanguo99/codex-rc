"""Reject missing jobs, mixed provenance, invented successes and partial WSS transcripts."""

from hashlib import sha256
import json
import unittest

from batch import ROOT
from channel_results import CASES, paired_cases
import service_018 as service
from service_018_extended import catalog, indexed, SEPARATE
from service_results import summarize
from verify_matrix import checked

PUBLIC = ROOT / "docs/acceptance/018"


class Results(unittest.TestCase):
    def test_completion_order(self):
        self.assertEqual(list(indexed({"b": 1, "a": 2}, ["a", "b"])), ["a", "b"])
        for wrong in (["b"], ["a", "b", "c"], ["b", "a", "b"]):
            with self.assertRaises(ValueError):
                indexed({"b": 1, "a": 2}, wrong)

    def test_missing_side(self):
        with self.assertRaises(ValueError):
            paired_cases("live_shutdown", "PASS Rust two live devices, shared history, clean exit")

    def test_full_capture_and_channel_index(self):
        known = set(service.SUITES) | set(catalog()) | SEPARATE
        self.assertEqual(len(known), 237)
        pins, ids = service.reviewed(service.SUITES)
        for pair in "CD":
            row = checked(PUBLIC / f"service-full-{pair}.json")
            saved = checked(PUBLIC / f"service-{pair}.json")
            for key in ("batch", "pins", "binary", "web", "run", "pair", "inventory", "matrixSource"):
                self.assertEqual(row[key], saved[key])
            self.assertEqual(row["pins"], pins)
            report = row["results"]
            self.assertEqual(report["attempts"].keys(), known)
            self.assertEqual(row["channels"].keys(), CASES.keys())
            self.assertEqual(report["remainingFailures"], ["fleet_diagnostics"])
            self.assertEqual(len(report["initialFailures"]), 6 if pair == "C" else 9)
            for name, actual in row["channels"].items():
                self.assertEqual(
                    actual,
                    [
                        dict(
                            mode="initial",
                            log=report["attempts"][name][0]["log"],
                            exit=0,
                            cases=sorted(CASES[name].split()),
                        )
                    ],
                )
            facts = {k: [] for k in known if k not in report["remainingFailures"]}
            for op, by_side in report["http"].items():
                for side, results in by_side.items():
                    for kind, codes in results.items():
                        for status, suites in codes.items():
                            for suite in suites:
                                facts[suite].append([op, side, kind, int(status)])
            for suite, values in facts.items():
                record = report["attempts"][suite][-1]
                capture = dict(
                    format="rust-contract-v1",
                    script=f"test_rust_{suite}.py",
                    inventory=row["inventory"],
                    binarySha256=row["binary"],
                    observations=sorted(values),
                )
                raw = json.dumps(capture, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
                self.assertEqual(sha256(raw.encode()).hexdigest(), record["capture"])
                self.assertEqual(len(values), record["samples"])
            sessions = []
            for i in range(max(map(len, report["attempts"].values()))):
                batch = {}
                for name, entries in report["attempts"].items():
                    if i < len(entries):
                        entry = dict(entries[i])
                        self.assertEqual(entry.pop("mode"), "initial" if i == 0 else "repeat")
                        batch[name] = entry
                sessions.append(("initial" if i == 0 else "repeat", batch, facts))
            self.assertEqual(summarize(ids, known, sessions), report)
            self.assertEqual(summarize(ids, known, sessions[:1])["coverage"], row["firstCoverage"])
            self.assertEqual(set(row["firstCoverage"]["both"]), ids)

    def test_gesture_control(self):
        rows = list(map(json.loads, (PUBLIC / "gesture.jsonl").read_bytes().splitlines()))
        self.assertEqual([r["mode"] for r in rows], ["raw", "hit", "stable", "hit", "hit"])
        self.assertEqual([r["facts"]["exit"] for r in rows], [0, 0, 0, 1, 0])
        events = rows[3]["facts"]["counts"]
        self.assertEqual(
            [events[k] for k in ("start", "move", "end", "cancel", "swipe", "control")], [1, 6, 1, 0, 0, 1]
        )
