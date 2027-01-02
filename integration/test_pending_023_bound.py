"""A matching TAP title alone cannot establish which surface ran, or its current subscription."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pending_023_bound as lab
from test_pending_022 import tap


class BoundChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = json.loads((lab.DOC / "pending.json").read_bytes(), object_pairs_hook=lab.unique)
        cls.meta = {"controls": {k: sha256(v).hexdigest() for k, v in lab.probes().items()}}

    def process(self, name, **changes):
        row = deepcopy(next(r for r in self.old["rows"] if r["case"] == name))
        row["case"] = "404"
        for obs in row["observations"]:
            obs.pop("sameSequence")
            if name.startswith("question"):
                detail = obs["detail"]
                detail["command"] = detail.pop("prompt")
                detail["reason"] = detail.pop("firstChoice")
        lines = []
        phones = iter([False, True])
        for line in tap(row).splitlines():
            if line.startswith("# DETAIL "):
                marker = dict(
                    file=f"h091-{name}.mjs",
                    script=self.meta["controls"][name],
                    status=404,
                    mobile=next(phones),
                    frames=[["selected", 1], ["empty", 2], ["selected", 3]],
                )
                lines.append("# BOUND " + json.dumps(marker | changes))
            lines.append(line)
        return "\n".join(lines)

    def test_logs_cannot_be_exchanged_in_either_direction(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("approval-404", "question-404"):
                log = self.process(name)
                (folder / (name + ".log")).write_text(log)
                self.assertEqual(lab.parse(name, log, 0, self.meta)["state"], "passed")
            self.assertEqual(len(lab.reject_swaps(folder, self.meta)), 2)

    def test_script_digest_and_process_name_each_required(self):
        name = "approval-404"
        for change in (
            {"file": "h091-question-404.mjs"},
            {"script": self.meta["controls"]["question-404"]},
            {"mobile": False},
            {"status": 503},
            {"unknown": "x"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                lab.parse(name, self.process(name, **change), 0, self.meta)
        with self.assertRaises(ValueError):
            lab.parse(name, self.process(name).replace("# BOUND ", "# NONE ", 1), 0, self.meta)

    def test_switching_target_or_missing_message_is_not_clearing(self):
        for frame in (["other", 2], ["selected", 2], ["missing", 0], ["empty", 1], ["empty", 3]):
            log = self.process("question-404", frames=[["selected", 1], frame, ["selected", 3]])
            self.assertEqual(lab.parse("question-404", log, 0, self.meta)["state"], "difference")
        with self.assertRaises(ValueError):
            lab.check_frames([["selected", 1], ["empty", True], ["selected", 3]], 404)

    def test_attempt_is_additional_and_has_ten_verified_inputs(self):
        report = json.loads((lab.DOC / "pending-bound.json").read_bytes(), object_pairs_hook=lab.unique)
        self.assertNotEqual(report["attempt"], self.old["attempt"])
        self.assertEqual(report["first"]["archive"], lab.ARCHIVE)
        self.assertEqual(report["first"]["runner"], self.old["runner"])
        self.assertEqual(report["first"]["controls"], self.old["controls"])
        self.assertEqual(report["runner"], lab.digest(Path(lab.__file__)))
        for key in ("batch", "groups", "versions", "pins"):
            self.assertEqual(report[key], self.old[key])
        self.assertEqual(report["state"], "finished")
        self.assertEqual(
            report["rejectedSwaps"],
            [
                {"expected": "approval-404", "actual": "question-404"},
                {"expected": "question-404", "actual": "approval-404"},
            ],
        )
        for row, key in zip(report["rows"], lab.inputs(None), strict=True):
            self.assertEqual(tuple(row[k] for k in lab.first.FIELDS), key)
            self.assertEqual(row["script"], self.meta["controls"][row["case"]])
            self.assertEqual((row["state"], row["exit"], row["tap"]["pass"]), ("passed", 0, 2))
            self.assertEqual([item["mobile"] for item in row["observations"]], [False, True])
            for item in row["observations"]:
                self.assertIs(item["sameSequence"], True)
                self.assertIs(item["conforms"], True)
                self.assertIs(item["subscriptionMatch"], True)
                self.assertTrue(lab.check_frames(item["subscriptions"], item["status"]))
