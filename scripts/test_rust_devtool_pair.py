"""Private checks for mixed Devtool runs and stale source declarations."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import rust_devtool_pair as pair

COMMIT = "a" * 40
WEB = "b" * 64
BASE = "sha256:" + "c" * 64
RUST = "sha256:" + "d" * 64
INITIAL = dict(sha256=pair.INITIAL_TOOL, version="0.35.13")
REFRESH = dict(sha256=pair.TOOL, version="0.35.14")


class SnapshotTests(unittest.TestCase):
    def test_tool_and_checksum_follow_the_source_commit(self):
        def entries(tool):
            sha = tool["sha256"]
            checksum = hashlib.sha256((sha + "  devtool\n").encode()).hexdigest()
            return {"devtool": [sha, True], "devtool.sha256": [checksum, False]}

        for commit, expected, other in ((COMMIT, INITIAL, REFRESH), ("b" * 40, REFRESH, INITIAL)):
            valid, wrong = entries(expected), entries(other)
            with (
                self.subTest(commit=commit),
                patch.object(pair, "tool_for", return_value=expected["sha256"]) as select,
                patch.object(pair, "git") as git,
                patch.object(pair, "archive_entries", return_value=valid) as archive,
            ):
                self.assertEqual(pair.snapshot(commit), valid)
                select.assert_called_once_with(commit)
                git.assert_called_once_with("merge-base", "--is-ancestor", commit, "HEAD")
                archive.assert_called_once_with(commit)
                for invalid in (
                    wrong,
                    valid | {"devtool": wrong["devtool"]},
                    valid | {"devtool": [expected["sha256"], False]},
                    valid | {"devtool.sha256": wrong["devtool.sha256"]},
                    valid | {"devtool.sha256": [valid["devtool.sha256"][0], True]},
                    {"devtool": valid["devtool"]},
                ):
                    archive.return_value = invalid
                    with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "Devtool"):
                        pair.snapshot(commit)


class PredecessorTests(unittest.TestCase):
    def setUp(self):
        self.info = dict(
            commit=COMMIT,
            webCommit=COMMIT,
            rustCommit=COMMIT,
            buildProfile="build",
            frontendSha256=WEB,
            os="linux",
            arch="x86_64",
            apiVersion=2,
        )
        self.previous = dict(sourceCommit=COMMIT, profile="build", release=False)
        sources = {
            key: dict(commit=COMMIT, path=path, digest="c" * 64)
            for key, path in (("rust-backend", "rust"), ("frontend", "frontend"))
        }
        self.fresh = self.previous | dict(
            dirty=False,
            profile=pair.PROFILES["C"],
            buildProfile="build",
            commit=COMMIT,
            webCommit=COMMIT,
            frontendSha256=WEB,
            sources=sources,
            frontend=sources["frontend"],
            backend=sources["rust-backend"],
        )

    def test_both_independent_and_in_tree_receipts(self):
        for row in (self.previous, self.fresh):
            self.assertEqual(pair.validate_predecessor(self.info, row), COMMIT)
            for key in ("dirty", "trackedSourceModified", "release"):
                for value in (True, 0, None):
                    with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                        pair.validate_predecessor(self.info, row | {key: value})

    def test_wrong_workbench_or_independent_matrix_sources(self):
        for change in (
            {"profile": pair.PROFILES["A"]},
            {"buildProfile": "test"},
            {"webCommit": "1" * 40},
            {"commit": "2" * 40},
            {"sources": {}},
            {"frontendSha256": "0" * 64},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                pair.validate_predecessor(self.info, self.fresh | change)
        for field in ("frontend", "backend"):
            for key, value in (("commit", "0" * 40), ("path", "unrelated"), ("digest", "")):
                row = deepcopy(self.fresh)
                row[field][key] = value
                with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                    pair.validate_predecessor(self.info, row)
        del self.fresh["dirty"]
        with self.assertRaises(ValueError):
            pair.validate_predecessor(self.info, self.fresh)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"])
        self.addCleanup(root.cleanup)
        self.reports = Path(root.name)
        self.run = dict(commit=COMMIT, profile=pair.PROFILES["A"], dirty=False, snapshot="1" * 64, run="run")
        self.folder = self.reports / self.run["run"] / self.run["profile"]
        (self.folder / "test-integration").mkdir(parents=True)
        files = ("packaging/builder/Dockerfile", "scripts/build-portable-sqlite.py", "scripts/build-image.sh")
        self.entries = {p: [WEB, False] for p in (*files, "requirements.lock")}
        self.entries["devtool"] = [pair.TOOL, True]
        self.frontend = self.run | {"frontendSha256": WEB, "image": BASE}
        self.backend = self.frontend | {"binarySha256": "2" * 64}
        self.inputs = self.run | {"devtool": REFRESH}
        self.write("inputs", self.inputs)
        self.write("test-integration/integration", self.backend)
        (self.folder / "reports/integration").mkdir(parents=True)
        self.write("reports/integration/report", self.frontend | dict(suite="integration", status="verified"))
        for task, record in (
            ("builder", self.run | dict(image=BASE, inputs=pair.key({p: WEB for p in files}))),
            ("builder-backend", self.run | dict(image=BASE, inputs=WEB)),
            ("frontend", self.frontend),
            ("backend", self.backend),
            ("test-integration", self.frontend),
        ):
            self.write(task, record | {"task": task, "status": "verified"})

    def write(self, name, data):
        (self.folder / (name + ".json")).write_text(json.dumps(data))

    def verify(self):
        return pair.receipts(self.reports, self.run, self.frontend, self.backend, self.entries, self.folder)

    def test_builder_inputs_bind_the_rust_layer_to_its_parent_and_locks(self):
        files = (
            "packaging/builder/rust.Dockerfile",
            "scripts/build/rust_image.py",
            "rust/Cargo.toml",
            "rust/Cargo.lock",
        )
        self.entries.update({name: [str(i) * 64, False] for i, name in enumerate(files)})
        result = pair.builders(pair.PROFILES["C"], self.entries, BASE, RUST)
        expected = pair.key(BASE, "0" * 64, "1" * 64, "2" * 64, "3" * 64)
        self.assertEqual(result["builder-backend"], dict(image=RUST, inputs=expected))
        for base, server in ((BASE, RUST), (BASE, "latest"), (None, BASE)):
            with self.subTest(base=base, server=server), self.assertRaises(ValueError):
                pair.builders(pair.PROFILES["A"], self.entries, base, server)

    def test_devtool_receipt_requires_both_version_and_digest(self):
        for expected, other in ((INITIAL, REFRESH), (REFRESH, INITIAL)):
            self.entries["devtool"] = [expected["sha256"], True]
            inputs = self.run | {"devtool": expected}
            self.write("inputs", inputs)
            self.assertEqual(self.verify(), inputs)
            for invalid in (
                other,
                expected | {"version": other["version"]},
                expected | {"sha256": other["sha256"]},
                {"sha256": expected["sha256"]},
                {"version": expected["version"]},
            ):
                self.write("inputs", self.run | {"devtool": invalid})
                with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "Devtool receipt"):
                    self.verify()

    def test_different_run_or_tested_service(self):
        self.assertEqual(self.verify(), self.inputs)
        for task, key, value in (
            ("inputs", "snapshot", "3" * 64),
            ("inputs", "dirty", 0),
            ("builder", "status", "incomplete"),
            ("builder", "image", RUST),
            ("builder-backend", "inputs", "3" * 64),
            ("builder-backend", "commit", "9" * 40),
            ("backend", "binarySha256", "4" * 64),
            ("frontend", "run", "previous"),
            ("frontend", "profile", pair.PROFILES["C"]),
            ("test-integration", "status", "incomplete"),
            ("test-integration", "dirty", True),
            ("test-integration", "image", RUST),
            ("test-integration", "frontendSha256", "5" * 64),
            ("test-integration/integration", "dirty", 0),
            ("test-integration/integration", "binarySha256", "6" * 64),
            ("reports/integration/report", "status", "incomplete"),
            ("reports/integration/report", "suite", "backend"),
            ("reports/integration/report", "image", RUST),
        ):
            saved = pair.read(self.folder / (task + ".json"))
            self.write(task, saved | {key: value})
            with self.subTest(task=task, key=key), self.assertRaises(ValueError):
                self.verify()
            self.write(task, saved)

    def test_missing_indirect_or_malformed_integration_report(self):
        report = self.folder / "reports/integration/report.json"
        saved = report.read_bytes()
        report.write_text("[]")
        with self.assertRaisesRegex(ValueError, "Expected an object"):
            self.verify()
        report.write_bytes(saved)
        elsewhere = self.reports / "other"
        report.parent.rename(elsewhere)
        with self.assertRaises(OSError):
            self.verify()
        report.parent.symlink_to(elsewhere, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Indirect evidence"):
            self.verify()

    def test_python_probe_requires_the_two_service_checks(self):
        record = dict(
            commit=COMMIT,
            packageSha256="1" * 64,
            entry="service",
            verifiedWebFiles=221,
            help=True,
            maintenanceExitStatus=True,
            trackedSourceModified=False,
        )
        pair.python_probe(record, COMMIT, "1" * 64, 221)
        for name in ("help", "maintenanceExitStatus"):
            for value in (False, 1, None):
                with (
                    self.subTest(name=name, value=value),
                    self.assertRaisesRegex(ValueError, "service probe"),
                ):
                    pair.python_probe(record | {name: value}, COMMIT, "1" * 64, 221)
            with self.assertRaisesRegex(ValueError, "service probe"):
                pair.python_probe({k: v for k, v in record.items() if k != name}, COMMIT, "1" * 64, 221)

    def test_mixed_or_repeated_services(self):
        origin = dict(run="first", sha256="1" * 64, web=WEB, base=BASE)
        rust = dict(run="second", sha256="2" * 64, web=WEB, base=BASE)
        with (
            patch.object(pair, "snapshot", return_value={}),
            patch.object(pair, "verify", side_effect=[origin.copy(), rust | {"base": RUST}]),
            self.assertRaisesRegex(ValueError, "Different base images"),
        ):
            pair.pair(COMMIT, None, None, None)
        for change in ({"run": "first"}, {"sha256": origin["sha256"]}, {"web": "7" * 64}):
            with (
                self.subTest(change=change),
                patch.object(pair, "snapshot", return_value={}),
                patch.object(pair, "verify", side_effect=[origin.copy(), rust | change]),
                self.assertRaisesRegex(ValueError, "distinct services"),
            ):
                pair.pair(COMMIT, None, None, None)


if __name__ == "__main__":
    unittest.main()
