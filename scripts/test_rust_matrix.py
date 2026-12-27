"""Matrix integrity checks. These generate no endpoint or runtime evidence."""

import json
from pathlib import Path
import tempfile
import unittest

import rust_matrix


class MatrixTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)

    def put(self, name, *samples, digest="a" * 64):
        path = self.root / name
        path.write_text(
            json.dumps(
                dict(
                    format=rust_matrix.FORMAT,
                    inventory=rust_matrix.CATALOG,
                    script=f"test_rust_{name}.py",
                    binarySha256=digest,
                    observations=samples,
                )
            )
        )
        return path

    def test_no_credit_for_placeholder_failure_or_unattributed_response(self):
        checked = self.put(
            "sample",
            ("H023", "rust", "checked", 200),
            ("H023", "python", "checked", 200),
            ("H023", "rust", "rejected", 403),
            ("H026", "rust", "placeholder", 201),
            ("H026", "python", "checked", 201),
            ("H020", "mixed", "checked", 200),
            ("H020", "rust", "error", 503),
        )
        report = rust_matrix.report([checked])
        self.assertEqual(report["staticOnly"]["counts"], dict(F=154, H=45, P=2, W=402))
        self.assertEqual(report["http"]["checkedOnBoth"], ["H023"])
        rust = report["http"]["coverage"]["rust"]
        self.assertEqual(rust["checked"], ["H023"])
        self.assertEqual(rust["observedWithoutCheck"], ["H020", "H026"])
        self.assertEqual(len(rust["unobserved"]), 42)

    def test_duplicate_scripts_and_mixed_builds_fail(self):
        first = self.put("first")
        other = self.put("second", digest="b" * 64)
        for capture in first, other:
            with self.assertRaises(ValueError):
                rust_matrix.report([first, capture])

    def test_invalid_wire_status_is_not_success(self):
        with self.assertRaises(ValueError):
            rust_matrix.report([self.put("wrong", ("H023", "rust", "checked", 403))])
