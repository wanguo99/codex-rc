"""Keep mock transport and the expanded frame cases distinct."""

import unittest

import upload_controls as uc
from upload_controls_review import duplicate


class Controls(unittest.TestCase):
    def test_requires_exact_read_sequence(self):
        raw = (
            "not ok 7 - "
            + uc.TITLE
            + """
  code: 'ERR_ASSERTION'
  expected:
    0: 'GET'
  actual:
    0: 'GET'
    1: 'GET'
  operator: 'deepStrictEqual'
  ...
"""
        )
        self.assertEqual(duplicate(raw, 7)["observed"], ["GET", "GET"])
        for fake in (
            raw.replace("1: 'GET'", "1: 'POST offer.txt'"),
            raw + raw,
            raw.replace("before", "cancel"),
        ):
            with self.assertRaises(ValueError):
                duplicate(fake, 7)
        with self.assertRaises(ValueError):
            duplicate(raw, 9)

    def test_generated_frames_required_and_no_skips(self):
        cases = ["fixed"] * 4 + [
            "stop obsolete frame before dispatch on " + v
            for v in ("teardown", "identity", "epoch", "target", "authorization", "catalog")
        ]
        data = "".join(f"ok {i} - {name}\n" for i, name in enumerate(cases, 1))
        data += "# tests 10\n# pass 10\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        self.assertEqual(uc.counts(data, 0, uc.FRAME)["tests"], 10)
        for s in (
            data.replace("catalog", "other"),
            data.replace("pass 10", "pass 9").replace("skipped 0", "skipped 1"),
            data.replace("tests 10", "tests 4"),
            data.replace("ok 6 -", "ok 7 -"),
        ):
            with self.assertRaises(ValueError):
                uc.counts(s, 0, uc.FRAME)
        with self.assertRaises(ValueError):
            uc.counts(data, 0, uc.UPLOAD)


if __name__ == "__main__":
    unittest.main()
