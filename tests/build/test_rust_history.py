"""A previous stamp is accepted only when its full contents have a reviewed source."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from scripts.build.artifacts import manifest
from scripts.build.common import digest
from scripts.build.release import check_shared_stamp


class StampTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.clean = Path(tmp.name) / "clean"
        self.previous = Path(tmp.name) / "export"
        (self.clean / "assets").mkdir(parents=True)
        self.asset = "chunk-12345678.js"
        self.revision = "a" * 40
        (self.clean / "index.html").write_text("<head></head>")
        (self.clean / "sw.js").write_text("fixture")
        chunk = self.clean / "assets" / self.asset
        chunk.write_bytes(b"example")
        shutil.copytree(self.clean, self.previous)
        index = self.previous / "index.html"
        index.write_text(f'<head><meta name="codex-rc-build" content="{self.revision}">\n</head>')
        self.entry = {"name": self.asset, "bytes": 7, "sha256": digest(chunk)}
        self.data = dict(
            format=1,
            commit=self.revision,
            previousCommit="b" * 40,
            previousIndexSha256="c" * 64,
            currentIndexSha256=digest(index),
            shared=[self.entry],
            retained=[],
            assetHistory=[],
        )

    def inspect(self, **changes):
        (self.previous / "portable-release.json").write_text(json.dumps(self.data | changes))
        return check_shared_stamp(self.previous, self.clean, self.revision)

    def test_verified_shared_stamp(self):
        self.assertEqual(self.inspect(), manifest(self.previous))

    def test_reject_inherited_sources_invalid_stamp_and_duplicate_names(self):
        for wrong in (
            dict(retained=[self.entry]),
            dict(shared=[]),
            dict(shared=[self.entry, self.entry]),
            dict(shared=[self.entry | {"bytes": 8}]),
            dict(previousCommit=self.revision),
            dict(assetHistory=[[self.asset]]),
            dict(commit="b" * 40),
            dict(format=True),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.inspect(**wrong)

    def test_reject_unaccounted_content_and_entrypoint(self):
        for name in ["index.html", "sw.js", "assets/" + self.asset]:
            with self.subTest(name=name):
                file = self.previous / name
                original = file.read_bytes()
                file.write_bytes(b"tampered")
                with self.assertRaises(ValueError):
                    self.inspect(currentIndexSha256=digest(self.previous / "index.html"))
                file.write_bytes(original)
        (self.previous / "extra").write_bytes(b"extra")
        with self.assertRaises(ValueError):
            self.inspect()
