import unittest

import package_check_018 as probe


class PackageGate(unittest.TestCase):
    def test_preflight_rejects_swapped_or_reused_inputs(self):
        run = "20261231T190000Z-" + "a" * 32
        inp = dict(dirty=True, run=run, commit="b" * 40, profile=probe.PROFILES["B"], snapshot="e" * 64)
        before = dict(inp, run=run.replace("a", "c"))
        reason = "\n".join(
            [
                "======== build-check ========",
                f"{inp['profile']} {inp['commit']} dirty {run}",
                "======== build-check-package ========",
                probe.MESSAGE,
                "check-package: exit 1",
            ]
        )
        probe.rejection("B", inp, before, reason)
        for wrong in (inp, dict(before, snapshot="a" * 64), dict(before, dirty=False)):
            with self.assertRaises(ValueError):
                probe.rejection("B", inp, wrong, reason)
        for wrong in ("", reason.replace(probe.MESSAGE, "unknown error"), reason + "\nOK"):
            with self.assertRaises(ValueError):
                probe.rejection("B", inp, before, wrong)
        with self.assertRaises(ValueError):
            probe.rejection("D", inp, before, reason)
