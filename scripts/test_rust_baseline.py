"""BASE-01 invariants. Git history is checked separately on the full checkout."""

import unittest
from unittest.mock import patch, call

import rust_baseline as baseline


class Baseline(unittest.TestCase):
    first = "1" * 40
    merge = "2" * 40

    def test_invalid_commit_before_git(self):
        for value in ("", "main", "a" * 39, self.first.upper() + "0", "g" * 40):
            with self.subTest(value=value), patch.object(baseline, "git") as run:
                with self.assertRaisesRegex(ValueError, "full commit"):
                    baseline.validate_merge(value, self.first)
                run.assert_not_called()

    def test_parent_order_and_arity(self):
        for revs in ((baseline.MAIN, self.first), (self.first,), (self.first, baseline.MAIN, self.first)):
            with patch.object(baseline, "git", return_value=" ".join(revs).encode()):
                with self.assertRaisesRegex(ValueError, "parents"):
                    baseline.validate_merge(self.merge, self.first)

    def test_protect_both_sources_and_follow_up_commits(self):
        parents = f"{self.first} {baseline.MAIN}".encode()
        for index in range(4):
            replies = [parents, b"", b""] + [b""] * index + [b"unexpected-file\n"]
            with patch.object(baseline, "git", side_effect=replies) as run:
                with self.assertRaisesRegex(ValueError, "unexpected-file"):
                    baseline.validate_merge(self.merge, self.first)
                run.assert_has_calls(
                    [
                        call("merge-base", "--is-ancestor", baseline.BACKEND, self.first),
                        call("merge-base", "--is-ancestor", self.merge, "HEAD"),
                    ]
                )
        with patch.object(baseline, "git", side_effect=[parents] + [b""] * 6) as run:
            baseline.validate_merge(self.merge, self.first)
            self.assertIn("docs/product-inventory", run.call_args.args)
            self.assertIn("HEAD", run.call_args.args)


if __name__ == "__main__":
    unittest.main()
