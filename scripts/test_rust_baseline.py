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
        replies = []
        for parent, source in (
            (baseline.RULES_PARENT, baseline.RULES),
            (baseline.MAIN_PARENT, baseline.MAIN),
            (baseline.LATEST_PARENT, baseline.LATEST),
        ):
            with patch.object(baseline, "git", side_effect=replies + [f"{source} {parent}".encode()]):
                with self.assertRaisesRegex(ValueError, "parents"):
                    baseline.validate_rules()
            replies.extend([f"{parent} {source}".encode(), b"", b""])
            for _ in range(3):
                with patch.object(baseline, "git", side_effect=replies + [b"drift"]):
                    with self.assertRaisesRegex(ValueError, "drift"):
                        baseline.validate_rules()
                replies.append(b"")
        with patch.object(baseline, "git", side_effect=replies) as run:
            baseline.validate_rules()
            self.assertIn(baseline.RULES, run.call_args_list[5].args)
            self.assertIn(baseline.MAIN_PARENT, run.call_args_list[5].args)
            self.assertIn(baseline.MAIN, run.call_args_list[11].args)
            self.assertIn(baseline.LATEST_PARENT, run.call_args_list[11].args)
            self.assertIn(baseline.LATEST, run.call_args.args)
            self.assertIn("HEAD", run.call_args.args)
            self.assertIn("rust", run.call_args_list[3].args)
            self.assertIn("rust", run.call_args_list[9].args)
            self.assertIn("rust", run.call_args_list[15].args)
            self.assertIn("docs/progress/backend.jsonl", run.call_args_list[15].args)
            self.assertIn("docs/api-v2.json", run.call_args.args)
            run.assert_has_calls(
                [
                    call("merge-base", "--is-ancestor", baseline.MAIN_MERGE, baseline.LATEST_PARENT),
                    call("merge-base", "--is-ancestor", baseline.LATEST_MERGE, "HEAD"),
                ]
            )

    def test_latest_catalog_cannot_skip_the_019_base(self):
        with patch.object(baseline, "git", return_value=baseline.RULES.encode()):
            with self.assertRaisesRegex(ValueError, "catalog base"):
                baseline.catalog_record(baseline.MAIN, baseline.LATEST_PARENT, baseline.LATEST)

    def test_catalog_rejects_skipping_the_rules_merge_base(self):
        with patch.object(baseline, "git", return_value=baseline.REFRESH.encode()):
            with self.assertRaisesRegex(ValueError, "catalog base"):
                baseline.catalog_record(baseline.RULES, baseline.MAIN_PARENT, baseline.MAIN)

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
