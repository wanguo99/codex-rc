"""Negative controls for partial builds and independent engineering suites."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engineering import failed_web, missing_audit, tap, unit
from increment import validate
from paired import summarize


class Engineering(unittest.TestCase):
    def test_fe13_failure_marks_incomplete_workbench_and_rejects_holes(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "test-frontend"
            folder.mkdir()
            status = dict(
                task="test-frontend", status="failed", error="CalledProcessError", exitCode=1, seconds=3
            )
            (root / "test-frontend.json").write_text(json.dumps(status))
            (folder / "audit.json").write_text(json.dumps(dict(status="verified", scanner="npm")))
            (folder / "fe13.failed").touch()
            for name, n in zip(
                ("operations", "conversation", "tasks", "task-review", "usage", "delta", "review", "fe13"),
                (108, 60, 68, 28, 24, 16, 34, 365),
                strict=True,
            ):
                bad = int(name == "fe13")
                (folder / (name + ".tap")).write_text(
                    ("not ok 26 - private\n" if bad else "")
                    + f"# tests {n}\n# pass {n - bad}\n# fail {bad}\n# cancelled 0\n# skipped 0\n# todo 0\n"
                )
            old = "379405bc89bb4cb18ccf9836a9aca5b5"
            new = "98c1af6c168e4b39a98d1f5aa26a67f4"
            proof = failed_web(root, {}, "B", old)
            for batch in ("", new):
                with self.assertRaises(ValueError):
                    failed_web(root, {}, "B", batch)
            path = folder / "fe13.tap"
            data = path.read_text()
            path.write_text(data.replace("365", "375").replace("364", "374"))
            with self.assertRaises(ValueError):
                failed_web(root, {}, "B", new)
            ops = folder / "operations.tap"
            old_ops = ops.read_text()
            ops.write_text(old_ops.replace("108", "110"))
            self.assertEqual(failed_web(root, {}, "B", new)["tap"]["fe13"]["tests"], 375)
            with self.assertRaises(ValueError):
                failed_web(root, {}, "B", old)
            path.write_text(data)
            ops.write_text(old_ops)
            self.assertEqual(proof["status"], "failed")
            self.assertEqual(proof["tap"]["fe13"]["failedTests"], [26])
            self.assertIn("workspace-domains", proof["notRun"])
            self.assertNotIn("private", json.dumps(proof))
            for group in "ACD":
                with self.assertRaises(ValueError):
                    failed_web(root, {}, group, old)
            for extra in ["review.failed", "workspace-domains.json"]:
                (folder / extra).touch()
                with self.assertRaises(ValueError):
                    failed_web(root, {}, "B", old)
                (folder / extra).unlink()
            (folder / "audit.json").rename(folder / "precompression.json")
            self.assertEqual(failed_web(root, {}, "D", old)["status"], "failed")
            (folder / "usage.tap").unlink()
            with self.assertRaises(ValueError):
                failed_web(root, {}, "D", old)

    def test_incomplete_audit_is_bound_to_inputs(self):
        locks = {
            "requirements.lock": "1" * 64,
            "frontend/package-lock.json": "2" * 64,
            "rust-frontend/package-lock.json": "3" * 64,
            "rust-backend/Cargo.lock": "4" * 64,
        }
        module = dict(
            module="only",
            status=True,
            exitCode=0,
            tests=1,
            skipped=0,
            idsSha256="a" * 64,
            skippedIdsSha256="b" * 64,
        )
        report = dict(discovered=1, tests=1, skipped=0, failed=[], modules=[module])
        receipt = dict(
            run="one",
            status="incomplete",
            task="test-backend",
            error="IncompleteAudit",
            exitCode=2,
            seconds=1,
        )
        audit = dict(
            locks=dict(python="1" * 64, npm="2" * 64, rust="4" * 64),
            audit=dict(python="incomplete", npm="incomplete"),
        )
        with TemporaryDirectory() as work:
            archive = Path(work)
            folder = archive / "test-backend"
            folder.mkdir()
            (archive / "test-backend.json").write_text(json.dumps(receipt))
            (folder / "python-tests.json").write_text(json.dumps(report))
            (folder / "audit.json").write_text(json.dumps(audit))
            stamp = dict(run="one")
            self.assertEqual(missing_audit(archive, stamp, locks, "C")["status"], "incomplete")
            for group in ("A", "B", "D"):
                with self.assertRaises(ValueError):
                    missing_audit(archive, stamp, locks, group)
            with self.assertRaises(ValueError):
                missing_audit(archive, dict(run="other"), locks, "C")
            (folder / "audit.json").write_text(json.dumps(audit | dict(status="verified")))
            with self.assertRaises(ValueError):
                missing_audit(archive, stamp, locks, "C")

    def test_counters_and_retained_skips(self):
        footer = "# tests 8\n# pass 7\n# fail 0\n# cancelled 0\n# skipped 1\n# todo 0\n"
        self.assertEqual(tap(footer)["skipped"], 1)
        for bad in (
            footer * 2,
            footer.replace("7", "8"),
            "not ok 1\n" + footer,
            footer.replace("fail 0", "fail 1").replace("skipped 1", "skipped 0"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tap(bad)

    def test_failed_tap_records_no_message(self):
        text = "not ok 2 - private\n# tests 2\n# pass 1\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n"
        report = tap(text, failed=True)
        self.assertEqual(report["failedTests"], [2])
        self.assertNotIn("private", json.dumps(report))
        with self.assertRaises(ValueError):
            tap(text)
        with self.assertRaises(ValueError):
            tap(text.replace("ok 2", "ok 3"), failed=True)

    def test_modules_are_not_files_or_aggregated_exit_status(self):
        case = dict(
            module="synthetic",
            status=True,
            exitCode=0,
            tests=7,
            skipped=1,
            idsSha256="f" * 64,
            skippedIdsSha256="0" * 64,
        )
        data = dict(discovered=7, tests=7, skipped=1, failed=[], modules=[case])
        self.assertEqual(unit(data)["skipped"], 1)
        broken = data | dict(modules=[case | dict(status=False, exitCode=1)], failed=["synthetic"])
        self.assertEqual(unit(broken, failed=True)["failed"], ["synthetic"])
        with self.assertRaises(ValueError):
            unit(broken)
        with self.assertRaises(ValueError):
            unit(data, failed=True)
        for wrong in (
            dict(failed=["synthetic"]),
            dict(modules=[case, case]),
            dict(discovered=8),
            dict(skipped=0),
            dict(modules=[case | dict(status=False)]),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                unit(data | wrong)

    def test_partial_pair_requires_exact_provenance(self):
        b = dict(
            run="1", binarySha256="b", frontendSha256="web", frontendFiles=2, cacheKey="k", cacheHit=False
        )
        d = b | dict(run="2", binarySha256="d", cacheHit=True)
        runs = {"1", "2"}
        validate({"B": b, "D": d}, runs)
        for wrong in (
            dict(binarySha256="b"),
            dict(run="1"),
            dict(frontendSha256="stale"),
            dict(cacheHit=False),
            dict(frontendFiles=3),
            dict(cacheKey="other"),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                validate({"B": b, "D": d | wrong}, runs)
        with self.assertRaisesRegex(ValueError, "Extra"):
            validate({"B": b, "D": d}, runs | {"previous"})
        with self.assertRaisesRegex(ValueError, "affected"):
            validate({"A": b, "D": d}, runs)

    def test_confirming_a_gap_does_not_pass_the_business_test(self):
        report = dict(
            engine="chromium", backend="python", publicFiles=2, checks=[{"id": "W19-356.earlyEnd.gap"}]
        )
        row = summarize(report, 0, "chromium", "A", "early-end", 2)
        self.assertIs(json.loads(json.dumps(row))["passed"], False)
        self.assertEqual(row["failure"], "W19-356.earlyEnd.gap")
        self.assertFalse(summarize(report, 0, "chromium", "A", "report", 2)["passed"])


if __name__ == "__main__":
    unittest.main()
