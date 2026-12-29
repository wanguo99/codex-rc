"""Evidence replay cannot fill gaps, combine candidates, replace failures or accept swapped content."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from paired import CLIENTS, summarize
from rollup import collect, identity, tls_files, verify


class VerifiedRows(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        dist = self.folder / "dist"
        dist.mkdir()
        for name in ("index.html", "sw.js", "sw.js.br", "sw.js.gz"):
            (dist / name).write_text(name)
        self.tls = tls_files(dist)
        self.proof = {"run": "one", "frontendFiles": 4}
        checks = [
            dict(id=key, viewport=dict(width=1360, height=840), input="mouse") for key in sorted(CLIENTS)
        ]
        self.raw = self.tls | dict(engine="chromium", browserVersion="123.0", checks=checks, backend="python")
        self.keys = dict(
            group="A", batch="batch", run="one", case="clients", engine="chromium", view="desktop"
        )
        self.row = self.keys | summarize(self.raw, 0, "chromium", "A", "clients", 4)

    def check(self, row, report):
        return verify(row, json.dumps(report).encode(), self.tls, "batch", self.proof)

    def test_batch_run_and_field_filter(self):
        self.assertEqual(self.check(self.row, self.raw), self.row)
        for wrong in [{"batch": "batch2"}, {"run": "two"}, {"passed": False}, {"secret": "discard"}]:
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.check(self.row | wrong, self.raw)

    def test_actual_compressed_and_raw_bytes_matter_even_for_same_file_count(self):
        for name in ("sw.js", "sw.js.gz", "sw.js.br"):
            with self.subTest(name=name):
                (self.folder / "dist" / name).write_text("surprise")
                wrong = tls_files(self.folder / "dist")
                with self.assertRaisesRegex(ValueError, "TLS"):
                    self.check(self.row, self.raw | wrong)
                (self.folder / "dist" / name).write_text(name)

    def test_only_page_error_counters_may_leave_the_private_run(self):
        row = self.keys | summarize(self.raw, 1, "chromium", "A", "clients", 4)
        limits = dict(blocked=0, errors=2, categories=["resize", "resize"], message="local")
        out = self.check(row, self.raw | {"boundary": limits})
        self.assertEqual(out["boundary"], dict(blocked=0, errors={"resize": 2}))
        for value in (dict(blocked=True), dict(errors=3), dict(categories=["resize", "local"])):
            with self.assertRaisesRegex(ValueError, "boundary"):
                self.check(row, self.raw | {"boundary": limits | value})
        with self.assertRaisesRegex(ValueError, "successful"):
            self.check(self.row, self.raw | {"boundary": limits})

    def test_view_and_ledger(self):
        with self.assertRaisesRegex(ValueError, "device"):
            self.check(self.row | {"view": "touch"}, self.raw)
        key = identity(self.row)
        (self.folder / "private").mkdir()
        (self.folder / "private" / ("-".join(key) + ".out")).write_text(json.dumps(self.raw))
        (self.folder / "results.jsonl").write_text(json.dumps(self.row))
        builds = {"A": (self.proof, self.tls)}
        self.assertEqual(collect([self.folder], {key}, "batch", builds), [self.row])
        with self.assertRaisesRegex(ValueError, "Repeated"):
            collect([self.folder, self.folder], {key}, "batch", builds)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            collect([], {key}, "batch", builds)
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            collect([self.folder], set(), "batch", builds)

    def test_native_nonzero_cannot_be_overridden_by_complete_browser_output(self):
        row = self.keys | summarize(self.raw, 1, "chromium", "A", "clients", 4)
        self.assertEqual(self.check(row, self.raw)["reason"], "fixture-or-report")
        self.assertFalse(row["passed"])
        with self.assertRaisesRegex(ValueError, "observation"):
            self.check(row | {"passed": True}, self.raw)


if __name__ == "__main__":
    unittest.main()
