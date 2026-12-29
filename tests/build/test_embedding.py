from contextlib import contextmanager
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from scripts.build.artifacts import manifest
from scripts.build.common import write
from scripts.build.http_assets import verify_public


def probe():
    path = Path(__file__).resolve().parents[2] / "scripts/build-platform-probe.py"
    spec = importlib.util.spec_from_file_location("platform_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EmbeddingTests(unittest.TestCase):
    def test_packing_order_is_stable_without_changing_the_parent_seed(self):
        module = probe()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            web = root / "frontend/dist"
            web.mkdir(parents=True)
            (web / "index.html").write_text("fixture")
            argv = ["probe", str(root / "out"), "--source", str(root), "--service"]
            with (
                patch.object(module.sys, "argv", argv),
                patch.dict(module.os.environ, PYTHONHASHSEED="745"),
                patch.object(module.subprocess, "run", side_effect=OSError("probe stopped")) as run,
            ):
                with self.assertRaisesRegex(OSError, "probe stopped"):
                    module.main()
                run.assert_called_once()
                self.assertEqual(run.call_args.args[0][1:3], ["-m", "PyInstaller"])
                self.assertEqual(run.call_args.kwargs["env"]["PYTHONHASHSEED"], "1")
                self.assertEqual(module.os.environ["PYTHONHASHSEED"], "745")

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

    def test_release_smoke_covers_retained_files_and_hides_stamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = {
                "index.html": b"current",
                "sw.js": b"cache",
                "assets/old.js": b"retained",
                "assets/old.js.br": b"raw brotli",
                "assets/old.js.gz": b"raw gzip",
                "assets/new.css": b"new",
                "portable-release.json": b"not public",
            }
            for name, body in content.items():
                path = root / "dist" / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(body)
            receipt = root / "staged-assets.json"
            stamp = SimpleNamespace(status_code=404)
            expected = manifest(root / "dist")
            write(receipt, expected)
            fetched = []

            @contextmanager
            def respond(method, url, headers):
                self.assertEqual(method, "GET")
                coding = headers["Accept-Encoding"]
                name = (url[1:] or "index.html") + {"identity": "", "gzip": ".gz", "br": ".br"}[coding]
                fetched.append(name)
                yield SimpleNamespace(
                    status_code=200,
                    headers={} if coding == "identity" else {"content-encoding": coding},
                    iter_raw=lambda: iter([content[name]]),
                )

            def private(url):
                self.assertEqual(url, "/portable-release.json")
                return stamp

            client = SimpleNamespace(get=private, stream=respond)
            verify_public(client, receipt)
            self.assertCountEqual(fetched, content.keys() - {"portable-release.json"})
            stamp.status_code = 200
            with self.assertRaisesRegex(RuntimeError, "metadata is public"):
                verify_public(client, receipt)
            stamp.status_code = 404
            content["assets/old.js.br"] = b"stale"
            with self.assertRaisesRegex(RuntimeError, "HTTPS bytes"):
                verify_public(client, receipt)
            write(receipt, expected | {"sha256": "0" * 64})
            with self.assertRaisesRegex(RuntimeError, "manifest digest"):
                verify_public(client, receipt)
