"""F21-116. Locate the read coordinator without accepting unrelated script URLs."""

import hashlib
from pathlib import Path
import tempfile
import unittest

from rust_diff import CheckFailed
from test_rust_order_seen import seen_asset


class SeenAssetTests(unittest.TestCase):
    def setUp(self):
        self.dist = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.assets = self.dist / "assets"
        self.assets.mkdir()
        self.workspace = self.assets / "SessionWorkspace-old_code.js"
        self.split = self.assets / "sessionPreferences-new-code.js"
        self.workspace.write_bytes(b"markSeen:async function(){}")

    def test_legacy_and_split_bind_exact_name_and_bytes(self):
        self.assertEqual(seen_asset(self.dist)["path"], "/assets/" + self.workspace.name)
        self.workspace.write_bytes(b"prefs.markSeen(row)")
        body = b"markSeen:async function(row){}"
        self.split.write_bytes(body)
        (self.assets / (self.split.name + ".br")).write_bytes(b"compressed")
        self.assertEqual(
            seen_asset(self.dist),
            {"path": "/assets/" + self.split.name, "sha256": hashlib.sha256(body).hexdigest()},
        )

    def test_broken_split_never_uses_a_workspace_match(self):
        self.split.write_bytes(b"unrelated")
        with self.assertRaisesRegex(CheckFailed, "missing read coordinator"):
            seen_asset(self.dist)
        self.split.unlink()
        self.split.symlink_to(self.workspace)
        with self.assertRaisesRegex(CheckFailed, "invalid preference asset"):
            seen_asset(self.dist)

    def test_multiple_generations_are_not_a_clean_dist(self):
        self.split.write_bytes(b"markSeen")
        (self.assets / "sessionPreferences-previous.js").write_bytes(b"markSeen")
        with self.assertRaisesRegex(CheckFailed, "ambiguous preference assets"):
            seen_asset(self.dist)
        self.split.unlink()
        self.workspace.unlink()
        with self.assertRaisesRegex(CheckFailed, "ambiguous preference assets"):
            seen_asset(self.dist)


if __name__ == "__main__":
    unittest.main()
