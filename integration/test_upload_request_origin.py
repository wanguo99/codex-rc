"""Validate the reviewed 018 traces and rejected cross-request substitutions offline."""

from copy import deepcopy
from hashlib import sha256
import unittest

from order_023_seen_results import read
import upload_request_origin_results as audit


def evidence(group="C", label="race-replay", case="afterFirst"):
    (record,) = (b for b in read(audit.OUTPUT)["diagnostics"] if b["group"] == group and b["label"] == label)
    (row,) = (r for r in record["rows"] if r["case"] == case)
    row["transport"] = dict(
        controls=row["controls"],
        sentSizes=[0] * row["sequence"].count("post"),
        held=row["held"],
        released=row["released"],
        queuedReads=row["queued"],
    )
    return row


class UploadReadOriginTests(unittest.TestCase):
    def test_generated_driver_pins(self):
        for record in read(audit.OUTPUT)["diagnostics"]:
            label, group = record["label"], record["group"]
            if label == "flush":
                files = audit.flush.fixtures()
            else:
                module = audit.race if label.startswith("race-") else audit.observer
                files = module.fixtures(group, label.endswith("strict"))
            self.assertEqual({k: sha256(v).hexdigest() for k, v in files.items()}, record["fixtures"])

    def test_strict_and_legacy_are_distinct(self):
        for group in "CD":
            for case in audit.observer.CASES:
                for label in audit.CURRENT:
                    page = evidence(group, label, case)
                    expected = "command" if label == "race-replay" else "directory"
                    self.assertEqual(audit.verify_trace(page, group), expected)
                    self.assertEqual(page["heldRole"], expected)
                    self.assertEqual(page["basePassed"], label != "race-replay")
                    if page["basePassed"]:
                        self.assertTrue(page["storage"]["verified"])
                        self.assertEqual(page["statuses"], [201, 409] if case == "afterFirst" else [201])
                    else:
                        self.assertFalse(page["storage"]["verified"])
                        self.assertEqual(page["statuses"], [])

    def test_unknown_or_wrong_bundle_cannot_name_a_caller(self):
        page = evidence()
        with self.assertRaises(ValueError):
            audit.verify_trace(page, "D")
        control = next(r for r in page["requests"] if "held" in r)
        control["frame"] = audit.FRAMES["C"]["command", "H067"]
        with self.assertRaises(ValueError):
            audit.verify_trace(page, "C")
        with self.assertRaises(ValueError):
            audit.observer.role("C", 10400)
        self.assertEqual(audit.observer.role("C", 0), "unknown")

    def test_duplicate_record_or_late_operation_not_accepted(self):
        page = evidence()
        bad = deepcopy(page)
        bad["requests"].append(deepcopy(bad["requests"][-1]))
        with self.assertRaises(ValueError):
            audit.verify_trace(bad, "C")
        op = next(r for r in page["requests"] if r["kind"] == "H067")
        op.update(kind="other", frame=0, role="unknown")
        with self.assertRaisesRegex(ValueError, "preceding real refresh"):
            audit.verify_trace(page, "C")

    def test_queued_directory_not_an_observed_delivery(self):
        for group in "CD":
            page = evidence(group)
            (directory,) = (r for r in page["requests"] if r["role"] == "directory" and r["sent"] == 1)
            self.assertTrue(page["noticed"])
            self.assertEqual(page["toggle"], "disabled")
            self.assertEqual(directory["status"], 200)
            self.assertIn("queued", directory)
            self.assertNotIn("delivered", directory)
            directory["delivered"] = 100
            with self.assertRaises(ValueError):
                audit.verify_trace(page, group)

    def test_visible_before_release_detects_early_second_submission(self):
        for group in "CD":
            page = evidence(group, case="visibleAfterFirst")
            self.assertEqual(page["failure"], "INT.destination.before")
            self.assertEqual(page["released"], 0)
            self.assertEqual([r.get("status") for r in page["requests"] if r["kind"] == "H101"], [201, 409])
            self.assertFalse(page["storage"]["verified"])

    def test_after_cleanup_not_before(self):
        partial = evidence(label="race-strict")
        self.assertEqual(partial["state"], "extra-check-failed")
        self.assertNotIn("completed", partial["witness"])
        released = evidence(label="flush")
        self.assertEqual(audit.verify_trace(released, "C"), "directory")
        self.assertTrue(released["flush"]["completed"])
        released["flush"]["start"] = released["witness"]["control"]
        with self.assertRaisesRegex(ValueError, "Wrong released command"):
            audit.verify_trace(released, "C")

    def test_never_promote_interrupted_attempt(self):
        records = read(audit.OUTPUT)["pilot"]
        self.assertEqual([item["group"] for item in records], list("CD"))
        for item in records:
            self.assertEqual((item["first"], item["second"]), ("interrupted", "not-run"))
            self.assertEqual(item["logSha256"], audit.PILOT_LOGS[item["group"]])


if __name__ == "__main__":
    unittest.main()
