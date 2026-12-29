"""F24-098. Exercise actual stock budget and compression checks in private scratch."""

import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("rust_candidate_assets.mjs").resolve()
FRONTEND = SCRIPT.parents[1] / "frontend"


class AssetChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"])
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.assets = self.root / "dist/assets"
        shutil.copytree(FRONTEND / "dist", self.root / "dist")
        (self.root / "scripts").mkdir()
        shutil.copy(FRONTEND / "scripts/check-build-budget.mjs", self.root / "scripts")

    def audit(self, error=None):
        result = subprocess.run(["node", SCRIPT, self.root], text=True, capture_output=True, timeout=20)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertFalse(result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_stock_budgets_and_threshold(self):
        report = self.audit()
        self.assertEqual(len(list(self.assets.glob("*.br"))) * 2, report["encoded"])
        self.assertGreater(report["encoded"], 0)
        for name, maximum in {
            "menuEditorRaw": 10500,
            "menuEditor": 4900,
            "taskProgress": 14900,
            "planControls": 5250,
            "planReleaseRaw": 7000,
            "planRelease": 3600,
            "terminal": 97500,
            "workspace": 190000,
            "workspaceWithControllers": 200000,
            "cleanDist": 3400000,
        }.items():
            self.assertEqual(report["budget"][name]["max"], maximum)
        # Reuse a near-threshold chunk so this case stays inside the aggregate cap.
        path = self.assets / "sample.vue_chunk-abc_DEF-.js"
        next(self.assets.glob("deployment-*.js")).rename(path)
        path.write_bytes(b"a" * 1023)
        self.audit()
        path.write_bytes(b"a" * 1024)
        self.audit("Missing precompressed file")
        Path(str(path) + ".gz").write_bytes(gzip.compress(path.read_bytes()))
        self.audit("Missing precompressed file")
        subprocess.run(
            [
                "node",
                "-e",
                "const fs=require('node:fs'), p=process.argv[1];"
                "fs.writeFileSync(p+'.br',require('node:zlib').brotliCompressSync(fs.readFileSync(p)))",
                path,
            ],
            check=True,
        )
        self.assertEqual(self.audit()["encoded"], report["encoded"] + 2)

    def test_original_chunk_budget_is_fatal(self):
        css = next(self.assets.glob("PlanRelease-*.css"))
        css.write_bytes(b" " * 1023)
        self.audit("planReleaseRaw exceeds")
        (self.assets / "oversize.js").write_bytes(b" " * 507001)
        self.audit("507 kB raw JS chunk budget")

    def test_duplicate_required_chunk_and_missing_chunk(self):
        path = next(self.assets.glob("PlanRelease-*.js"))
        duplicate = self.assets / "PlanRelease-12345678.js"
        duplicate.write_bytes(b"export {}")
        self.audit("Expected one script for PlanRelease")
        duplicate.unlink()
        for suffix in ("", ".br", ".gz"):
            Path(str(path) + suffix).unlink()
        self.audit("Expected one script for PlanRelease")

    def test_orphan_small_and_non_fingerprinted_variants(self):
        for name in ("absent-12345678.css.gz", "boot.js.gz", "tiny-12345678.js.br"):
            (self.assets / "tiny-12345678.js").write_bytes(b"1")
            path = self.assets / name
            path.write_bytes(b"unexpected")
            self.audit("Unexpected encoded file")
            path.unlink()

    def test_stale_gzip_brotli_and_symlink(self):
        path = next(self.assets.glob("PlanRelease-*.js"))
        original = path.read_bytes()
        path.write_bytes(b"_" * len(original))
        self.audit("Invalid encoding")
        Path(str(path) + ".gz").write_bytes(gzip.compress(path.read_bytes()))
        self.audit("Invalid encoding")
        (self.assets / "linked.js").symlink_to(path.name)
        self.audit("Unexpected workbench entry")

    def test_staged_budget_excludes_only_valid_retained_files(self):
        clean = self.audit()
        old = self.root / "previous/dist"
        (old / "assets").mkdir(parents=True)
        (old / "index.html").write_bytes(b"previous")
        extra = "SessionWorkspace-prior001.js"
        (old / "assets" / extra).write_bytes(b"x" * 513000)
        subprocess.run(
            [
                "node",
                FRONTEND / "scripts/prepare-portable-release.mjs",
                old,
                self.root / "dist",
                "a" * 40,
                "b" * 40,
            ],
            check=True,
            capture_output=True,
        )
        staged = self.audit()
        self.assertEqual(clean["budget"], staged["budget"])
        self.assertIn("assets/" + extra, staged["files"])
        (self.assets / extra).write_bytes(b"altered")
        self.audit("Bad retention")


if __name__ == "__main__":
    unittest.main()
