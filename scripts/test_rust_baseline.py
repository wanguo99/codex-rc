"""BASE-01 invariants. Git history is checked separately on the full checkout."""

import subprocess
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
        for revs in (
            (baseline.INITIAL, self.first),
            (self.first,),
            (self.first, baseline.INITIAL, self.first),
            (self.first, baseline.MAIN),
        ):
            with patch.object(baseline, "git", return_value=" ".join(revs).encode()):
                with self.assertRaisesRegex(ValueError, "parents"):
                    baseline.validate_merge(self.merge, self.first)

    def test_protect_both_sources_and_follow_up_commits(self):
        parents = f"{self.first} {baseline.INITIAL}".encode()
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
            self.assertIn(baseline.INITIAL_REVIEW, run.call_args.args)

    def test_refresh_keeps_reviewed_ledger_through_the_017_parent(self):
        parents = f"{baseline.INITIAL_REVIEW} {baseline.REFRESH}".encode()
        for invalid in (parents.split()[0], b" ".join(reversed(parents.split())), parents + b" third"):
            with patch.object(baseline, "git", return_value=invalid):
                with self.assertRaisesRegex(ValueError, "refresh parents"):
                    baseline.validate_refresh()
        for index in range(3):
            with patch.object(
                baseline, "git", side_effect=[parents, b"", b""] + [b""] * index + [b"drift\n"]
            ):
                with self.assertRaisesRegex(ValueError, "drift"):
                    baseline.validate_refresh()
        with patch.object(baseline, "git", side_effect=[parents] + [b""] * 5) as run:
            baseline.validate_refresh()
            run.assert_has_calls(
                [
                    call("merge-base", "--is-ancestor", baseline.INITIAL_MERGE, baseline.INITIAL_REVIEW),
                    call("merge-base", "--is-ancestor", baseline.REFRESH_MERGE, "HEAD"),
                ]
            )
            self.assertIn("docs/progress/backend.jsonl", run.call_args_list[3].args)
            self.assertIn(baseline.REFRESH, run.call_args.args)
            self.assertIn(baseline.RULES_PARENT, run.call_args.args)

    def test_rules_parents_shared_files_and_rust_tree(self):
        parents = f"{baseline.RULES_PARENT} {baseline.MAIN}".encode()
        with patch.object(baseline, "git", return_value=b" ".join(reversed(parents.split()))):
            with self.assertRaisesRegex(ValueError, "017 parents"):
                baseline.validate_rules()
        for index in range(3):
            with patch.object(baseline, "git", side_effect=[parents, b"", b""] + [b""] * index + [b"drift"]):
                with self.assertRaisesRegex(ValueError, "drift"):
                    baseline.validate_rules()
        with patch.object(baseline, "git", side_effect=[parents] + [b""] * 5) as run:
            baseline.validate_rules()
            self.assertIn(baseline.MAIN, run.call_args.args)
            self.assertIn("HEAD", run.call_args.args)
            self.assertIn("rust", run.call_args_list[3].args)

    def test_tool_selection_follows_the_reviewed_lineage(self):
        with patch.object(baseline, "git") as run:
            with self.assertRaisesRegex(ValueError, "full commit"):
                baseline.tool_for("main")
            run.assert_not_called()
        with patch.object(baseline, "git", side_effect=[b"", baseline.REFRESH_MERGE.encode()]):
            self.assertEqual(baseline.tool_for(self.first), baseline.TOOL)
        with patch.object(baseline, "git", side_effect=[b"", self.first.encode(), b""]) as run:
            self.assertEqual(baseline.tool_for(self.first), baseline.INITIAL_TOOL)
            run.assert_called_with("merge-base", "--is-ancestor", self.first, baseline.INITIAL_REVIEW)
        # A side branch off the first merge does not acquire the first snapshot's receipts.
        with patch.object(
            baseline, "git", side_effect=[b"", self.first.encode(), subprocess.CalledProcessError(1, "git")]
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                baseline.tool_for(self.first)


if __name__ == "__main__":
    unittest.main()
