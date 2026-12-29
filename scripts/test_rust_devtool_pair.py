"""Private checks for mixed Devtool runs and stale source declarations."""

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import rust_devtool_pair as pair

COMMIT = "a" * 40
WEB = "b" * 64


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
        self.frontend = self.run | {"frontendSha256": WEB}
        self.backend = self.frontend | {"binarySha256": "2" * 64}
        self.write("inputs", self.run)
        self.write("test-integration/integration", self.backend)
        for task, record in (
            ("frontend", self.frontend),
            ("backend", self.backend),
            ("test-integration", self.frontend),
        ):
            self.write(task, record | {"task": task, "status": "verified"})

    def write(self, name, data):
        (self.folder / (name + ".json")).write_text(json.dumps(data))

    def verify(self):
        return pair.receipts(self.reports, self.run, self.frontend, self.backend)

    def test_different_run_or_tested_service(self):
        self.assertEqual(self.verify(), self.run)
        for task, key, value in (
            ("inputs", "snapshot", "3" * 64),
            ("backend", "binarySha256", "4" * 64),
            ("frontend", "run", "previous"),
            ("frontend", "profile", pair.PROFILES["C"]),
            ("test-integration", "status", "incomplete"),
            ("test-integration", "dirty", True),
            ("test-integration", "frontendSha256", "5" * 64),
            ("test-integration/integration", "binarySha256", "6" * 64),
        ):
            saved = pair.read(self.folder / (task + ".json"))
            self.write(task, saved | {key: value})
            with self.subTest(task=task, key=key), self.assertRaises(ValueError):
                self.verify()
            self.write(task, saved)

    def test_mixed_or_repeated_services(self):
        origin = dict(run="first", sha256="1" * 64, web=WEB)
        rust = dict(run="second", sha256="2" * 64, web=WEB)
        for change in ({"run": "first"}, {"sha256": origin["sha256"]}, {"web": "7" * 64}):
            with (
                self.subTest(change=change),
                patch.object(pair, "snapshot", return_value={}),
                patch.object(pair, "verify", side_effect=[origin, rust | change]),
                self.assertRaisesRegex(ValueError, "distinct services"),
            ):
                pair.pair(COMMIT, None, None, None)


if __name__ == "__main__":
    unittest.main()
