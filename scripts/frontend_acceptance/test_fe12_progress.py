"""FE12 projection must leave the FE11 archive and every FE0–10 reader intact."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fe11_snapshot import encoded, progress_views
from fe12_progress import BASE_DIGEST, PROOF, fe11_bytes, project, results
from matrix import PROGRESS


class Progress(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "scripts").mkdir()
        (self.root / "scripts/probe.mjs").write_text("check()\n")
        self.record = dict(
            id="W18-471",
            status="部分验证",
            commit="d" * 40,
            date="2026-12-29",
            evidence=["scripts/probe.mjs:1"],
            environment=["chromium"],
            python="isolated",
            rust="untested",
            difference="Review",
            remaining="Real device untested",
        )
        self.original = encoded(
            dict(
                id="W18-471", life="生效", features=["F18-001"], updates=[{"evidence": {"stage": "FE11.10"}}]
            )
        )
        self.rows = results(encoded(self.record), self.root)
        self.digest = sha256(self.original).hexdigest()

    def test_historical_bytes_and_readers(self):
        old = fe11_bytes(PROGRESS)
        self.assertEqual(sha256(old).hexdigest(), BASE_DIGEST)
        path = self.root / "frontend.jsonl"
        path.with_name(PROOF).write_bytes(encoded(self.record))
        path.write_bytes(project(old, self.rows, append=True))
        with patch("matrix.ROOT", self.root):
            self.assertEqual(fe11_bytes(path), old)
            frozen, later = progress_views(path)
        self.assertEqual((len(frozen), len(later)), (7158, 7152))
        self.assertEqual(later["W18-471"][-1]["evidence"]["stage"], "FE11.10")
        path.with_name(PROOF).unlink()
        with self.assertRaises(ValueError):
            progress_views(path)

    def test_reject_bad_proof(self):
        for field, value in (
            ("status", "pass"),
            ("commit", "0811b40d"),
            ("date", "2026-12-99"),
            ("id", "F18-123"),
            ("environment", []),
            ("remaining", " "),
            ("rust", None),
            ("extra", True),
            ("evidence", []),
            ("evidence", ["scripts/probe.mjs:2"]),
            ("evidence", ["scripts/../scripts/probe.mjs:1"]),
            ("evidence", ["docs/progress/frontend.jsonl:1"]),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                results(encoded(self.record | {field: value}), self.root)
        for data in (b"", encoded(self.record) * 2, encoded(self.record).rstrip()):
            with self.assertRaises(ValueError):
                results(data, self.root)

    def test_reject_missing_replaced_and_unknown(self):
        for patch_row in (dict(life="已替换"), dict(id="W18-472")):
            data = encoded(json.loads(self.original) | patch_row)
            with patch("fe12_progress.BASE_DIGEST", sha256(data).hexdigest()), self.assertRaises(ValueError):
                project(data, self.rows, append=True)

    def test_no_overwrite_reorder_or_mismatched_result(self):
        with patch("fe12_progress.BASE_DIGEST", self.digest):
            data = project(self.original, self.rows, append=True)
            self.assertEqual(project(data, self.rows, append=False), self.original)
            item = json.loads(data)
            updates = item["updates"]
            broken = (
                self.original,
                data.replace(b"FE11.10", b"FE11.9"),
                data.replace(b"FE12.6", b"FE12.5"),
                data.replace(b":1", b":2"),
                encoded(item | dict(updates=updates[::-1])),
                encoded(item | dict(updates=updates + updates[1:])),
                b" " + data,
            )
            for raw in broken:
                with self.assertRaises(ValueError):
                    project(raw, self.rows, append=False)
            with self.assertRaises(ValueError):
                project(data, self.rows, append=True)
            with self.assertRaises(ValueError):
                project(
                    data, results(encoded(self.record | {"status": "存在功能差距"}), self.root), append=False
                )
