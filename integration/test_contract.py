"""Reject early success markers, identity changes and unreviewed Rust expectations."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from current_contract import HASHES, select_current
from paired import summarize


class Current(unittest.TestCase):
    def test_original_and_adapted_scripts_remain_separate(self):
        cases = ["clients", "current-order-settings"]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            js = root / "scripts/frontend_acceptance/fe11_preferences_pair.mjs"
            js.parent.mkdir(parents=True)
            original = b"const rust = mode === 'rust'\nassert(response)"
            js.write_bytes(original)
            select_current(root, cases, "B")
            self.assertEqual(js.read_bytes(), original)
            with self.assertRaisesRegex(ValueError, "Separate"):
                select_current(root, cases + ["order-settings"], "C")
            with self.assertRaisesRegex(ValueError, "Review"):
                select_current(root, cases, "C")
            with patch.dict(HASHES, fe11_preferences_pair=sha256(original).hexdigest()):
                select_current(root, cases, "D")
                self.assertIn(b"mode !== 'rust'", js.read_bytes())
                self.assertTrue(js.read_bytes().endswith(b"assert(response)"))
                with self.assertRaisesRegex(ValueError, "Review"):
                    select_current(root, cases, "D")

    def test_saved_preferences_require_both_specific_revision_and_scope(self):
        data = dict(engine="webkit", backend="rust", publicFiles=12)
        for case, expected in (
            ("current-order-settings", "FE11.H114.saved"),
            ("current-appearance-settings", "FE11.H016.saved"),
        ):

            def accepts(*names):
                raw = data | dict(checks=[dict(id=key) for key in names])
                return summarize(raw, 0, "webkit", "D", case, 12)["passed"]

            self.assertFalse(accepts("FE3.account.scope"))
            self.assertFalse(accepts(expected))
            self.assertFalse(accepts(expected, "FE3.account.scope", "FE11.H016.gap"))
            self.assertTrue(accepts(expected, "FE3.account.scope"))


if __name__ == "__main__":
    unittest.main()
