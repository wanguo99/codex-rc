"""Reject stale visible receipts, invalid model commands and skipped identity checks."""

import shutil
import subprocess
import unittest

from batch import BE, ROOT, git
import service_018_import as migration
import service_018_ui as ui


class UiTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_bound_browser_and_legacy_input(self):
        for script in (migration.BROWSER, ui.SCRIPT):
            subprocess.run(["node", "--input-type=module", "--check"], input=script.encode(), check=True)
        pins, _ = ui.reviewed(("import_recovery",))
        raw = git(ROOT, "show", pins[BE] + ":scripts/test_rust_import_recovery.py")
        code = migration.driver(raw)
        compile(code, "<legacy-import>", "exec")
        self.assertIn('manual["operationId"]==result.decode()', code)
        self.assertIn("and len(host.auth) == 2", code)
        self.assertIn('check(len(host.auth) == 3, "one H020 authentication")', code)
        self.assertIn("manual.status()===202", migration.BROWSER)
        self.assertIn("await row.locator('.device-state[data-state=online]').waitFor()", migration.BROWSER)
        with self.assertRaises(ValueError):
            migration.driver(raw + b" ")

    def test_batch_requires_error_lock_and_recovery(self):
        row = dict(step=5, errors=0, reads=2, writes=1, locked=1, exact=1, stale=0, receipts=0, generic=0)
        self.assertTrue(ui.check("batch", row))
        for bad in [
            dict(step=4),
            dict(reads=1),
            dict(writes=2),
            dict(locked=0),
            dict(exact=0),
            dict(stale=1),
            dict(receipts=1),
            dict(generic=1),
            dict(errors=1),
        ]:
            self.assertFalse(ui.check("batch", row | bad))
        with self.assertRaises(ValueError):
            ui.check("batch", row | dict(url=0))
        with self.assertRaises(ValueError):
            ui.check("batch", row | dict(writes=True))

    def test_catalog_requires_positive_and_negative_controls(self):
        for case in ("create", "create-invalid", "valid", "invalid"):
            valid = int(case in ("create", "valid"))
            row = dict(
                step=5,
                errors=0,
                reads=1,
                writes=valid,
                badWrites=0,
                blankWrites=0,
                validWrites=valid,
                enabled=valid,
                invalid=0,
                fallback=1,
            )
            self.assertTrue(ui.check(case, row))
            for bad in [dict(invalid=1), dict(fallback=0), dict(writes=2), dict(timeout=1)]:
                self.assertFalse(ui.check(case, row | bad))
            self.assertFalse(ui.check(case, row | dict(badWrites=1)))
            self.assertFalse(ui.check(case, row | dict(blankWrites=1)))


if __name__ == "__main__":
    unittest.main()
