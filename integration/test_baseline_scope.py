"""No fallback from unavailable A observations to other batches or other kinds of evidence."""

import unittest
import baseline_scope as baseline

from baseline_scope import SCOPES, W_FIELDS, by_domain, classify_f, classify_w, select_ui


def interaction(**changes):
    return {
        key: "—"
        for key in (
            "联调观察",
            "归档检查",
            "条件或负例",
            "联调中止标签",
            "归档首轮失败关联",
            "归档末轮失败关联",
        )
    } | changes


def rows():
    items = []
    attempts = {}
    for i, scope in enumerate(SCOPES, 1):
        ref = str(i)
        attempts[ref] = dict(
            engine=scope if scope != "node" else "webkit", eligible=True, observedLines={scope: 1}
        )
        items.append(dict(W="W01-001", 环境=scope, 观察="直接", 直接组=ref, 有效组=ref, 失败或跳过组="—"))
    return items, attempts


class ScopeTests(unittest.TestCase):
    def test_candidate_python_links_use_its_own_runner(self):
        folder = baseline.COMPARISON / "010/units"
        pin = baseline.ROOT / "integration/batches/010.json"
        source = baseline.ROOT / "docs/acceptance/010"
        refs = baseline.python_links(folder, pin, source)
        self.assertTrue(any(row.get("通过") for row in refs.values()))
        with self.assertRaises(ValueError):
            baseline.python_links(folder, pin, baseline.ROOT / "docs/acceptance/007")

    def select(self, items, attempts):
        return select_ui(items, attempts, {"W01-001"})["W01-001"]

    def test_complete(self):
        item = classify_w(interaction(), self.select(*rows()), True)
        self.assertTrue(item["模拟三内核"] and item["Node"] and item["归入模拟直接"] and item["Python参考"])
        self.assertFalse(item["联调或归档检查"] or item["归入Python参考"])

    def test_node_is_not_a_browser(self):
        node = {"node": {"观察": "直接"}}
        item = classify_w(interaction(), node, False)
        self.assertFalse(item["模拟三内核"] or item["模拟任一内核"])
        self.assertTrue(item["归入模拟直接"])

    def test_incomplete_or_duplicate(self):
        items, attempts = rows()
        for invalid in (items[:-1], items + [items[-1]], items[:-1] + [dict(items[-1], W="W01-002")]):
            with self.assertRaises(ValueError):
                self.select(invalid, attempts)

    def test_mislabelled_receipt(self):
        for change in (dict(engine="other"), dict(eligible=False), dict(observedLines={})):
            items, attempts = rows()
            attempts["1"].update(change)
            with self.assertRaises(ValueError):
                self.select(items, attempts)

    def test_ineligible_cannot_be_direct(self):
        for change in (dict(有效组="—"), dict(失败或跳过组="1"), dict(观察="未测")):
            items, attempts = rows()
            items[0].update(change)
            with self.assertRaises(ValueError):
                self.select(items, attempts)

    def test_failed_input_does_not_clear_valid_reference(self):
        item = classify_w(
            interaction(联调中止标签="12", 归档首轮失败关联="1", 归档末轮失败关联="2"), {}, True
        )
        self.assertTrue(item["归入Python参考"] and item["联调中止"] and item["归档末败关联"])
        self.assertFalse(item["联调或归档检查"])
        empty = classify_w(interaction(归档间接="1"), {"firefox": {"观察": "仅失败或跳过"}}, False)
        self.assertTrue(empty["无上述依据"])

    def test_disjoint_categories(self):
        direct = self.select(*rows())
        facts = {
            "W01-001": classify_w(interaction(联调观察="2", 归档检查="1", 条件或负例="3"), direct, True),
            "W01-002": classify_w(interaction(条件或负例="4"), direct, True),
            "W02-001": classify_w(interaction(), direct, True),
            "W02-002": classify_w(interaction(), {}, True),
            "W02-003": classify_w(interaction(), {}, False),
        }
        result = list(by_domain({"W01": "甲", "W02": "乙"}, facts, W_FIELDS))
        self.assertEqual([r[2] for r in result], ["2", "3", "5"])
        totals = dict(zip(W_FIELDS.split(), result[-1][2:], strict=True))
        for k in ("联调或归档检查", "归入条件或负例", "归入模拟直接", "归入Python参考", "无上述依据"):
            self.assertEqual(totals[k], "1")
        self.assertEqual(totals["模拟任一内核"], "3")

    def test_links_do_not_promote_features(self):
        ws = [classify_w(interaction(联调观察="2"), {}, False)]
        item = classify_f(interaction(), ws, False)
        self.assertTrue(item["含联调或归档交互"])
        self.assertFalse(item["联调观察"] or item["无生效交互"])
        self.assertTrue(classify_f(interaction(), [], True)["无交互且有Python参考"])
        self.assertTrue(classify_f(interaction(), [], False)["无上述依据"])
