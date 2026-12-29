import importlib.util
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest


def probe():
    path = Path(__file__).resolve().parents[2] / "scripts/build-platform-probe.py"
    spec = importlib.util.spec_from_file_location("platform_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EmbeddingTests(unittest.TestCase):
    def test_file_list_and_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = {"web/index.html": b"hello"}
            archive = SimpleNamespace(toc=data, extract=data.__getitem__)
            check = probe().verify_web
            with self.assertRaisesRegex(RuntimeError, "file list"):
                check(archive, root)
            (root / "index.html").write_bytes(b"hello")
            self.assertEqual(check(archive, root), 1)
            data["web/index.html"] = b"stale"
            with self.assertRaisesRegex(RuntimeError, "Incorrect"):
                check(archive, root)
