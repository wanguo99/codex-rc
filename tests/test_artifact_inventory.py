import importlib.util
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
