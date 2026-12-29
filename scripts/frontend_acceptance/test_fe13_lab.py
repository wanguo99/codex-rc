"""Acceptance inputs must fail closed when the lab diverges from its designated tree."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe13_lab import inputs, ledger, verify_projection


class LabSources(unittest.TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.lab / "frontend/src/main.ts"
        self.file.parent.mkdir(parents=True)
        self.file.write_bytes(b"ok")
        digest = hashlib.sha1(b"blob 2\0ok").hexdigest()
        self.mock = self.enterContext(patch("fe13_lab.git"))
        self.mock.return_value = f"100644 blob {digest}\trust-frontend/src/main.ts\0".encode()
        self.info = {"source": "rust-frontend", "checkout": "a" * 40}

    def check_web(self):
        verify_projection(self.lab, self.info)

    def test_exact_source_and_mode(self):
        self.check_web()
        self.mock.assert_called_once()
        self.assertEqual(self.mock.call_args.args[-1], "rust-frontend")
        self.file.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "Unexpected path"):
            self.check_web()

    def test_modified_or_additional_input(self):
        self.file.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "File changed"):
            self.check_web()
        self.file.write_bytes(b"ok")
        (self.file.parent / "extra.ts").touch()
        with self.assertRaisesRegex(ValueError, "Untracked input"):
            self.check_web()

    def test_cannot_replace_source_with_a_link(self):
        original = self.lab / "outside"
        self.file.rename(original)
        self.file.symlink_to(original)
        with self.assertRaisesRegex(ValueError, "Unexpected path"):
            self.check_web()

    def test_historical_rows_and_exact_revision(self):
        (self.lab / ".local").mkdir()
        (self.lab / ".local/fe13-history.jsonl").write_text('{"id":"W19-108"}\n')
        with self.assertRaisesRegex(ValueError, "Different historical cases"):
            ledger(self.lab)
        with self.assertRaisesRegex(ValueError, "Expected full commit"):
            inputs("HEAD", "origin")


if __name__ == "__main__":
    unittest.main()
