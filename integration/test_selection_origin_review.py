"""Offline reconstruction of sanitized traces and negative checks for report-loss attribution."""

import copy
from hashlib import sha256
import json
import unittest

import selection_origin_review as review


def records():
    return json.loads((review.PUBLIC / "023/selection-origin-review.json").read_bytes())


class Origin(unittest.TestCase):
    def test_exact_record_identity(self):
        data = records()
        for archive in review.ARCHIVES:
            runs, rows = review.source(archive)
            if archive == "018/paired":
                subset = data["INT-068"]
            elif archive == "022/paired":
                subset = {
                    "web-ab": data["INT-092"]["first"],
                    "web-d": data["INT-093"]["first"],
                    "serial-bd": data["INT-092"]["serial"],
                }
            else:
                continue
            for key, item in subset.items():
                self.assertEqual(item["attempt"], runs[key]["attempt"])
                if "records" not in item:
                    continue
                [row] = [r for r in rows if r["attempt"] == item["attempt"] and not r["nodeOutput"]]
                events = review.initial(row["group"], item["records"])
                self.assertEqual(len(events), row["events"])
                self.assertEqual(
                    sha256(json.dumps(events, separators=(",", ":")).encode()).hexdigest(), row["trace"]
                )
                self.assertEqual(row["trace"], item["trace"])
                self.assertEqual(row["clues"], item["clues"])

    def test_018_closed_is_not_a_socket_event(self):
        events = records()["INT-068"]["first-CD"]["records"]
        self.assertEqual([e[2] for e in events if e[2] == "close"], [])
        self.assertEqual(
            [e[0] for e in events if e[2] == "response" and e[3] in (4, 5, 10, 24, 27, 29)],
            [1263, 1271, 1446, 1655, 1671, 1695],
        )
        for extra in (
            [1825, 1, "close", 19],
            [1826, 1, "failed", 35],
            [1826, 1, "response", 37, 200],
            [1826, 2, "request", 38, "H020"],
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                review.initial("C", events + [extra])

    def test_fields_and_api_labels_are_bounded(self):
        original = records()["INT-068"]["first-CD"]["records"]
        for change in (["request", 37, "extra"], ["request", 37, "H080", "text"], ["request", 37, "H073"]):
            events = copy.deepcopy(original)
            events[-1][2:] = change
            with self.assertRaises(ValueError):
                review.initial("C", events)

    def test_no_replacing_failed_starts_with_later_successes(self):
        events = records()["INT-093"]["first"]["records"]
        for bad in (events[11:], events + [[1600, 1, "request", 5, "H020"]], []):
            with self.assertRaises(ValueError):
                review.initial("D", bad)
        with self.assertRaises(ValueError):
            review.initial("B", events)

    def test_control_modes_do_not_replace_the_first_failures(self):
        data = records()
        for issue, group in (("INT-092", "B"), ("INT-093", "D")):
            first = data[issue]["first"]
            self.assertFalse(first["nodeOutput"])
            attempts = {first["attempt"], data[issue]["serial"]["attempt"]}
            for version in ("022", "023"):
                runs, rows = review.source(version + "/waits")
                for mode, item in data[issue]["waits" + version].items():
                    key = mode if version == "022" else group + "-" + mode
                    self.assertEqual(runs[key]["attempt"], item["attempt"])
                    self.assertNotIn(item["attempt"], attempts)
                    attempts.add(item["attempt"])
                    [row] = [
                        r
                        for r in rows
                        if r["attempt"] == item["attempt"]
                        and r["group"] == group
                        and r["case"] == review.CASES[group]
                    ]
                    for field in ("state", "trace", "nodeOutput", "nodeExit", "events", "clues", "line"):
                        self.assertEqual(item.get(field), row.get(field))
                    self.assertEqual(item["nodeExit"], int(mode != "normal"))
                    if mode == "after":
                        self.assertEqual(item["line"], 49 if group == "B" else 122)
                        self.assertNotIn("line", first)
