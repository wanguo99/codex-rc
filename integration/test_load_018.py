"""Retain failed controls and require a complete independent bounded run."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import load_018_results as results


class Load(unittest.TestCase):
    def setUp(self):
        self.delivery = dict(
            expected=2, matched=1, coalesced=1, unexpected=0, pending=0, timeouts=0, duplicates=0
        )
        self.record = dict(
            **results.SETTINGS,
            elapsedSeconds=600.1,
            durationSeconds=600,
            complete=True,
            errors=[],
            baselineRunId=None,
            delivery=self.delivery,
        )
        self.exit = dict(exit=0, seconds=601)

    def test_bounded(self):
        results.timing(self.record, self.exit)
        for modified in (
            dict(elapsedSeconds=599),
            dict(elapsedSeconds=602),
            dict(errors=["stop"]),
            dict(complete=False),
            dict(users=1),
            dict(baselineRunId="other"),
        ):
            with self.subTest(modified=modified), self.assertRaises(ValueError):
                results.timing(self.record | modified, self.exit)
        with self.assertRaises(ValueError):
            results.timing(self.record, self.exit | {"exit": 1})

    def test_receipts(self):
        for key in ("coalesced", "unexpected", "pending", "duplicates", "timeouts"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                results.timing(self.record | {"delivery": self.delivery | {key: 2}}, self.exit)

    def test_previous_driver_and_preparation(self):
        with TemporaryDirectory() as d:
            root = Path(d) / "first"
            root.mkdir()
            (root / "inputs.json").write_text(json.dumps(dict(driver=results.INITIAL)))
            root.with_suffix(".log").write_text("fatal: pathspec 'pyproject.toml' did not match")
            self.assertEqual(results.check_input(root)[1]["state"], "not-run")
            (root / "exit.json").write_text("{}")
            with self.assertRaises(ValueError):
                results.check_input(root)

    def test_published_bindings(self):
        groups = json.loads((results.ROOT / "docs/acceptance/018/load.json").read_text())["groups"]
        self.assertEqual(
            groups["pythonOuter"]["inputs"]["driver"], sha256(results.before_ceiling()).hexdigest()
        )
        self.assertEqual(groups["python"]["inputs"]["driver"], results.digest(Path(results.runner.__file__)))
        self.assertIsNone(groups["python"]["observerCommit"])
        self.assertNotEqual(groups["python"]["observerCommit"], groups["pythonOuter"]["observerCommit"])
        self.assertEqual(groups["python"]["sourceSha256"], groups["pythonOuter"]["sourceSha256"])
        self.assertEqual(len({row["runId"] for row in groups.values()}), 4)
