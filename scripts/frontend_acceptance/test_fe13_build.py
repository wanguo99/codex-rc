"""Keep the FE13.2 resource checks. BuildSelection now runs under tests/build."""

from contextlib import chdir
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import frontend_artifacts as assets


class AssetAssembly(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(TemporaryDirectory())))
        self.root = Path("rust-frontend/dist")
        self.raw = self.root / "assets/entry.js"
        self.raw.parent.mkdir(parents=True)
        self.raw.write_bytes(b"new")
        (self.root / "assets/entry.js.gz").write_bytes(gzip.compress(b"new"))
        (self.root / "index.html").write_text('<script src="/assets/entry.js"></script>')
        for name in ("manifest.webmanifest", "sw.js"):
            (self.root / name).write_bytes(b"fixture")
        self.report = Path("selection.json")
        self.target = Path("frontend/dist")

    @patch.object(assets, "sources", return_value={"group": "rust-origin"})
    def test_private_assembly_and_swapped_bytes(self, _source):
        assets.stage("rust", "build", self.report)
        data = json.loads(self.report.read_bytes())
        self.assertEqual(data["manifestSha256"], assets.fingerprint(assets.manifest(self.target)))
        (self.target / "index.html").write_text('<script src="/assets/entry.js"></script>old')
        with self.assertRaisesRegex(ValueError, "Resource mismatch"):
            assets.verify_files(data["files"], assets.manifest(self.target))
        self.assertEqual(data["files"], assets.manifest(self.root))
        with self.assertRaisesRegex(ValueError, "Existing original"):
            assets.stage("rust", "build", Path("next.json"))

    def test_damaged_compressed_file_or_link(self):
        self.raw.write_bytes(b"old")
        with self.assertRaises(subprocess.CalledProcessError):
            assets.manifest(self.root)
        self.raw.unlink()
        self.raw.symlink_to("../sw.js")
        with self.assertRaisesRegex(ValueError, "Linked resource"):
            assets.manifest(self.root)

    def test_missing_entry_is_rejected(self):
        self.raw.unlink()
        with self.assertRaisesRegex(ValueError, "Broken HTML"):
            assets.manifest(self.root)


if __name__ == "__main__":
    unittest.main()
