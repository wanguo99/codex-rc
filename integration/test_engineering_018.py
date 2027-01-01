"""Negative controls for selecting 018 engineering attempts without modifying original archives."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import engineering_018 as receipts


def run_id(n):
    return f"20261231T000000Z-{n:032x}"


STAMP = dict(commit="a" * 40, profile="alpha", run=run_id(1))
BATCH = receipts.checked(receipts.BASE / "matrix.json")["batch"]


def build_log(tasks, tail):
    return (
        "\n".join(
            [
                "devtool: OK",
                "======== build-check ========",
                f"alpha {STAMP['commit']} dirty {STAMP['run']}",
                *(f"======== build-{task} ========" for task in tasks[1:]),
                *tail,
            ]
        )
        + "\n"
    )


class SelectionTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.folder = self.root / "original"
        self.first = self.folder / run_id(2)
        self.current = self.folder / run_id(1)
        for directory in (self.first, self.current):
            profile = directory / "alpha"
            profile.mkdir(parents=True)
            (profile / "test-frontend").mkdir()
            (profile / "inputs.json").write_bytes(directory.name.encode())
        self.baseline = {run_id(2): receipts.fingerprint(self.first)}

    def select(self):
        return receipts.isolate(self.folder, self.root / "copy", self.baseline, self.current.name, "alpha")

    def test_parent_files_preserved_and_one_new_attempt(self):
        before = receipts.fingerprint(self.folder)
        files, old = self.select()
        self.assertEqual(files, receipts.fingerprint(self.current))
        self.assertEqual(old, {run_id(2): receipts.key(self.baseline[run_id(2)])})
        copy = self.root / "copy/.local/acceptance"
        self.assertEqual(receipts.children(copy), {self.current.name})
        (copy / self.current.name / "alpha/inputs.json").write_text("changed copy")
        self.assertEqual(receipts.fingerprint(self.folder), before)

    def test_hidden_edit_inherited_empty_directory_or_extra_run_rejected(self):
        inherited = self.first / "alpha/inputs.json"
        original = inherited.read_bytes()
        inherited.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.select()
        inherited.write_bytes(original)
        (self.first / "alpha/test-frontend").rmdir()
        with self.assertRaises(ValueError):
            self.select()
        (self.first / "alpha/test-frontend").mkdir()
        (self.folder / run_id(3)).mkdir()
        with self.assertRaises(ValueError):
            self.select()

    def test_linked_or_repeated_profiles_rejected(self):
        (self.current / "alpha/link.log").symlink_to(self.first / "alpha/inputs.json")
        with self.assertRaises(ValueError):
            self.select()
        (self.current / "alpha/link.log").unlink()
        (self.current / "beta").mkdir()
        with self.assertRaises(ValueError):
            self.select()
        shutil.rmtree(self.current)
        with self.assertRaises(ValueError):
            self.select()

    def test_orphan_log_missing_log_and_gap_rejected(self):
        (self.root / "registry-B").mkdir()
        with self.assertRaises(ValueError):
            receipts.registry_attempts(self.root, "B")
        (self.root / "registry-B.log").touch()
        (self.root / "registry-B2.log").touch()
        with self.assertRaises(ValueError):
            receipts.registry_attempts(self.root, "B")
        (self.root / "registry-B2").mkdir()
        self.assertEqual(receipts.registry_attempts(self.root, "B"), ["registry-B", "registry-B2"])
        (self.root / "registry-B4").mkdir()
        (self.root / "registry-B4.log").touch()
        with self.assertRaises(ValueError):
            receipts.registry_attempts(self.root, "B")


class WebTests(unittest.TestCase):
    package = {"name": "web", "version": "1", "scripts": {"test:browser": "node fixture"}}
    header = ["> web@1 test:browser", "> node fixture"]

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)

    def check(self, group, *, markers=None, tap_change=None, log_change=None):
        sizes = receipts.LEGACY if group in "AC" else receipts.MODERN
        log = "======== build-test-frontend ========\n"
        info = {"tap": {}}
        for name, size in sizes.items():
            body = "".join(f"ok {i} - {name} case {i}\n" for i in range(1, size + 1))
            body += (
                f"1..{size}\n# tests {size}\n# pass {size}\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
            )
            if tap_change and name == "operations":
                body = tap_change(body)
            info["tap"][name] = receipts.engineering.tap(body)
            (self.folder / (name + ".tap")).write_text(body)
            log += body
        lines = receipts.BROWSER if markers is None else markers
        browser = "\n".join(self.header + lines) + "\n"
        (self.folder / "browser.log").write_text(browser)
        log += browser + "======== build-test-backend ========\n"
        receipts.check_web(self.folder, info, group, self.package, log_change(log) if log_change else log)
        return info

    def test_complete_chromium_suites_on_both_frontends(self):
        for group in "ABCD":
            info = self.check(group)
            self.assertEqual(info["browserChecks"], 18)
            self.assertEqual(
                info["browserDigest"], "c71ceb17dea120d05bed91be7bf4393ad7a5e7dfa9baceca766f40a016910476"
            )
            self.assertEqual(len(info["tap"]), 2 if group in "AC" else 9)

    def test_truncated_substituted_repeated_or_failed_browser_never_passes(self):
        lines = receipts.BROWSER
        for markers in (
            lines[:1],
            lines[:-1],
            lines[:-1] + lines[:1],
            lines[:3] + ["FAIL"] + lines[3:],
            lines[::-1],
            [line.replace("chromium", "webkit") for line in lines],
        ):
            with self.assertRaises(ValueError):
                self.check("B", markers=markers)

    def test_partial_skipped_duplicate_or_misplaced_tap_rejected(self):
        for edit in (
            lambda body: body.replace("ok 2 - ", "ok 1 - "),
            lambda body: body.replace("case 2\n", "case 1\n"),
            lambda body: body.replace("case 2\n", "case 2 # TODO\n"),
            lambda body: body.replace("# pass 66", "# pass 65").replace("# skipped 0", "# skipped 1"),
            lambda body: body.replace("1..66", "1..65"),
        ):
            with self.assertRaises(ValueError):
                self.check("A", tap_change=edit)
        for edit in (
            lambda log: log.replace("case 1\n", "wrong\n"),
            lambda log: log.replace(receipts.BROWSER[0], ""),
            lambda log: log + log,
        ):
            with self.assertRaises(ValueError):
                self.check("D", log_change=edit)


class ExportTests(unittest.TestCase):
    def setUp(self):
        profile = receipts.checked(receipts.BASE / "matrix.json")["groups"]["B"]["profile"]
        file_hash = "1" * 64
        public = {profile: None}
        suites = {}
        for name in ("inputs", "builder", "builder-backend", "frontend", "backend"):
            public[f"{profile}/{name}.json"] = file_hash
        for name in ("framework", "contract", "integration", "frontend"):
            reports = {}
            public[f"{profile}/test-{name}.json"] = file_hash
            if name != "framework":
                public[f"{profile}/test-{name}"] = None
            if name in ("contract", "integration"):
                reports["result.json"] = file_hash
                public[f"{profile}/test-{name}/result.json"] = file_hash
            suites[name] = dict(status="verified", reports=reports)
        suites["frontend"]["status"] = "incomplete"
        suites["backend"] = dict(status="not-run")
        first = dict(
            matrix=BATCH,
            group="B",
            profile=profile,
            kind="initial",
            run=run_id(3),
            batch="other",
            versions=file_hash,
            mode="offline",
            exit=2,
            files=public,
            archive=receipts.key(public),
            inherited={},
            suites=suites,
        )
        second = json.loads(json.dumps(first))
        second.update(
            kind="registry",
            mode="quick-400",
            exit=1,
            run=run_id(4),
            inherited={first["run"]: first["archive"]},
        )
        second["suites"]["frontend"].update(status="failed", reports={"audit.json": file_hash})
        second["files"][f"{profile}/test-frontend/audit.json"] = file_hash
        second["archive"] = receipts.key(second["files"])
        self.record = dict(
            batch=BATCH,
            groups={"B": [first, second]},
            pins=receipts.read_pins(receipts.PINS),
            matrix=receipts.MATRIX,
        )
        self.first = first
        self.second = second

    def validate(self):
        receipts.check_export(json.loads(json.dumps(self.record, sort_keys=True)), ["B"])

    def test_empty_directory_and_inherited_digest_survive_round_trip(self):
        self.validate()
        del self.first["files"][self.first["profile"] + "/test-frontend"]
        with self.assertRaises(ValueError):
            self.validate()
        self.first["archive"] = receipts.key(self.first["files"])
        self.second["inherited"][self.first["run"]] = self.first["archive"]
        with self.assertRaises(ValueError):
            self.validate()

    def test_reused_run_changed_parent_or_forged_pass_rejected(self):
        for change in (
            dict(run=self.first["run"]),
            dict(inherited={}),
            dict(inherited={self.first["run"]: "0" * 64}),
            dict(exit=0),
            dict(exit=0, mode="online"),
            dict(batch="foreign"),
        ):
            self.record["groups"]["B"][1] = self.second | change
            with self.assertRaises(ValueError):
                self.validate()
        self.record["groups"]["B"][1] = self.second
        self.second["suites"]["frontend"]["reports"]["audit.json"] = "2" * 64
        with self.assertRaises(ValueError):
            self.validate()


class StatusTests(unittest.TestCase):
    def test_offline_stop_no_later_task(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            data = dict(
                **STAMP,
                status="incomplete",
                task="test-frontend",
                error="IncompleteAudit",
                exitCode=2,
                seconds=3,
            )
            (root / "test-frontend.json").write_text(json.dumps(data))
            folder = root / "test-frontend"
            folder.mkdir()
            self.assertEqual(receipts.audit_stop(root, STAMP, "A", BATCH)["exit"], 2)
            (root / "test-backend.json").touch()
            with self.assertRaises(ValueError):
                receipts.audit_stop(root, STAMP, "A", BATCH)
            (root / "test-backend.json").unlink()
            (folder / "audit.json").touch()
            with self.assertRaises(ValueError):
                receipts.audit_stop(root, STAMP, "A", BATCH)

    def test_offline_log_is_bound_to_run_and_unique_task_sequence(self):
        text = build_log(receipts.COMMON, [receipts.OFFLINE, "test-frontend: exit 2"])
        self.assertEqual(receipts.verify_log(text, STAMP, "offline", {}), 2)
        for bad in (
            text + text,
            text.replace(run_id(1), run_id(2)),
            text.replace(receipts.OFFLINE, ""),
            text.replace("exit 2", "exit 1"),
            text.replace("build-test-contract", "build-check"),
        ):
            with self.assertRaises(ValueError):
                receipts.verify_log(bad, STAMP, "offline", {})

    def test_invalid_package_tree_retains_explicit_failure(self):
        tail = [
            "test-frontend/audit 8.5s",
            "npm warn audit 400 Bad Request - POST https://registry.npmjs.org/-/npm/v1/security/audits/quick - Bad Request",
            "Invalid package tree",
            "npm error audit endpoint returned an error",
            "test-frontend: exit 1",
        ]
        text = build_log(receipts.COMMON, tail)
        suite = dict(frontend=dict(audit=dict(scanner="npm", attempts=1)))
        self.assertEqual(receipts.verify_log(text, STAMP, "quick-400", suite), 1)
        for bad in (
            text.replace("400", "503"),
            text.replace("Invalid package tree", ""),
            text.replace("/quick", "/bulk"),
            text.replace("/audit", "/install"),
        ):
            with self.assertRaises(ValueError):
                receipts.verify_log(bad, STAMP, "quick-400", suite)

    def test_frozen_attempts_preserve_failures_and_reject_modified_results(self):
        report = receipts.checked(receipts.BASE / "engineering.json")
        receipts.check_export(report, "ABCD")
        for group in "CD":
            row = receipts.published_attempt(group)
            for change in (dict(exit=0), dict(log="0" * 64), dict(mode="online")):
                report["groups"][group] = [row | change]
                with self.assertRaises(ValueError):
                    receipts.check_export(report, "ABCD")
            report["groups"][group] = [row]

    def test_completed_tasks_still_match_the_archived_run_and_reports(self):
        with TemporaryDirectory() as d:
            target = Path(d)
            current = target / "reports/frontend"
            current.mkdir(parents=True)
            data = dict(**STAMP, status="verified")
            (current / "report.json").write_text(json.dumps(data | dict(suite="frontend")))
            receipt = target / "test-frontend.json"
            receipt.write_text(json.dumps(data | dict(task="test-frontend")))
            log = current / "browser.log"
            log.write_text("complete")
            suites = dict(frontend=dict(status="verified", reports={log.name: receipts.digest(log)}))
            receipts.compare_completed(target, target, suites, STAMP)
            log.write_text("other")
            with self.assertRaises(ValueError):
                receipts.compare_completed(target, target, suites, STAMP)
            log.write_text("complete")
            receipt.write_text(json.dumps(data | dict(task="test-frontend", run=run_id(2))))
            with self.assertRaises(ValueError):
                receipts.compare_completed(target, target, suites, STAMP)

    def test_frozen_rust_counts_require_complete_tests(self):
        text = "\n".join(
            [
                "running 516 tests",
                *(f"test ok::{i} ... ok" for i in range(512)),
                *(f"test {case} ... ignored, external" for case in receipts.IGNORED),
                "test result: ok. 512 passed; 0 failed; 4 ignored; 0 measured; 0 filtered out; finished in 20.5s",
            ]
        )
        self.assertEqual(receipts.rust_counts(text)["passed"], 512)
        for bad in (
            text.replace("ok::10 ", "ok::11 "),
            text.replace("512 passed", "511 passed"),
            text.replace("signer_interop", "unknown"),
        ):
            with self.assertRaises(ValueError):
                receipts.rust_counts(bad)


class AuditWarning(unittest.TestCase):
    def test_preserve_bounded_exception(self):
        body = 'Found 1 known vulnerability in 1 package\n[["pillow", "13.0.0", "CVE-2026-137940", []]]\n::warning::Pillow 13.0.0 CVE-2026-137940 remains open. Linux builds exclude ImageMath. Exception expires 2027-01-15 UTC.'
        self.assertTrue(receipts.audit_finding(body)["open"])
        for changed in (
            "",
            body + "\n" + body,
            body.replace("ImageMath", "other"),
            body.replace("2027-01-15", "2028-01-15"),
            body.replace("13.0.0", "14.0.0"),
        ):
            with self.assertRaises(ValueError):
                receipts.audit_finding(changed)


if __name__ == "__main__":
    unittest.main()
