"""Cross-batch substitutions must not create evidence or promote a targeted run."""

import unittest

from batch import ROOT, read_pins
from review_origins import verify
from verify_matrix import checked


class OriginTests(unittest.TestCase):
    def inputs(self, number):
        path = ROOT / "docs/acceptance" / number
        pins = read_pins(ROOT / f"integration/batches/{number}.json")
        return (
            number,
            pins,
            checked(path / "versions.json"),
            checked(path / "freeze.json"),
            checked(path / ("reading.json" if number == "020" else "matrix.json")),
        )

    def test_wrong_source_origin_and_partial(self):
        for number, change in [
            ("023", lambda v, m: m.update(partial=False)),
            ("020", lambda v, m: m["groups"].update(A=m["groups"]["B"])),
            ("020", lambda v, m: m["pins"].update(main="0" * 40)),
            ("022", lambda v, m: m["sources"]["frontend"].update(tree="0" * 40)),
            ("017", lambda v, m: v["branches"]["main"].update(rootTree="1" * 40)),
            ("019", lambda v, m: m["groups"]["C"].update(profile=m["groups"]["A"]["profile"])),
            ("018", lambda v, m: m["groups"]["A"].update(run=m["groups"]["B"]["run"])),
            ("021", lambda v, m: m["groups"]["D"].update(binarySha256="")),
        ]:
            with self.subTest(number=number):
                args = self.inputs(number)
                change(args[2], args[-1])
                with self.assertRaises(ValueError):
                    verify(*args, set())

    def test_requires_full_freeze(self):
        args = self.inputs("018")
        del args[3]["snapshot"]
        with self.assertRaises(ValueError):
            verify(*args, set())

    def test_no_double_credit(self):
        seen = set()
        verify(*self.inputs("020"), seen)
        with self.assertRaises(ValueError):
            verify(*self.inputs("020"), seen)
        self.assertEqual(len(seen), 2)
