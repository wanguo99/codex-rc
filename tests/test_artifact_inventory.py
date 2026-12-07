import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "artifact_inventory", Path(__file__).parents[1] / "scripts/inspect-build-artifacts.py"
)
inventory_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(inventory_module)


class ArtifactInventoryTests(unittest.TestCase):
    def test_read_only_and_no_link_following(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            deps = root / "old-build.Ab1234/frontend/node_modules"
            deps.mkdir(parents=True)
            (deps / "package.js").write_bytes(b"12345")
            private = root / "state"
            private.mkdir()
            (private / "private.db").write_bytes(b"x" * 100)
            (deps / "linked").symlink_to(private, target_is_directory=True)
            (root / "alias-build.Ab1234").symlink_to(deps.parent.parent, target_is_directory=True)
            fake = root / "fake-build.Xy5678"
            fake.mkdir()
            (fake / "frontend").symlink_to(deps.parent, target_is_directory=True)
            before = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
            result = inventory_module.inventory(root)
            self.assertEqual(result["candidateBytes"], 5)
            self.assertEqual(len(result["candidates"]), 1)
            self.assertEqual(result["protectedEntries"], 3)
            self.assertTrue(result["readOnly"])
            self.assertEqual(before, sorted(str(p.relative_to(root)) for p in root.rglob("*")))
            self.assertEqual((private / "private.db").stat().st_size, 100)

    def test_refuses_link_root(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            link = root / "link"
            link.symlink_to(root, target_is_directory=True)
            with self.assertRaises(ValueError):
                inventory_module.inventory(link)


class ReleaseInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.releases = self.root / "releases"
        self.releases.mkdir()
        self.checkpoints = self.root / "state/release-checkpoints"
        self.checkpoints.mkdir(parents=True)
        self.names = [f"{i:012x}" for i in range(1, 9)]
        for index, name in enumerate(self.names):
            release = self.releases / name
            release.mkdir()
            ready = release / ".ready"
            ready.write_text(name + "0" * 28)
            os.utime(ready, (index + 1, index + 1))
            (release / "app").write_bytes(b"abcd")
        (self.root / "current").symlink_to(self.releases / self.names[0])
        (self.root / "previous").symlink_to(Path("releases") / self.names[1])
        (self.checkpoints / self.names[2]).mkdir()
        checkpoint = self.checkpoints / ("pre-" + self.names[3])
        checkpoint.mkdir()
        (checkpoint / "previous-release").write_text(str(self.releases / self.names[2]))
        (checkpoint / "active-release").write_text(self.names[3])

    def test_retains_current_rollback_checkpoint_recent_and_unknown(self):
        legacy = self.releases / "legacy-build"
        legacy.mkdir()
        (self.releases / "linked").symlink_to(self.root / "state", target_is_directory=True)
        private = self.root / "state/private.db"
        private.write_bytes(b"x" * 100)
        (self.releases / self.names[4] / "linked-file").symlink_to(private)
        before = sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))
        result = inventory_module.release_inventory(self.root)
        self.assertTrue(result["readOnly"])
        self.assertTrue(result["referencesVerified"])
        self.assertEqual(
            {v["path"] for v in result["candidates"]},
            {f"releases/{self.names[4]}", f"releases/{self.names[5]}"},
        )
        self.assertEqual(result["candidateBytes"], 88)
        reasons = {v["name"]: v["reasons"] for v in result["protected"]}
        self.assertIn("current", reasons[self.names[0]])
        self.assertIn("previous", reasons[self.names[1]])
        self.assertIn("checkpoint", reasons[self.names[2]])
        self.assertIn("checkpoint", reasons[self.names[3]])
        self.assertIn("recent", reasons[self.names[6]])
        self.assertIn("unknown-or-legacy", reasons["legacy-build"])
        self.assertIn("unknown-or-legacy", reasons["linked"])
        self.assertEqual(before, sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*")))
        self.assertEqual(private.read_bytes(), b"x" * 100)

    def test_invalid_checkpoint_or_current_protects_all(self):
        checkpoint = self.checkpoints / ("pre-" + self.names[3])
        pointer = checkpoint / "previous-release"
        pointer.write_text("/outside/release")
        result = inventory_module.release_inventory(self.root)
        self.assertFalse(result["referencesVerified"])
        self.assertEqual(result["candidates"], [])
        pointer.unlink()
        pointer.symlink_to(self.releases / self.names[2] / ".ready")
        self.assertEqual(inventory_module.release_inventory(self.root)["candidates"], [])
        pointer.unlink()
        pointer.write_text(self.names[2])
        (self.root / "current").unlink()
        self.assertFalse(inventory_module.release_inventory(self.root)["referencesVerified"])

    def test_unready_and_explicit_protection(self):
        (self.releases / self.names[4] / ".ready").write_text("invalid")
        result = inventory_module.release_inventory(self.root, 0, (self.names[5],))
        self.assertTrue(result["referencesVerified"])
        reasons = {v["name"]: v["reasons"] for v in result["protected"]}
        self.assertIn("not-ready", reasons[self.names[4]])
        self.assertIn("operator-protected", reasons[self.names[5]])
        self.assertEqual(len(result["candidates"]), 2)
        result = inventory_module.release_inventory(self.root, 0, ("unknown",))
        self.assertFalse(result["referencesVerified"])
        self.assertEqual(result["candidates"], [])

    def test_symlink_checkpoint_directory_blocks_preview(self):
        self.checkpoints.rename(self.root / "old-checkpoints")
        self.checkpoints.symlink_to(self.root / "old-checkpoints")
        result = inventory_module.release_inventory(self.root)
        self.assertFalse(result["referencesVerified"])
        self.assertEqual(result["candidates"], [])
