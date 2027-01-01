"""Offline checks for the four 023 fixture updates and the independent catalog comparison."""

from itertools import product
from pathlib import Path
import unittest
from unittest.mock import patch

from batch import BE, ROOT
from scripts.build.common import digest
import service_delta_023 as driver
import service_delta_023_catalog as catalog
import service_delta_023_results as results


class ServiceDelta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = ROOT / "docs/acceptance/023"
        cls.suites = results.read(base / "service-delta.json")
        cls.catalog = results.read(base / "service-delta-catalog.json")
        cls.public = results.read(base / "matrix.json")

    def test_public_sources(self):
        proof = self.public["groups"]["D"]
        for obj in (self.suites, self.catalog):
            self.assertEqual(obj["run"], proof["run"])
            self.assertEqual(obj["binary"], proof["binarySha256"])
            self.assertEqual(obj["web"], proof["frontendSha256"])
            self.assertEqual(obj["batch"], self.public["batch"])
            self.assertEqual(obj["pins"], {k: v["commit"] for k, v in self.public["branches"].items()})
        receipt = self.suites["fixtures"]
        self.assertEqual(receipt["tests"], driver.TESTS)
        self.assertEqual(self.catalog["tests"], driver.TESTS)
        self.assertEqual(receipt["staged"], driver.UPDATED)
        self.assertEqual(self.catalog["fixtures"], driver.UPDATED)
        self.assertNotEqual(receipt["attempt"], self.catalog["attempt"])
        self.assertEqual(self.suites["tool"], digest(Path(driver.__file__)))
        self.assertEqual(self.catalog["driver"], digest(Path(catalog.__file__)))
        self.assertEqual(self.catalog["probe"], digest(Path(catalog.__file__).with_name(catalog.PROBE)))

    def test_wrong_parent_and_suffix_rejected(self):
        pins = self.suites["pins"]
        with (
            patch.object(driver, "git", return_value=b"0" * 40),
            self.assertRaisesRegex(ValueError, "parent"),
        ):
            driver.fixtures(pins)
        changes = "\n".join("scripts/" + k for k in sorted(driver.UPDATED.keys() | driver.UNUSED))
        with (
            patch.object(
                driver, "git", side_effect=[pins[BE].encode(), changes.encode(), *([b"overwritten"] * 4)]
            ),
            self.assertRaisesRegex(ValueError, "test source"),
        ):
            driver.fixtures(pins)
        for changed in (driver.SUITES[:3], driver.SUITES + ("order_seen",), driver.SUITES[::-1]):
            with self.assertRaises(ValueError):
                driver.reviewed(changed)

    def test_markers_and_missing_reply(self):
        samples = self.suites["observations"]["p0_routes"]
        lines = [
            "PASS Python pin boundary, pending snapshot, batch 200",
            "PASS Rust pin boundary, pending snapshot, batch 200",
            "PASS: 9 v2 HTTP operations validated against the reference route models",
        ]
        self.assertEqual(len(results.markers("p0_routes", lines, 0, samples)), 2)
        for invalid in (lines[1:], lines[:-1], lines[1::-1] + lines[2:]):
            with self.assertRaises(ValueError):
                results.markers("p0_routes", invalid, 0, samples)
        missing = [r for r in samples if r != ["H054", "rust", "rejected", 404]]
        for replacement in ([], [["H054", "mixed", "rejected", 404]], [["H054", "rust", "placeholder", 404]]):
            with self.assertRaises(ValueError):
                results.markers("p0_routes", lines, 0, missing + replacement)
        partial = results.markers("order", ["Python order", "PASS Python order", "Rust order"], 1, [])
        self.assertEqual([r["state"] for r in partial], ["unverified-prefix", "failed"] + ["unconfirmed"] * 4)

    def test_catalog_evidence(self):
        failures = []
        order = product((0, 499, 500), results.SERVICES, ("H065", "H097"))
        for expected, saved in zip(order, self.catalog["cases"], strict=True):
            row = dict(saved)
            row.pop("meetsContract")
            self.assertEqual(results.catalog_case(row, expected), saved)
            if not saved["meetsContract"]:
                self.assertEqual((row["calls"], row["status"], row["paginationConflict"]), (5, 409, True))
                failures.append(expected)
        self.assertEqual(failures, list(product((0, 499), ("Rust",), ("H065", "H097"))))
        self.assertEqual(self.catalog["mismatches"], len(failures))

    def test_wrong_input_and_tail(self):
        row = dict(self.catalog["cases"][0])
        row.pop("meetsContract")
        index = (0, "Python", "H065")
        for bad in (
            dict(row, visible=False),
            dict(row, route="H097"),
            dict(row, items=True),
            dict(row, extra=True),
        ):
            with self.assertRaises(ValueError):
                results.catalog_case(bad, index)
        for changed in (
            dict(row, exact=False),
            dict(row, tail=False),
            dict(row, calls=5),
            dict(row, items=0),
        ):
            self.assertFalse(results.catalog_case(changed, index)["meetsContract"])
