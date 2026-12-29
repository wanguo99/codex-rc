import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from scripts.build.artifacts import export, manifest, receipt, verify_web
from scripts.build.common import Task, fresh, read, write


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "candidate"
        self.web = self.folder / "dist"
        self.web.mkdir(parents=True)
        for name in ("index.html", "sw.js"):
            (self.web / name).write_text("test")
        write(self.folder / "assets-manifest.json", manifest(self.web))
        self.task = SimpleNamespace(
            root=self.root,
            reports=self.root / "reports",
            name="backend",
            record=lambda **values: {"run": "active", **values},
        )

    def test_corruption_and_unlisted_file(self):
        verify_web(self.folder)
        new = self.web / "extra"
        new.write_text("unlisted")
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify_web(self.folder)
        new.unlink()
        (self.web / "index.html").write_text("edited")
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify_web(self.folder)

    def test_link_and_clean_boundaries(self):
        link = self.web / "link"
        link.symlink_to(self.root)
        with self.assertRaisesRegex(ValueError, "Linked"):
            manifest(self.web)
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            fresh(link)
        self.assertTrue(self.folder.exists())

    def test_receipts_are_single_use_and_run_specific(self):
        with self.assertRaises(RuntimeError), receipt(self.task):
            raise RuntimeError("synthetic")
        file = self.task.reports / "backend.json"
        self.assertEqual(read(file)["status"], "failed")
        with self.assertRaisesRegex(ValueError, "replace"), receipt(self.task):
            pass
        self.task.record = lambda: {"run": "new"}
        with self.assertRaisesRegex(ValueError, "active snapshot"):
            Task.current(self.task, file)

    def test_an_interrupted_process_has_an_incomplete_receipt_before_finalization(self):
        file = self.task.reports / "backend.json"
        with receipt(self.task):
            self.assertEqual(read(file)["status"], "incomplete")
            self.assertEqual(read(file)["reason"], "started")
            with self.assertRaisesRegex(ValueError, "replace"), receipt(self.task):
                pass
        self.assertEqual(read(file)["status"], "verified")
        self.assertNotIn("reason", read(file))

    def test_no_overwrite_or_partial_export(self):
        out = self.root / "artifact with spaces"
        with patch.dict(os.environ, {"OUT": str(out)}):
            export(self.task, self.folder)
            verify_web(out)
            with self.assertRaisesRegex(ValueError, "OUT"):
                export(self.task, self.folder)
        with patch.dict(os.environ, {"OUT": "output/other"}):
            with self.assertRaisesRegex(ValueError, "conflicts"):
                export(self.task, self.folder)
