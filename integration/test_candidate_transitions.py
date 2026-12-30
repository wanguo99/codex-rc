"""Cross-check candidate receipts without running a service or modifying previous evidence."""

from collections import Counter
import json
import unittest

from candidate_controls import bound
from candidate_transport import PUBLIC, candidate, results
from transition_sources import sources_010 as sources


def read(path):
    return json.loads((PUBLIC.parent / (path + ".json")).read_bytes())


class CandidateTransitions(unittest.TestCase):
    def test_source_and_schema(self):
        pins, book = candidate("007")
        self.assertEqual(book["batch"], sources()["batch"])
        self.assertEqual(sources()["number"], "010")
        with self.assertRaises(ValueError):
            candidate("010")
        for group, proof in book["groups"].items():
            for name, size in (("delivery-switch", 36), ("answer-uncertain", 6), ("upload-switch", 6)):
                suffix = "" if group == "A" and name != "upload-switch" else "-" + group
                path = ("transitions/" if suffix else "") + name + suffix
                row = read(path)
                self.assertEqual(
                    (row["group"], row["batch"], row["pins"], row["run"], row["web"]),
                    (group, book["batch"], pins, proof["run"], proof["frontendSha256"]),
                )
                rows = row["profiles"]
                self.assertEqual(len(rows), size)
                self.assertEqual(len({(x["engine"], x["case"], x["view"]) for x in rows}), size)
                if name == "upload-switch":
                    retry = read(path + "-repeat")
                    self.assertEqual(retry["run"], proof["run"])
                    for failures in [[x for x in rows if not x["passed"]], retry["profiles"]]:
                        self.assertCountEqual(
                            [(x["engine"], x["view"]) for x in failures],
                            [("webkit", "desktop"), ("webkit", "touch")],
                        )
                        self.assertTrue(
                            all(
                                not x["passed"] and x["checks"] == ["INT.uploadSwitch.original"]
                                for x in failures
                            )
                        )
                else:
                    self.assertTrue(all(x["passed"] for x in rows))
                if name == "delivery-switch":
                    calls = [x["native"] if group == "A" else x["native"][0] for x in rows]
                    self.assertTrue(all(x["checks"] == 4 and not x["second"] for x in calls))
                    self.assertEqual(
                        Counter(k for x in calls for k in x["first"]),
                        {"turn/start": 30, "turn/steer": 6, "turn/interrupt": 6},
                    )

    def test_gate(self):
        for file, size in [("upload-switch", 6), ("upload-switch-repeat", 1)]:
            rows = read(file)["profiles"]
            self.assertEqual(len(rows), size)
            self.assertEqual(
                [(r["engine"], r["view"], r["failure"]) for r in rows if not r["passed"]],
                [("webkit", "touch", "FE3.account.scope")],
            )

    def test_original_and_diagnostic(self):
        check = bound(results.validate, sources=sources)
        data = read("upload-transport")
        repeat = read("upload-transport-repeat")
        self.assertEqual(data["observed"], repeat["observed"])
        for receipt in (data, repeat):
            check(receipt)
            self.assertEqual(
                {k for k, v in receipt["relay"].items() if not v["passed"]},
                {"A-webkit-touch", "C-webkit-touch"},
            )

    def test_mutations(self):
        check = bound(results.validate, sources=sources)
        for path, value in [
            (("source", "number"), "007"),
            (("relay", "C-webkit-touch", "storage", "exact"), False),
            (("observed", "D-webkit-desktop", "transport", "status"), 201),
            (("relay", "B-webkit-touch", "storage", "secondFiles"), 1),
        ]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                data = read("upload-transport")
                dest = data
                for key in path[:-1]:
                    dest = dest[key]
                dest[path[-1]] = value
                check(data)
