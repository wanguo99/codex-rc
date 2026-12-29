"""Checks for cross-run contamination and preservation of reference failures."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from service_results import CATALOG, attempt, service_catalog, summarize
from service_lab import BASE07, BASE08, BE, FE, REFRESH_MAIN, REVIEWED, adapter, package_info, selection


class Service(unittest.TestCase):
    def test_only_reviewed_short_suites(self):
        for commit in (REVIEWED, BASE07, BASE08):
            pins = {BE: commit, "main": REFRESH_MAIN}
            selected = [
                name
                for group in ("first", "remaining", "containers", "socket")
                for name in selection(pins, group, [], False)
            ]
            self.assertEqual(len(selected), 234)
            self.assertEqual(len(set(selected)), 234)
            with self.assertRaises(ValueError):
                selection(pins, None, ["soak"], False)
        with self.assertRaisesRegex(ValueError, "Review changed"):
            selection({BE: "f" * 40}, "first", [], False)
        with self.assertRaisesRegex(ValueError, "reference inventory"):
            selection({BE: BASE07, "main": "b" * 40}, "first", [], False)

    def test_base08_uses_the_same_reference_and_native_assertions(self):
        pins = {BE: BASE08, "main": REFRESH_MAIN}
        self.assertEqual(service_catalog(pins), REFRESH_MAIN)
        self.assertEqual(
            selection(pins, "remaining", [], False), selection({**pins, BE: BASE07}, "remaining", [], False)
        )
        with self.assertRaisesRegex(ValueError, "reference inventory"):
            selection({**pins, "main": "b" * 40}, "first", [], False)
        with self.assertRaisesRegex(ValueError, "Review changed"):
            service_catalog({**pins, "main": "b" * 40})
        for name in ("appearance_browser", "order_seen", "http"):
            with self.assertRaisesRegex(ValueError, "native fixture"):
                adapter(name, b"", {"rustCommit": BASE08})

    def test_base07_uses_native_appearance_order_and_http_checks(self):
        for name in ("appearance_browser", "order_seen", "http"):
            with self.assertRaisesRegex(ValueError, "native fixture"):
                adapter(name, b"", {"rustCommit": BASE07})
        for name in ("package_info", "platform_package"):
            with self.assertRaisesRegex(ValueError, "modified fixture"):
                adapter(name, b"", {"rustCommit": BASE07})

    def test_only_the_declared_pair_can_supply_the_web(self):
        pins = {"main": "1" * 40, FE: "2" * 40, BE: "3" * 40}
        proof = dict(frontendSha256="f" * 64, frontendFiles=275)
        backend = self.path / "backend"
        backend.mkdir()
        for name, branch in (("C", "main"), ("D", FE)):
            info = dict(
                commit=pins[BE], rustCommit=pins[BE], webCommit=pins[branch], buildProfile="build", **proof
            )
            (backend / "package-info.json").write_text(json.dumps(info))
            self.assertEqual(package_info(self.path, pins, proof, name), info)
            for wrong in set("ABCD") - {name}:
                with self.assertRaises(ValueError):
                    package_info(self.path, pins, proof, wrong)
            with self.assertRaises(ValueError):
                package_info(self.path, pins, proof | dict(frontendFiles=221), name)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.log = self.path / "run.log"
        self.folder = self.path / "out"
        self.folder.mkdir()
        self.names = ("http", "plan_tool")
        self.sha = "b" * 64
        self.ids = {"H001", "H002"}
        for name in self.names:
            (self.folder / (name + ".log")).write_bytes(b"private log")
        self.lines = [
            f"Candidate {self.sha}",
            "1/2 http exit=1 seconds=1.3",
            "2/2 plan_tool exit=0 seconds=1.0",
            "Failed suites: http",
        ]
        self.data = dict(
            format="rust-contract-v1",
            inventory=CATALOG,
            binarySha256=self.sha,
            script="test_rust_plan_tool.py",
            observations=[
                ["H001", "mixed", "checked", 200],
                ["H002", "python", "checked", 200],
                ["H002", "rust", "rejected", 404],
            ],
        )

    def parse(self, lines=None, **updates):
        self.log.write_text("\n".join(self.lines if lines is None else lines) + "\n")
        (self.folder / "plan_tool.json").write_text(json.dumps(self.data | updates))
        return attempt(self.folder, self.log, self.sha, self.ids, self.names)

    def test_distinct_reference_sides_and_partial_results(self):
        rows, facts = self.parse()
        report = summarize(self.ids, self.names, [("initial", rows, facts)])
        self.assertEqual(report["remainingFailures"], ["http"])
        self.assertEqual(report["coverage"]["rust"]["checked"], 0)
        self.assertEqual(report["coverage"]["python"]["checked"], 1)
        self.assertFalse(report["coverage"]["both"])
        self.assertNotIn("private log", json.dumps(report))

    def test_service_capture_inventory_is_bound_to_reviewed_backend(self):
        pins = {BE: BASE07, "main": REFRESH_MAIN}
        self.assertEqual(service_catalog(pins), REFRESH_MAIN)
        self.assertEqual(service_catalog({BE: REVIEWED}), CATALOG)
        with self.assertRaisesRegex(ValueError, "inventory"):
            service_catalog({**pins, "main": CATALOG})
        with self.assertRaisesRegex(ValueError, "harness"):
            service_catalog({**pins, BE: "f" * 40})
        with self.assertRaisesRegex(ValueError, "Capture"):
            self.parse(inventory=REFRESH_MAIN)
        attempt(self.folder, self.log, self.sha, self.ids, self.names, service_catalog(pins))
        self.parse()
        with self.assertRaisesRegex(ValueError, "Capture"):
            attempt(self.folder, self.log, self.sha, self.ids, self.names, service_catalog(pins))

    def test_repeat_cannot_erase_original(self):
        first = ("initial", *self.parse())
        later = ("adapted", {"http": dict(exit=0)}, {"http": [["H002", "rust", "checked", 201]]})
        result = summarize(self.ids, self.names, [first, later])
        self.assertEqual(result["initialFailures"], ["http"])
        self.assertEqual(result["adaptedPasses"], ["http"])
        self.assertEqual(result["coverage"]["both"], ["H002"])
        self.assertFalse(result["remainingFailures"])
        for wrong in (
            [later],
            [first, first],
            [first, later, later],
            [first, ("repeat", {"plan_tool": dict(exit=1)}, {})],
        ):
            with self.assertRaises(ValueError):
                summarize(self.ids, self.names, wrong)

    def test_incomplete_or_stale(self):
        for lines in (
            self.lines[:-1],
            self.lines[1:],
            self.lines[:2] + self.lines[3:],
            self.lines[:-1] + ["Failed suites: plan_tool"],
        ):
            with self.assertRaises(ValueError):
                self.parse(lines)
        for change in (
            dict(binarySha256="c" * 64),
            dict(inventory="0" * 40),
            dict(script="test_rust_http.py"),
            dict(observations=[["H001", "mixed", "checked", 404]]),
            dict(observations=[["H003", "rust", "checked", 200]]),
            dict(observations=self.data["observations"] * 2),
        ):
            with self.assertRaises(ValueError):
                self.parse(**change)
        (self.folder / "http.json").write_text("{}")
        with self.assertRaises(ValueError):
            self.parse()


if __name__ == "__main__":
    unittest.main()
