"""Keep the four new lazy entries separate from unchanged dialogs and unexecuted test plans."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from batch import FE
import feature_delta as delta
import feature_delta_entries as entries
import feature_delta_sources as sources
from test_feature_delta import pins, table


class LazyEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before, cls.after = pins("008"), pins("009")
        cls.old, cls.new = cls.before[FE], cls.after[FE]
        cls.book = delta.Book(cls.after)
        cls.changes = sources.changes(cls.old, cls.new)

    def test_008_to_009_only(self):
        with TemporaryDirectory() as root:
            target = Path(root) / "report"
            result = delta.report(self.before, self.after, target)
            self.assertEqual(set(self.changes), {entries.MENU, entries.VITE})
            self.assertFalse(result["runtime"])
            self.assertEqual(result["manualRetry"]["cache"], ["v3", "v4"])
            self.assertEqual(len(result["manualRetry"]["retained"]), 10)
            self.assertEqual(result["counts"]["features"], {"精确关联": 5, "保守复验": 35})
            self.assertEqual(result["counts"]["interactions"], {"精确关联": 4, "保守复验": 102})
            self.assertEqual(result["counts"]["anchors"], {"同文件": 10})
            lazy = {r["模块"]: r["W"] for r in table(target, "lazy")}
            self.assertEqual(
                lazy,
                dict(
                    SshTerminal="W23-008",
                    QuotaDetailsDialog="W20-047",
                    HistorySearchPanel="W12-019",
                    ModelPermissionsDialog="W20-046",
                ),
            )
            self.assertEqual([r["编号"] for r in table(target, "titles")], ["W23-008"])
            self.assertEqual(
                {r["W"] for r in table(target, "interactions") if r["范围"] == delta.EXACT},
                set(lazy.values()),
            )
            owners = {r["F"] for r in table(target, "features") if r["范围"] == delta.EXACT}
            self.assertEqual(owners, {"F20-002", "F16-028", "F19-003", "F19-028", "F09-059"})
            ops = {r["操作"]: r for r in table(target, "operations")}
            self.assertEqual(ops["P02"]["范围"], "精确W直连")
            self.assertEqual(ops["H090"]["范围"], "精确F声明")
            self.assertEqual(ops["T00"]["范围"], "精确W前置")
            self.assertNotIn("/assets/", ops["P02"]["传输"])

    def test_historical_tests_use_explicit_test_commit_and_keep_both_product_versions(self):
        rows = sources.ledger_rows(self.new, self.changes, self.book.ledger)
        self.assertEqual(len(rows), 20)
        self.assertEqual({r[3][:8] for r in rows}, {"0a2e3791", "026708b9"})
        self.assertEqual(len({r[0] for r in rows}), 10)
        self.assertTrue(all(r[-1][-1].startswith("testCommit=dc633a97") for r in rows))

    def test_different_loaders_or_incomplete_controls_stop_the_manual_classification(self):
        for path, before, after in (
            (entries.MENU, "['QuotaDetailsDialog', '账户额度']", "['QuotaDetailsDialog', 'other']"),
            (entries.MENU, "['TaskProgress', '工作计划']", "['other', '工作计划']"),
            (entries.VITE, "'static-preloads-v4'", "'static-preloads-v3'"),
            (entries.VITE, "'HistorySearchPanel',", "'other',"),
            (entries.TERMINAL, "import('./SshTerminal.vue')", "import('./other.vue')"),
        ):

            def changed(commit, name):
                text = sources.content(commit, name)
                return text.replace(before, after) if commit == self.new and name == path else text

            with patch.object(entries, "content", side_effect=changed), self.assertRaises(ValueError):
                entries.policy(self.old, self.new, self.changes, self.book)

    def test_conditions_are_not_inferred_from_title_or_module_name(self):
        with patch.dict(self.book.ui["W12-019"], {"result": "已变更"}), self.assertRaises(ValueError):
            entries.policy(self.old, self.new, self.changes, self.book)
        with patch.dict(self.book.links["W20-046"], {"features": ["F19-003"]}), self.assertRaises(ValueError):
            entries.policy(self.old, self.new, self.changes, self.book)
        with self.assertRaises(ValueError):
            entries.policy(self.old, self.new, {entries.VITE: self.changes[entries.VITE]}, self.book)


if __name__ == "__main__":
    unittest.main()
