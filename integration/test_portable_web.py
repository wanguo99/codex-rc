"""Check staging, compressed siblings, entry provenance, and final browser confirmation."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from portable_web import LIVE, check_log, verify_switch
from scripts.build.common import digest


class Switch(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old, self.new, self.staged = [self.root / x for x in ("old", "new", "staged")]
        self.a, self.b = "a" * 40, "b" * 40
        for f, tag in ((self.old, "old"), (self.new, "new")):
            (f / "assets").mkdir(parents=True)
            (f / "index.html").write_text("<head>" + tag + "</head>")
            (f / "sw.js").write_text(tag)
        name = "SettingsDialog-12345678.js"
        self.menu = "assets/" + name
        (self.old / self.menu).write_bytes(b"js")
        (self.old / (self.menu + ".gz")).write_bytes(b"fixture bytes")
        shutil.copytree(self.new, self.staged)
        for suffix in ("", ".gz"):
            shutil.copyfile(self.old / (self.menu + suffix), self.staged / (self.menu + suffix))
        (self.staged / "index.html").write_text(
            '<head>new<meta name="codex-rc-build" content="' + self.b + '">\n</head>'
        )
        self.stamp = dict(
            format=1,
            commit=self.b,
            previousCommit=self.a,
            previousIndexSha256=digest(self.old / "index.html"),
            currentIndexSha256=digest(self.staged / "index.html"),
            retained=[dict(name=name, bytes=2, sha256=digest(self.old / self.menu))],
            shared=[],
        )
        (self.staged / "portable-release.json").write_text(json.dumps(self.stamp))

    def check(self):
        return verify_switch(self.old, self.new, self.staged, self.a, self.b)

    def test_wrong_hash_or_substituted_candidate(self):
        self.assertEqual(self.check()["extraCompressed"], 1)
        for key in ("commit", "previousCommit", "previousIndexSha256", "currentIndexSha256", "retained"):
            (self.staged / "portable-release.json").write_text(json.dumps(self.stamp | {key: []}))
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check()

    def test_copy_requires_exact_bytes_and_no_old_worker(self):
        for file in (self.menu, self.menu + ".gz", "sw.js", "other.js", "index.html"):
            dst = self.staged / file
            old = dst.read_bytes() if dst.exists() else None
            dst.write_bytes(b"replacement")
            with self.subTest(file=file), self.assertRaises(ValueError):
                self.check()
            if old is not None:
                dst.write_bytes(old)
            else:
                dst.unlink()

    def test_live_report_is_bound_to_single_browser_mode_and_pair(self):
        log = self.root / "web.log"
        s = f"PASS webkit touch {self.a} {self.b} {LIVE}\n"
        log.write_text(s)
        self.assertTrue(check_log(log, "webkit", "touch", self.a, self.b))
        self.assertFalse(check_log(log, "webkit", "desktop", self.a, self.b))
        self.assertFalse(check_log(log, "webkit", "touch", self.b, self.a))
        for tail in ("error", s):
            log.write_text(s + tail)
            self.assertFalse(check_log(log, "webkit", "touch", self.a, self.b))


if __name__ == "__main__":
    unittest.main()
