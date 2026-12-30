"""Keep the 015 business conditions for both services."""

import unittest

import selection_015 as sel
from batch import ROOT, git


class Selection(unittest.TestCase):
    def test_d_changes_only_fixture(self):
        changes = {}
        for name in sel.HASHES:
            raw = git(ROOT, "show", sel.FRONT + ":" + sel.PREFIX + name)
            with self.assertRaises(ValueError):
                sel.instrument(name, raw + b"\n")
            value = sel.instrument(name, raw)
            if name.endswith(".py"):
                compile(value, name, "exec")
            if raw.decode() != value:
                changes[name] = value
        self.assertEqual(
            set(changes),
            {
                "fe13_plan_refusal_pair.py",
                "fe13_plan_refusal_pair.mjs",
                "status_unavailable_pair.py",
                "status_controls_pair.mjs",
                "fe13_status_unavailable_pair.mjs",
            },
        )
        for name, checks in {
            "fe13_plan_refusal_pair.py": ("not host.calls", "self.verify_reads()", "required=True"),
            "fe13_plan_refusal_pair.mjs": (
                "receipt.state === 'rejected'",
                "!writes.includes",
                "!response.headers()['x-rc-stub']",
            ),
            "fe13_status_unavailable_pair.mjs": (
                "failed.status(), 503",
                "TARGET_READ_UNAVAILABLE",
                "!s.writesOnly().length",
            ),
            "status_controls_pair.mjs": ("usage.items.length === 1", "!limits.headers()['x-rc-stub']"),
        }.items():
            for check in checks:
                self.assertIn(check, changes[name])

    def test_unique_replacement(self):
        for string in ("none", "x x"):
            with self.assertRaises(ValueError):
                sel.change(string, "x", "y")
