"""F24-098. Exercise actual stock budget and compression checks in private scratch."""

import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("rust_candidate_assets.mjs").resolve()
FRONTEND = SCRIPT.parents[1] / "frontend"

# Pin the stock script independently of the dist. A missing split chunk must
# never select the older budget. Historical builds use their own stock script.
UNSPLIT = "39bfc979893332df360ab32c3242a224a48225c643a4aa5ac309e4b9ecf653f3"  # dc3b2d55
SPLIT = "71edc65d4a7dfb21d5dd580e270d841b62fd0ede1c01bacfa1cfacbc000c11ba"  # e31dde22
UPLOAD = "d178a34056f44085ab5a51984631c70f13cb94cc2a8b9bee624646a048be786e"  # 8e1e7347
PREVIOUS_LIMITS = {
    "deleteCheckRaw": 5_500,
    "deleteCheck": 2_900,
    "taskProgressRaw": 41_500,
    "taskProgress": 14_900,
    "menuEditorRaw": 10_500,
    "menuEditor": 4_900,
    "planControlsRaw": 11_000,
    "planControls": 5_250,
    "planReleaseRaw": 7_000,
    "planRelease": 3_600,
    "composerStatusRaw": 8_000,
    "nonTerminalWithoutTasksRaw": 1_449_521,
    "replyNavigationRaw": 4_600,
    "replyNavigation": 2_300,
    "bootstrap": 10_000,
    "loginShell": 90_000,
    "workspace": 190_000,
    "workspaceWithControllers": 200_000,
    "transcriptStoreRaw": 21_500,
    "transcriptStore": 8_700,
    "terminalListRaw": 6_700,
    "terminalList": 3_100,
    "mathRenderer": 100_000,
    "terminal": 97_500,
    "terminalRaw": 370_800,
    "notificationsRaw": 6_000,
    "notifications": 3_300,
    "imageViewerRaw": 5_000,
    "imageViewer": 2_800,
    "nonTerminalRaw": 1_522_850,
    "pageJsCssRaw": 1_753_000,
    "flowchartWorkerRaw": 155_000,
    "flowchart": 68_000,
    "jsCssRaw": 1_897_000,
    "otherJsCssRaw": 1_892_000,
    "cleanDist": 3_400_000,
}
LIMITS = {
    UNSPLIT: PREVIOUS_LIMITS,
    SPLIT: PREVIOUS_LIMITS
    | {
        "taskProgressRaw": 44_400,
        "taskProgress": 15_850,
        "planControlsRaw": 13_300,
        "planControls": 6_100,
        "sessionPreferencesRaw": 5_000,
        "sessionPreferences": 2_300,
        "workspaceWithControllers": 200_500,
        "nonTerminalRaw": 1_530_050,
        "pageJsCssRaw": 1_759_700,
        "jsCssRaw": 1_904_200,
        "otherJsCssRaw": 1_899_400,
    },
}
# INT-054/055 changed only the aggregate ceilings. Keep the earlier split
# revision intact and continue enforcing every per-chunk threshold.
LIMITS[UPLOAD] = LIMITS[SPLIT] | {
    "nonTerminalWithoutTasksRaw": 1_451_621,
    "workspaceWithControllers": 201_000,
    "nonTerminalRaw": 1_532_150,
    "pageJsCssRaw": 1_761_800,
    "jsCssRaw": 1_906_300,
    "otherJsCssRaw": 1_901_500,
}


def wire_bytes(path):
    compressed = Path(str(path) + ".gz")
    return (compressed if compressed.is_file() else path).stat().st_size


def brotli(path):
    subprocess.run(
        [
            "node",
            "-e",
            "const fs=require('node:fs'), p=process.argv[1];"
            "fs.writeFileSync(p+'.br',require('node:zlib').brotliCompressSync(fs.readFileSync(p)))",
            path,
        ],
        check=True,
        timeout=20,
    )


class AssetChecks(unittest.TestCase):
    def setUp(self):
        parent = Path(os.environ["TMPDIR"]).resolve(strict=True)
        self.assertFalse(parent.is_relative_to("/tmp"))
        tmp = tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.assets = self.root / "dist/assets"
        shutil.copytree(FRONTEND / "dist", self.root / "dist")
        (self.root / "scripts").mkdir()
        script = shutil.copy(FRONTEND / "scripts/check-build-budget.mjs", self.root / "scripts")
        digest = sha256(Path(script).read_bytes()).hexdigest()
        self.assertIn(digest, LIMITS, "Unreviewed stock budget script")
        self.limits = LIMITS[digest]
        self.split = digest in (SPLIT, UPLOAD)
        self.assertEqual(len(list(self.assets.glob("sessionPreferences-*.js"))), int(self.split))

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
        budget = report["budget"]
        self.assertEqual({key: row["max"] for key, row in budget.items()}, self.limits)

        def wire(*groups):
            return sum(
                wire_bytes(path)
                for group in groups
                for path in self.assets.glob(group + "-*")
                if path.suffix in (".js", ".css")
            )

        workspace = wire("SessionWorkspace", "composerStatus")
        if self.split:
            pref = next(self.assets.glob("sessionPreferences-*.js"))
            self.assertRegex(pref.name, r"^sessionPreferences-[\w-]{8,}\.js$")
            self.assertEqual(budget["sessionPreferencesRaw"]["actual"], pref.stat().st_size)
            self.assertEqual(budget["sessionPreferences"]["actual"], wire_bytes(pref))
            workspace += wire_bytes(pref)
        self.assertEqual(budget["workspace"]["actual"], workspace)
        self.assertEqual(
            budget["workspaceWithControllers"]["actual"],
            workspace + wire("transcriptStore", "terminalControls"),
        )
        # Reuse a near-threshold chunk so this case stays inside the aggregate cap.
        path = self.assets / "sample.vue_chunk-abc_DEF-.js"
        next(self.assets.glob("deployment-*.js")).rename(path)
        path.write_bytes(b"a" * 1023)
        self.audit()
        path.write_bytes(b"a" * 1024)
        self.audit("Missing precompressed file")
        Path(str(path) + ".gz").write_bytes(gzip.compress(path.read_bytes()))
        self.audit("Missing precompressed file")
        brotli(path)
        self.assertEqual(self.audit()["encoded"], report["encoded"] + 2)

    def test_required_chunk_missing_duplicate_and_over_budget(self):
        chunk = "sessionPreferences" if self.split else "TaskProgress"
        key = "sessionPreferences" if self.split else "taskProgress"
        path = next(self.assets.glob(chunk + "-*.js"))
        duplicate = self.assets / f"{chunk}-duplicate.js"
        duplicate.write_bytes(b"export {}")
        self.audit("Expected one script for " + chunk)
        duplicate.unlink()
        for suffix in ("", ".br", ".gz"):
            Path(str(path) + suffix).unlink()
        self.audit("Expected one script for " + chunk)

        # Preserve valid encodings and cross just one limit at a time.
        css = list(self.assets.glob(chunk + "-*.css"))
        raw = self.limits[key + "Raw"] - sum(p.stat().st_size for p in css)
        wire = self.limits[key] - sum(wire_bytes(p) for p in css)
        encoded = Path(str(path) + ".gz")
        path.write_bytes(b" " * (raw + 1))
        encoded.write_bytes(gzip.compress(path.read_bytes()))
        brotli(path)
        self.assertLess(wire_bytes(path), wire)
        self.audit(key + "Raw exceeds")

        # A stored DEFLATE block has constant overhead for these chunk sizes.
        overhead = len(gzip.compress(b" " * wire, compresslevel=0)) - wire
        path.write_bytes(b" " * (wire + 1 - overhead))
        encoded.write_bytes(gzip.compress(path.read_bytes(), compresslevel=0))
        brotli(path)
        self.assertLess(path.stat().st_size, raw)
        self.assertEqual(wire_bytes(path), wire + 1)
        self.audit(key + " exceeds")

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
