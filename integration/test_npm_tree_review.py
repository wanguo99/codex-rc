"""A successful second run cannot excuse differences in the failed package inputs."""

from contextlib import redirect_stdout
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch

from npm_tree_review import ROOT, checked, compare, main


class TreeTests(TestCase):
    def test_mismatch_keeps_both_receipts_and_exits_nonzero(self):
        for matched, status in ((True, 0), (False, 1), (1, 1)):
            result = dict(matched=matched, runs=[dict(exit=2), dict(exit=0)])
            with patch("npm_tree_review.review", return_value=result), redirect_stdout(StringIO()) as buf:
                self.assertEqual(main(ROOT), status)
                self.assertEqual(json.loads(buf.getvalue()), result)

    def test_mixed_sources(self):
        first, retry = checked(ROOT / "docs/acceptance/018/engineering.json")["groups"]["B"][1:]
        compare([first, retry])
        for field in (
            "locks",
            "snapshot",
            "image",
            "baseImage",
            "binarySha256",
            "frontendSha256",
            "versions",
            "profile",
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare([first, dict(retry, **{field: "missing"})])
        self.assertRaises(ValueError, compare, [first, dict(retry, run=first["run"])])
        self.assertRaises(ValueError, compare, [retry, first])
