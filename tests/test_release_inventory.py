import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace

inventory = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/inventory-linux-candidate.py"))[
    "inventory"
]


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.archive = SimpleNamespace(
            toc={
                "web/assets/pele-license.txt": ("x",),
                "web/assets/previous.js": ("x",),
                "web/assets/current.js": ("x",),
                "web/assets/font.woff2": ("x",),
                "pillow.libs/libjpeg.so": ("b",),
                "pkg.dist-info/licenses/NOTICE": ("x",),
            },
            extract=lambda name: b"notice" if name.endswith(".txt") else name.encode(),
            open_embedded_archive=lambda name: SimpleNamespace(toc={"example.submodule": None}),
        )

    def test_native_fonts_notices_and_retained_code(self):
        report = inventory(self.archive, b"notice")
        self.assertEqual(report["pythonModules"], ["example.submodule"])
        self.assertEqual(list(report["native"]), ["pillow.libs/libjpeg.so"])
        self.assertEqual(list(report["fonts"]), ["web/assets/font.woff2"])
        self.assertEqual(len(report["notices"]), 2)
        self.assertEqual(len(report["webCode"]), 2)
        self.assertNotEqual(*report["webCode"].values())

    def test_missing_or_changed_notice_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "notice"):
            inventory(self.archive, b"changed")
        del self.archive.toc["web/assets/pele-license.txt"]
        with self.assertRaisesRegex(ValueError, "notice"):
            inventory(self.archive, b"notice")

    def test_unexpected_bundle_layout_is_rejected(self):
        del self.archive.toc["pillow.libs/libjpeg.so"]
        with self.assertRaisesRegex(ValueError, "structure"):
            inventory(self.archive, b"notice")
