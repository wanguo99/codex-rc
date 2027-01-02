"""The joint replay must keep the failed run, the reference and the diagnostic apart."""

from argparse import Namespace
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import joint


class Joint(unittest.TestCase):
    def test_declared_scenarios(self):
        count = Counter(k for spec in joint.SUITES.values() for k in spec.cases)
        self.assertEqual(count, Counter(joint.CASES.keys() - {"clients"}))
        self.assertEqual(len(count), 184)
        self.assertEqual(len(joint.SUITES), 43)
        self.assertEqual(sum(len(s.scope()) for s in joint.SUITES.values()), 4250)
        self.assertEqual(sum(sum(k[1] != "clients" for k in s.scope()) for s in joint.SUITES.values()), 3674)
        for spec in joint.SUITES.values():
            self.assertTrue(set(spec.groups) <= set("ABCD"))
            self.assertTrue(set(spec.engines) <= set(joint.ENGINES))
            self.assertTrue(set(spec.views) <= set(joint.BOTH))
            self.assertEqual(
                len(spec.scope()),
                len(spec.groups) * len(spec.engines) * len(spec.views) * (len(spec.cases) + 1),
            )
            if any(name.startswith("registry-") for name in spec.cases):
                self.assertEqual(spec.views, joint.DESKTOP)

    def test_applicable_groups(self):
        for key, expected in {
            "early": "A",
            "former-return": "AB",
            "account-reference": "AC",
            "dismiss": "BD",
            "ranks-retired": "CD",
            "strict-return": "CD",
        }.items():
            self.assertEqual(joint.SUITES[key].groups, expected)
        for key in ("draft-loss", "goal-input", "priority", "goal-flows"):
            self.assertEqual(joint.SUITES[key].groups, "ABCD")
            self.assertEqual(joint.SUITES[key].views, joint.BOTH)
            self.assertEqual(joint.SUITES[key].engines, joint.ENGINES)

    def test_first_failure_preserved_without_stopping_independent_checks(self):
        with TemporaryDirectory() as parent, patch("joint.run", side_effect=[1, 0]) as run:
            args = Namespace(
                group="C",
                publish=None,
                private=Path(parent) / "private",
                matrix=Path(parent) / "matrix",
                browsers=Path(parent) / "cache",
            )
            jobs = joint.selection(["draft-loss", "goal-input"])
            with redirect_stdout(StringIO()):
                self.assertEqual(joint.execute(args, jobs), 1)
            self.assertEqual(
                [c.args[0].output.name for c in run.call_args_list], ["draft-loss-C", "goal-input-C"]
            )
            (args.private / "goal-input-C").mkdir()
            with self.assertRaisesRegex(ValueError, "Keep first"):
                joint.execute(args, jobs)
            with self.assertRaisesRegex(ValueError, "applicable"):
                joint.execute(args, joint.selection(["early"]))
            with self.assertRaisesRegex(ValueError, "distinct"):
                joint.selection(["priority", "priority"])
            self.assertEqual(run.call_count, 2)

    def test_private_output(self):
        args = Namespace(group="B", publish=None, private=joint.ROOT, matrix=joint.ROOT / "assembled")
        with self.assertRaisesRegex(ValueError, "private scratch"):
            joint.execute(args, joint.selection(["draft-loss"]))

    def test_no_partial_group_export(self):
        with self.assertRaisesRegex(ValueError, "every applicable group"):
            joint.export(Namespace(group="D"), joint.selection(["goal-edits"]), None, None)
