"""Check the frozen W18-490 split and the separate same-key dismissal observations."""

from copy import deepcopy
from itertools import product
import json
import unittest

import dismissal_observation as lab


def records(name, case):
    path = lab.PUBLIC / (name + ".jsonl")
    return [row for line in path.read_text().splitlines() if (row := json.loads(line))["case"] == case]


def evidence():
    return json.loads((lab.PUBLIC / "dismissal.json").read_bytes())


class Dismissal(unittest.TestCase):
    def test_keep_first_runs_and_separate_coalesced(self):
        for files, case, failed, last in (
            (("extended", "extended-touch", "extended-other"), lab.CASE, "A", "FE7-dismissal-return"),
            (("core", "mobile", "other"), "coalesced", "AC", "FE7-coalesced-index"),
        ):
            rows = [r for name in files for r in records(name, case)]
            self.assertCountEqual(
                [(r["group"], r["engine"], r["view"]) for r in rows],
                product("ABCD", ("chromium", "webkit", "firefox"), ("desktop", "touch")),
            )
            for r in rows:
                self.assertEqual(r["batch"], lab.BATCH)
                self.assertTrue(r["assets"])
                self.assertEqual(r["passed"], r["group"] not in failed)
                if not r["passed"]:
                    self.assertEqual((r["failure"], r["checks"][-1]), ("W18-490", last))
                if case == lab.CASE:
                    self.assertEqual(r["checks"], lab.DONE if r["passed"] else lab.START)
        details = records("goal-clauses", lab.CASE)
        self.assertCountEqual([r["group"] for r in details], "ABCD")
        for r in details:
            self.assertEqual((r["engine"], r["view"]), ("chromium", "desktop"))
            if r["group"] == "A":
                self.assertEqual(r["failure"], "INT.detail.pending-dismissal.rows")
            else:
                self.assertTrue(r["passed"])

    def test_no_unreviewed_source_or_extra_fields(self):
        with self.assertRaises(ValueError):
            lab.observe(b"unreviewed")
        row = evidence()["results"][0]["observed"]
        for path, value in (
            (("reason",), "private"),
            (("same",), True),
            (("requests",), [False, 2]),
            (("requests",), [0, 3]),
            (("peers", 0, "latest"), True),
            (("peers", 0, "restoredReplies"), 1),
            (("peers", 0, "enabled"), True),
            (("peers", 0, "dom", "prompt"), "private"),
            (("peers", 1, "last", "stableKey"), 1),
            (("peers", 1, "read", "text"), "private"),
            (("peers", 1, "read", "pending"), -2),
            (("peers", 1, "read", "pending"), 0),
            (("peers", 1, "valid"), False),
        ):
            test = deepcopy(row)
            entry = test
            for key in path[:-1]:
                entry = entry[key]
            entry[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                lab.validate(test)
        other = evidence()["results"][1]["observed"]
        other["peers"][1]["read"]["freshVersion"] = False
        with self.assertRaises(ValueError):
            lab.validate(other)

    def test_batch_and_frozen_script_measurement(self):
        data = evidence()
        pins = lab.read_pins(lab.ROOT / "integration/batches/001.json")
        ledger = json.loads((lab.PUBLIC / "matrix.json").read_bytes())
        self.assertEqual(data["fe"], pins[lab.FE])
        self.assertEqual(data["rust"], pins[lab.BE])
        self.assertEqual(data["main"], pins["main"])
        self.assertEqual(data["batch"], ledger["batch"])
        self.assertEqual(data["scripts"], lab.PINS)
        self.assertEqual(data["measured"], "6ae097ab935f368fb040b60b341046458a8cbc648289888da38c2fba406e89dc")
        self.assertEqual((data["case"], data["view"], data["engine"]), (lab.CASE, "desktop", "chromium"))
        self.assertEqual(data["playwright"], "1.65.0")
        self.assertEqual([r["group"] for r in data["results"]], ["A", "C"])
        for g in "AC":
            proof = ledger["groups"][g]
            self.assertEqual(
                data["programs"][g],
                {k: proof[k] for k in ("run", "binarySha256", "frontendFiles", "frontendSha256")},
            )
        self.assertEqual(data["programs"]["A"]["frontendSha256"], data["programs"]["C"]["frontendSha256"])
        for row in data["results"]:
            (first,) = [x for x in records("extended", lab.CASE) if x["group"] == row["group"]]
            self.assertEqual(row["backend"], lab.MODE[row["group"]])
            self.assertEqual(first["run"], data["programs"][row["group"]]["run"])
            for key in ("browser", "assets", "checks", "passed", "exit", "failure"):
                self.assertEqual(row.get(key), first.get(key))
            for stream in ("stdout", "stderr"):
                self.assertRegex(row[stream], r"^[a-f0-9]{64}$")

    def test_two_roles_one_missing_read_and_no_unexpected_writes(self):
        a, c = evidence()["results"]
        self.assertFalse(a["passed"])
        self.assertTrue(c["passed"])
        expected = dict(
            validScope=True,
            attached=True,
            uncertain=False,
            attention=True,
            pending=1,
            asyncQuestion=True,
            stableKey=True,
            stableId=True,
            freshVersion=True,
            restored=True,
            revised=False,
        )
        for row in (a, c):
            counter = lab.validate(row["observed"])
            self.assertTrue(counter["clean"])
            self.assertEqual((counter["ids"], counter["requests"]), (2, [0, 2]))
            self.assertEqual(counter["same"], row["passed"])
            self.assertEqual(counter["reason"], "none" if row["passed"] else "until")
            for n, peer in enumerate(counter["peers"]):
                self.assertEqual(peer["indexes"], 1 if row["passed"] else 3)
                self.assertEqual(peer["details"], 1 if row["passed"] else [0, 5][n])
                for flag in ("latest", "valid", "visible", "enabled"):
                    self.assertEqual(peer[flag], row["passed"] or n == 1)
                if peer["latest"]:
                    self.assertEqual(peer["read"], expected)
                self.assertEqual("dom" in peer, not row["passed"])
        passive, actor = a["observed"]["peers"]
        self.assertEqual(passive["last"]["pending"], 0)
        self.assertFalse(passive["last"]["attention"])
        self.assertTrue(passive["last"]["validScope"])
        self.assertEqual(actor["last"], expected)
        for rec, num in ((passive, 0), (actor, 1)):
            self.assertEqual(rec["restoredReplies"], rec["details"])
            self.assertEqual(rec["dom"]["prompt"], bool(num))
            for key in ("docks", "buttons", "enabled"):
                self.assertEqual(rec["dom"][key], num)


if __name__ == "__main__":
    unittest.main()
