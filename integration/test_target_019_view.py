"""Offline checks for WebKit input identity, strict distances and attachment evidence."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

import target_019_view_results as audit
from scripts.build.common import digest


def rows(name):
    path = audit.BASE / "019" / ("view-" + name + ".jsonl")
    return [json.loads(line) for line in path.read_bytes().splitlines()]


class View(unittest.TestCase):
    def test_all_packages(self):
        for file, source in [
            ("attachments", audit.upload),
            ("tail", audit.tail),
            ("controls", audit.controls),
            ("pending", audit.pending),
        ]:
            data = rows(file)
            self.assertEqual(len({r["attempt"] for r in data}), 1)
            for row in data:
                number = row.get("candidate", "019")
                proof = audit.proof(number, row["group"])
                self.assertEqual(row["batch"], audit.PINS[number][1])
                self.assertEqual(row["run"], proof["run"])
                self.assertEqual(row["engine"], "webkit")
                self.assertEqual(row["tool" if file == "tail" else "runner"], digest(Path(source.__file__)))
                if file != "attachments":
                    self.assertEqual(row["web"], proof["frontendSha256"])

    def test_full_upload(self):
        data = rows("attachments")
        self.assertEqual([audit.identity(r) for r in data], audit.INPUTS)
        for row in data:
            self.assertTrue(row["basePassed"] and row["passed"])
            self.assertFalse(row["events"].get("pageerror"))
            self.assertEqual(len(row["console"]), row["events"]["console"])
            if row["case"] == "clients":
                continue
            self.assertEqual(
                row["checks"][-4:],
                ["W16-092.png", "FE6.3.pickers", "FE3.account.scope", "FE11.uploads.native"],
            )
            self.assertEqual(row["attachment"]["chosen"], 21)
            self.assertEqual(row["attachment"]["requested"], 21)
            self.assertEqual(row["attachment"]["selected"], [0, 1, 2, 0, 1, 0])
            self.assertEqual(row["landing"]["starts"], 1)
            self.assertEqual(audit.previous.wire(row["http"], row)["http"], row["http"])
            with self.assertRaises(ValueError):
                changed = deepcopy(row)
                changed["attachment"]["retry"] = 500
                audit.previous.wire(row["http"], changed)

    def test_console_neighbour_is_same_device_and_bounded(self):
        events = [[0, 1, "response", 1, 409], [5, 2, "console"], [10, 1, "console"], [101, 1, "console"]]
        self.assertEqual(audit.console(events), [[5, 2], [10, 1, 1, 409, 10], [101, 1]])

    def test_tail(self):
        data = rows("tail")
        self.assertEqual([(r["mode"], r["group"]) for r in data], audit.tail.ORDER)
        for row in data:
            self.assertEqual(row["exit"], 0)
            self.assertEqual(tuple(row["result"]), audit.DEVICES)
            stock = []
            for device, entry in row["result"].items():
                reading = entry["reading"]
                self.assertTrue(reading["followed"] and reading["ordered"] and not reading["jumped"])
                self.assertEqual(reading["gaps"] + reading["duplicates"], 0)
                if row["mode"] == "stock":
                    shared = dict(device=device, engine="webkit")
                    stock.extend(
                        [
                            dict(shared, switching=entry["switching"]),
                            dict(shared, reading=reading),
                            shared | entry["delivery"],
                        ]
                    )
                else:
                    report = dict(entry)
                    del report["reading"]
                    audit.sample(report, reading)
                    self.assertEqual(report["distance"], 0)
                    self.assertEqual({s[0] for s in report["samples"]}, {0})
            if stock:
                self.assertEqual(row["fixture"], audit.tail.DRIVER)
                self.assertEqual(audit.load_results.timeline(stock, "webkit"), row["result"])

    def test_four_is_not_less_than_four(self):
        report = dict(samples=[[0, 200, 80, 120]] * 40, distance=4)
        with self.assertRaises(ValueError):
            audit.sample(report, {"followed": True})
        audit.sample(report, {"followed": False})
        with self.assertRaises(ValueError):
            audit.sample(report | dict(samples=report["samples"][1:]), {"followed": False})
        with self.assertRaises(ValueError):
            audit.sample(report | dict(samples=[[0, 200, 85, 120]] * 40), {"followed": False})
        with self.assertRaises(ValueError):
            audit.tail.after(b"wrong driver")

    def test_pending_failure_and_later_control_are_separate(self):
        initial = rows("controls")
        probe = rows("pending")
        self.assertNotEqual(initial[0]["attempt"], probe[0]["attempt"])
        self.assertEqual([r["exit"] for r in initial], [1, 1, 1, 0, 1, 0])
        self.assertEqual([r["exit"] for r in probe], [1, 1, 1, 0, 1, 0])
        for row in initial + probe:
            self.assertEqual(row["tap"]["fail"], row["exit"] * row["tap"]["tests"])
            if row["suite"] == "workspace/reading":
                self.assertEqual(row["issues"], ["INT-059"])
                continue
            self.assertIn("INT-076", row["issues"])
            if row["suite"] != audit.pending.READY:
                continue
            first, folded, chooser, reading = row["tap"]["samples"]
            self.assertEqual(folded[1:], chooser[1:])
            self.assertEqual(folded[1] - first[1], first[4] - folded[4])
            self.assertEqual(folded[1] - reading[1], 18 if row["candidate"] == "018" else 0)
