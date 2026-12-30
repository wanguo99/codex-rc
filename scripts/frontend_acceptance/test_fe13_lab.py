"""Acceptance inputs must fail closed when the lab diverges from its designated tree."""

import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe13_lab import PAIRS, inputs, ledger, run, verify_projection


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


class LabPairs(unittest.TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(TemporaryDirectory()))
        (self.lab / ".local").mkdir()
        self.verify = self.enterContext(patch("fe13_lab.verify", return_value={"group": "B"}))
        self.launch = self.enterContext(patch("fe13_lab.subprocess.run"))

    def test_isolated_supplemental_probes(self):
        for suite, script, extra in (
            ("blank", "fe13_blank_pair.py", ["--case", "rendered", "--narrow"]),
            ("blank", "fe13_blank_pair.py", ["--cancel-reload", "--hold-limits", "--reload-ms", "4000"]),
            ("blank", "fe13_blank_pair.py", ["--cancel-reload", "--hold-limits-body", "--reload-ms", "950"]),
            ("peer-settings", "fe13_peer_settings.py", ["--narrow"]),
            ("preferences", "fe13_preference_pair.py", ["--narrow"]),
            ("status", "fe13_status_pair.py", ["--narrow"]),
            ("status-unavailable", "fe13_status_unavailable_pair.py", ["--narrow"]),
            ("settings-focus", "fe13_settings_focus_pair.py", ["--narrow"]),
            ("plan-refusal", "fe13_plan_refusal_pair.py", ["--narrow"]),
            ("plan-keyboard", "fe13_plan_keyboard_pair.py", []),
            ("receipt-guard", "fe13_receipt_guard_pair.py", ["--narrow"]),
            ("lifecycle", "fe13_lifecycle_pair.py", ["--case", "round", "--narrow"]),
            ("lifecycle", "fe13_lifecycle_pair.py", ["--case", "rejected"]),
            ("binding", "fe13_binding_pair.py", ["--case", "config"]),
            ("binding-exit", "fe13_binding_exit.py", ["--menu", "automatic", "--narrow"]),
            ("account-change", "fe13_account_change_pair.py", ["--narrow"]),
            ("reads", "fe13_reads_pair.py", ["--narrow"]),
            ("goal-scope", "fe13_goal_scope_pair.py", ["--case", "preview", "--narrow"]),
            ("goal-scope", "fe13_goal_scope_pair.py", ["--case", "details", "--summary"]),
            ("quota-navigation", "fe13_quota_navigation_pair.py", ["--case", "reconnect", "--narrow"]),
            ("upload-expiry", "fe13_upload_expiry_pair.py", ["--case", "transfer"]),
            ("order-slots", "fe13_order_slots.py", []),
            ("order-seen", "fe13_order_seen.py", ["--narrow"]),
            ("upload-catalog", "fe13_upload_catalog_pair.py", ["--case", "changed", "--action", "picker"]),
        ):
            with self.subTest(suite=suite):
                self.launch.reset_mock()
                self.verify.reset_mock()
                self.assertEqual(run(self.lab, suite, extra), {"group": "B"})
                self.launch.assert_called_once()
                args, kwargs = self.launch.call_args
                self.assertEqual(
                    args[0], [sys.executable, "-B", "scripts/frontend_acceptance/" + script, *extra]
                )
                self.assertEqual(kwargs["cwd"], self.lab)
                self.assertTrue(kwargs["check"])
                self.assertEqual(kwargs["env"]["TMPDIR"], str(self.lab / ".local/tmp"))
                self.assertEqual(self.verify.call_count, 2)

    def test_pairs_cannot_change_backend(self):
        for suite in PAIRS:
            with self.subTest(suite=suite), self.assertRaisesRegex(ValueError, "Python only"):
                run(self.lab, suite, ["--rust=other"])
        self.launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
