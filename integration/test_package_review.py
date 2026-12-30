"""Offline package provenance checks. No packaging jobs, archive extraction or private inputs."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import package_review as review


def load(number, name):
    return json.loads((review.BOOK / number / (name + ".json")).read_bytes())


class PackageReviewTests(unittest.TestCase):
    def setUp(self):
        self.record = load("001", "original-package")
        self.matrix = load("007", "matrix")
        self.versions = load("007", "versions")

    def test_public_records_recompute_without_rebuilding(self):
        data = review.report()
        expected = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
        self.assertEqual(review.REVIEW.read_bytes(), expected)
        self.assertFalse(data["newBuild"])
        self.assertFalse(data["releaseApproved"])
        self.assertEqual(data["package"]["run"], self.record["run"])
        for batch in data["matrices"].values():
            self.assertEqual(batch["matches"]["serviceSha256"], ["A"])
            self.assertEqual(batch["matches"]["frontendSha256"], ["A", "C"])
            self.assertEqual(batch["matches"]["stagedFrontendSha256"], [])
            self.assertEqual(batch["matches"]["binarySha256"], [])
            for group in "CD":
                self.assertEqual(batch["groups"][group]["engineering"]["backendAuditExit"], 2)
        first = data["matrices"]["001"]["groups"]
        self.assertEqual(first["B"]["engineering"]["frontend"], "failed")
        self.assertEqual(first["B"]["engineering"]["backend"], "not-run")
        self.assertEqual(first["B"]["engineering"]["separateBackend"], "verified")
        failed = first["C"]["engineering"]
        self.assertEqual(failed["backend"], "failed")
        self.assertEqual(failed["backendExit"], 1)
        self.assertEqual(failed["backendAuditRun"], failed["separateRun"])
        self.assertEqual(failed["separateBackend"], "incomplete")

    def test_recheck_requires_identity_including_format_and_run(self):
        raw = (review.BOOK / "001/original-package.json").read_bytes()
        self.assertEqual(review.original(raw, raw), self.record)
        for changed in (raw.rstrip(), raw.replace(self.record["run"].encode(), b"new-run")):
            with self.assertRaisesRegex(ValueError, "identical"):
                review.original(raw, changed)
            with self.assertRaisesRegex(ValueError, "Wrong original"):
                review.original(changed, changed)
        with patch("sys.argv", ["package_review.py", "--emit"]), self.assertRaisesRegex(ValueError, "007"):
            review.main()

    def test_selected_clean_source_and_file_mode(self):
        inputs = review.files(review.MAIN)
        for change in (
            dict(profile=review.PROFILES["B"]),
            dict(dirty=True),
            dict(previousCommit=review.MAIN),
            dict(sources=self.record["sources"] | {"rust-backend": {}}),
            dict(receipts={}),
            dict(archiveMembers=review.MEMBERS[:-1]),
            dict(localSource={"files": 1}),
            dict(binarySha256=self.record["serviceSha256"]),
            dict(stagedFrontendSha256=self.record["frontendSha256"]),
            dict(retained=0),
        ):
            with self.subTest(change=change.keys()), self.assertRaises(ValueError):
                review.package(self.record | change, inputs)
        changed = inputs | {"devtool": [inputs["devtool"][0], False]}
        with self.assertRaisesRegex(ValueError, "snapshot"):
            review.package(self.record, changed)

    def test_cannot_convert_a_repository_copy_to_a_reviewed_notice(self):
        for change in (dict(requiresManualReview=False), dict(missingTexts=[]), dict(repositoryCopies={})):
            record = self.record | {"notices": self.record["notices"] | change}
            with self.assertRaises(ValueError):
                review.package(record, review.files(review.MAIN))

    def test_substitution_and_incorrect_locks(self):
        pins = {k: branch["commit"] for k, branch in self.matrix["branches"].items()}
        tool = self.versions["devtool"]
        with self.assertRaisesRegex(ValueError, "new main"):
            review.manifest(pins | {"main": review.PRIOR}, self.matrix, self.versions, tool)
        matrix = deepcopy(self.matrix)
        matrix["sources"]["rust-frontend"] = load("001", "matrix")["sources"]["rust-frontend"]
        with self.assertRaisesRegex(ValueError, "source tree"):
            review.manifest(pins, matrix, self.versions, tool)
        self.versions["locks"]["rust-backend/Cargo.lock"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "locks"):
            review.manifest(pins, self.matrix, self.versions, tool)

    def test_original_shared_resources_do_not_imply_shared_programs(self):
        for g, change in (
            ("C", dict(binarySha256=self.record["serviceSha256"])),
            ("C", dict(frontendSha256=self.record["stagedFrontendSha256"])),
            ("B", dict(frontendSha256=self.record["frontendSha256"])),
            ("D", dict(binarySha256=self.record["binarySha256"])),
            ("D", dict(frontendFiles=0)),
            ("A", dict(profile=review.PROFILES["B"])),
        ):
            groups = deepcopy(self.matrix["groups"])
            groups[g].update(change)
            with self.subTest(group=g, details=change.keys()), self.assertRaises(ValueError):
                review.match(self.record, groups)
        with self.assertRaisesRegex(ValueError, "complete"):
            review.match(self.record, {"A": self.matrix["groups"]["A"]})

    def test_audit_locks_and_report_are_group_specific(self):
        locks = self.versions["locks"]
        for g, record in (("C", load("007", "engineering-D")), ("A", load("001", "engineering-A"))):
            with self.assertRaises(ValueError):
                review.audit("007", g, record, self.matrix, locks)
        for g in "AC":
            record = load("007", "engineering-" + g)
            record["suites"]["backend"]["reports"]["audit.json"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "audit"):
                review.audit("007", g, record, self.matrix, locks)
        record = load("007", "engineering-C")
        wrong = locks | {"frontend/package-lock.json": locks["rust-frontend/package-lock.json"]}
        with self.assertRaisesRegex(ValueError, "audit"):
            review.audit("007", "C", record, self.matrix, wrong)
        record["suites"]["backend"]["status"] = "verified"
        with self.assertRaisesRegex(ValueError, "status"):
            review.audit("007", "C", record, self.matrix, locks)

    def test_backend_only_cannot_replace_a_failed_suite(self):
        record = load("001", "engineering-C")
        record["suites"]["backend"] = record["separateBackend"]
        with self.assertRaisesRegex(ValueError, "first failure"):
            review.audit("001", "C", record, load("001", "matrix"), load("001", "versions")["locks"])


if __name__ == "__main__":
    unittest.main()
