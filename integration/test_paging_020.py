"""Exercise the constrained handoff and reject partial pagination."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import paging_020 as paging


class Handoff(unittest.TestCase):
    def test_source(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            path = root / paging.PATH
            path.parent.mkdir(parents=True)
            for f in (path, path.with_suffix(".py")):
                f.write_bytes(
                    paging.git(
                        paging.ROOT,
                        "show",
                        paging.read_pins(paging.PINS)[paging.FE] + ":" + str(f.relative_to(root)),
                    )
                )
            for cases, g in [(["history"], "B"), (["clients", "history"], "C")]:
                with self.assertRaises(ValueError):
                    paging.install(root, cases, g)
            paging.install(root, ["clients", "history"], "D")
            self.assertEqual(paging.digest(path), paging.AFTER)
            with self.assertRaises(ValueError):
                paging.install(root, ["clients", "history"], "D")

    def test_outcome(self):
        self.assertTrue(paging.assess(dict(case="history", checks=paging.STEPS), None))
        for checks in (paging.STEPS[:-1], paging.STEPS[::-1], [], paging.STEPS * 2):
            self.assertFalse(paging.assess(dict(case="history", checks=checks), None))
