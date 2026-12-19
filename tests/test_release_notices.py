import json
import runpy
import tempfile
import unittest
from pathlib import Path

Review = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/collect-release-notices.py"))[
    "Review"
]


class NoticeTests(unittest.TestCase):
    def test_retains_both_revisions_and_reports_missing_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "node_modules/example"
            package.mkdir(parents=True)
            lock = root / "package-lock.json"
            lock.write_text(
                json.dumps(
                    {
                        "packages": {
                            "node_modules/example": {"version": "1"},
                            "node_modules/dev": {"dev": True},
                        }
                    }
                )
            )
            (package / "package.json").write_text('{"version":"1"}')
            review = Review()
            review.frontend(root, "previous")
            (package / "LICENSE").write_bytes(b"notice")
            (package / "NOTICE.txt").write_bytes(b"notice")
            review.frontend(root, "current")
            report = review.report(dict(commit="a", previousCommit="b", packageSha256="c"))
            self.assertEqual(report["missingTexts"], ["previous/node_modules/example@1"])
            self.assertEqual(list(report["textsBySha256"].values()), ["notice"])
            self.assertTrue(report["requiresManualReview"])
            (package / "package.json").write_text('{"version":"2"}')
            with self.assertRaises(ValueError):
                review.frontend(root, "current")
            lock.write_text('{"packages":{"../outside":{"version":"1"}}}')
            with self.assertRaises(ValueError):
                review.frontend(root, "current")
