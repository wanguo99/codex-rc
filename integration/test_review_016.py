"""Check the guard and independent serial contract before comparing Web versions."""

import unittest

from batch import ROOT, git
import review_016 as r


class Recovery(unittest.TestCase):
    def test_inputs(self):
        changed = []
        for name in r.HASHES:
            data = git(ROOT, "show", r.FRONT + ":" + r.PREFIX + name)
            if not name.startswith(r.ENTRY):
                self.assertEqual(data, git(ROOT, "show", r.PREVIOUS + ":" + r.PREFIX + name))
            with self.assertRaises(ValueError):
                r.fixture(name, data + b" ", "B")
            self.assertEqual(r.fixture(name, data, "B"), data)
            newer = r.fixture(name, data, "D")
            if newer != data:
                changed.append(name)
                if name.endswith(".py"):
                    compile(newer, name, "exec")
                    self.assertIn(b'== "unknown" and not actual["reviewed"]', newer)
                    self.assertIn(b"required=True", newer)
                else:
                    for entry in r.CHECKS:
                        self.assertIn(entry.encode(), newer)
                    self.assertIn(b"await send(page, activate, a, true)", newer)
                    self.assertIn(b"!(await denial.count())", newer)
        self.assertCountEqual(changed, [r.ENTRY + ".py", r.ENTRY + ".mjs"])

    def test_trace(self):
        row = dict(case="reconcile", passed=True, checks=["setup", *r.CHECKS])
        r.verify_result(row)
        r.verify_result(row | dict(checks=r.CHECKS[:5], passed=False))
        for values, passed in [
            (r.CHECKS[1:], True),
            (r.CHECKS[:-1], True),
            (r.CHECKS[::-1], False),
            (r.CHECKS * 2, True),
        ]:
            with self.assertRaises(ValueError):
                r.verify_result(row | dict(checks=values, passed=passed))
