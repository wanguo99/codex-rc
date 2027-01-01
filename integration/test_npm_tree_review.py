"""A successful second run cannot excuse differences in the failed package inputs."""

from unittest import TestCase

from npm_tree_review import ROOT, checked, compare


class TreeTests(TestCase):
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
